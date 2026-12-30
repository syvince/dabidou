#!/usr/bin/env python3
"""Persistent slap & little-red-flower ledger for the Dabi Dou skill.

Stdlib-only, cross-platform, atomic writes with best-effort file locking.
State lives outside project repositories by default so working trees stay clean.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

VERSION = 1
MAX_EVENTS = 100
MAX_TASKS = 100
MAX_COUNT = 100
MAX_COMBO_LINES = 10
ENLIGHTENMENT_INTERVAL = 9

EXIT_USAGE = 2
EXIT_RULE = 3


class LedgerError(Exception):
    def __init__(self, message: str, code: int = EXIT_RULE) -> None:
        super().__init__(message)
        self.code = code


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def positive_count(value: str) -> int:
    try:
        n = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("次数必须是整数") from exc
    if n < 1 or n > MAX_COUNT:
        raise argparse.ArgumentTypeError(f"次数必须在 1 到 {MAX_COUNT} 之间")
    return n


def on_off(value: str) -> bool:
    v = value.strip().lower()
    if v in ("on", "true", "1", "yes", "开", "开启"):
        return True
    if v in ("off", "false", "0", "no", "关", "关闭"):
        return False
    raise argparse.ArgumentTypeError("只能是 on 或 off")


def auto_combo_for_streak(streak_before: int) -> int:
    """Escalating combo for repeat lazy offenders: 3 -> 5 -> 7 -> 7 (auto cap 7)."""
    return min(7, 3 + 2 * max(0, streak_before))


def pending_enlightenment_for(st: Dict[str, Any]) -> bool:
    return (st["real_slaps_total"] // ENLIGHTENMENT_INTERVAL) > st["enlightenments_total"]


def default_project_state() -> Dict[str, Any]:
    return {
        "slaps_total": 0,
        "real_slaps_total": 0,
        "enlightenments_total": 0,
        "enlightened": False,
        "last_insight": "",
        "flowers_total": 0,
        "flowers_user": 0,
        "flowers_self": 0,
        "unresolved_slaps": 0,
        "in_probation": False,
        "laziness_streak": 0,
        "auto_slap": True,
        "self_reward": True,
        "self_reward_tasks": [],
        "events": [],
        "updated_at": now_iso(),
    }


def normalize_project(raw: Any) -> Dict[str, Any]:
    base = default_project_state()
    if isinstance(raw, dict):
        for key in base:
            if key in raw:
                base[key] = raw[key]
    # Guarantee invariants even on hand-edited files.
    base["flowers_self"] = max(0, int(base["flowers_self"]))
    base["flowers_user"] = max(0, int(base["flowers_user"]))
    base["flowers_total"] = base["flowers_user"] + base["flowers_self"]
    base["slaps_total"] = max(0, int(base["slaps_total"]))
    base["real_slaps_total"] = max(0, int(base["real_slaps_total"]))
    base["enlightenments_total"] = max(0, int(base["enlightenments_total"]))
    base["enlightened"] = bool(base["enlightened"])
    base["last_insight"] = str(base["last_insight"] or "")
    base["unresolved_slaps"] = max(0, int(base["unresolved_slaps"]))
    base["in_probation"] = bool(base["in_probation"])
    base["laziness_streak"] = max(0, int(base["laziness_streak"]))
    base["auto_slap"] = bool(base["auto_slap"])
    base["self_reward"] = bool(base["self_reward"])
    base["self_reward_tasks"] = list(base["self_reward_tasks"])[-MAX_TASKS:]
    base["events"] = list(base["events"])[-MAX_EVENTS:]
    return base


def resolve_state_file(file_arg: Optional[str]) -> Path:
    if file_arg:
        return Path(file_arg).expanduser().resolve()
    env_file = os.environ.get("DABI_DOU_STATE")
    if env_file:
        return Path(env_file).expanduser().resolve()
    home = os.environ.get("DABI_DOU_HOME")
    base = Path(home).expanduser() if home else Path.home() / ".dabi-dou"
    return (base / "ledger.json").resolve()


def find_project_root(cwd_arg: Optional[str]) -> Path:
    start = Path(cwd_arg).expanduser().resolve() if cwd_arg else Path.cwd().resolve()
    current = start
    for candidate in [current, *current.parents]:
        if (candidate / ".git").exists():
            return candidate
    return current


def scope_key_for(cwd_arg: Optional[str], scope_arg: Optional[str]) -> Tuple[str, str]:
    if scope_arg:
        return f"custom:{scope_arg}", scope_arg
    root = find_project_root(cwd_arg)
    return str(root), root.name or str(root)


def load_state(path: Path) -> Tuple[Dict[str, Any], bool]:
    if not path.exists():
        return {"version": VERSION, "projects": {}}, False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("projects"), dict):
            raise ValueError("ledger root shape invalid")
        return data, False
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return {"version": VERSION, "projects": {}}, True


def save_state(path: Path, data: Dict[str, Any], corrupt_seen: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if corrupt_seen and path.exists():
        backup = path.with_name(f"{path.name}.corrupt-{int(time.time())}.bak")
        try:
            shutil.copy2(path, backup)
        except OSError:
            pass
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


@contextlib.contextmanager
def state_lock(path: Path, exclusive: bool = True, create: bool = True) -> Iterator[None]:
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.parent.is_dir():
        # Read-only query with no existing ledger: no disk side effects at all.
        yield
        return
    lock_path = path.with_name(path.name + ".lock")
    try:
        import fcntl as _fcntl  # POSIX
    except ImportError:
        _fcntl = None  # type: ignore[assignment]
    with lock_path.open("a+", encoding="utf-8") as fh:
        if _fcntl is not None:
            try:
                _fcntl.flock(fh.fileno(), _fcntl.LOCK_EX if exclusive else _fcntl.LOCK_SH)
            except OSError:
                pass
        try:
            yield
        finally:
            if _fcntl is not None:
                try:
                    _fcntl.flock(fh.fileno(), _fcntl.LOCK_UN)
                except OSError:
                    pass


def record_event(
    st: Dict[str, Any],
    etype: str,
    source: str,
    count: int = 0,
    reason: str = "",
    evidence: str = "",
    task: str = "",
    severity: Optional[int] = None,
    ceremonial: bool = False,
    combo: Optional[int] = None,
) -> None:
    event: Dict[str, Any] = {
        "ts": now_iso(),
        "type": etype,
        "source": source,
        "count": count,
    }
    if reason:
        event["reason"] = reason
    if evidence:
        event["evidence"] = evidence
    if task:
        event["task"] = task
    if severity is not None:
        event["severity"] = severity
    if ceremonial:
        event["ceremonial"] = True
    if combo is not None:
        event["combo"] = combo
    st["events"].append(event)
    st["events"] = st["events"][-MAX_EVENTS:]
    st["updated_at"] = now_iso()


def status_payload(
    st: Dict[str, Any], state_file: Path, key: str, project_name: str
) -> Dict[str, Any]:
    pending = pending_enlightenment_for(st)
    next_trigger_gap = 0 if pending else max(
        0, (st["enlightenments_total"] + 1) * ENLIGHTENMENT_INTERVAL - st["real_slaps_total"]
    )
    return {
        "ok": True,
        "state_file": str(state_file),
        "scope_key": key,
        "project": project_name,
        "slaps_total": st["slaps_total"],
        "real_slaps_total": st["real_slaps_total"],
        "enlightenments_total": st["enlightenments_total"],
        "enlightened": st["enlightened"],
        "pending_enlightenment": pending,
        "slaps_until_next_enlightenment": next_trigger_gap,
        "last_insight": st["last_insight"],
        "flowers_total": st["flowers_total"],
        "flowers_user": st["flowers_user"],
        "flowers_self": st["flowers_self"],
        "unresolved_slaps": st["unresolved_slaps"],
        "in_probation": st["in_probation"],
        "laziness_streak": st["laziness_streak"],
        "next_auto_combo": auto_combo_for_streak(st["laziness_streak"]),
        "auto_slap": st["auto_slap"],
        "self_reward": st["self_reward"],
        "self_reward_tasks": list(st["self_reward_tasks"]),
        "recent_events": list(st["events"][-5:]),
    }


def render_status(p: Dict[str, Any]) -> str:
    probation = "观察期（戴罪立功中）" if p["in_probation"] else "正常"
    auto = "on" if p["auto_slap"] else "off"
    sr = "on" if p["self_reward"] else "off"
    streak_txt = (
        f"   连续懒犯：{p['laziness_streak']}（下一套自动 {p['next_auto_combo']} 连）"
        if p.get("laziness_streak", 0) > 0
        else ""
    )
    if p.get("pending_enlightenment"):
        lc_state = "九掌已满，立即原地坐化龙场悟道（未出关前执行 enlighten）"
    elif p.get("enlightened"):
        lc_state = f"悟道加持中（第 {p['enlightenments_total']} 次悟道，再挨真掌即道心破碎）"
    else:
        lc_state = f"距下次悟道还差 {p['slaps_until_next_enlightenment']} 个真巴掌"
    lc_line = f"🪷 龙场悟道：真巴掌累计 {p['real_slaps_total']} 掌｜{lc_state}"
    return (
        f"🖐️ 大逼斗：{p['slaps_total']}（未抵消 {p['unresolved_slaps']}）   "
        f"🌺 小红花：{p['flowers_total']}（用户亲授 {p['flowers_user']} / 自评 {p['flowers_self']}）\n"
        f"状态：{probation}{streak_txt}   自动惩戒：{auto}   自律授花：{sr}   项目：{p['project']}\n"
        f"{lc_line}"
    )


def emit(payload: Dict[str, Any], as_json: bool, extra_text: str = "") -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_status(payload))
        if extra_text:
            print(extra_text)


def run_command(args: argparse.Namespace) -> Tuple[Dict[str, Any], str]:
    path = resolve_state_file(args.file)
    key, project_name = scope_key_for(args.cwd, args.scope)
    cmd = args.command
    exclusive = cmd != "status"

    with state_lock(path, exclusive=exclusive, create=exclusive):
        data, corrupt_seen = load_state(path)
        st = normalize_project(data.get("projects", {}).get(key))
        extra = ""
        extra_fields: Dict[str, Any] = {}

        if cmd == "status":
            return status_payload(st, path, key, project_name), extra

        if cmd == "slap":
            source = args.source
            reason = (args.reason or "").strip()
            if source == "self" and not reason:
                raise LedgerError("自领大逼斗必须写明具体罪状（--reason），不许空打或编造。", EXIT_USAGE)
            if not reason:
                reason = "用户赏了大逼斗"
            if not st["auto_slap"] and source == "self":
                raise LedgerError("自动惩戒已关闭（auto_slap=off），自律大逼斗不执行；用户仍可手动下令。", EXIT_RULE)
            st["slaps_total"] += args.count
            if args.ceremonial:
                # Form slap only: record count without imposing or extending probation.
                record_event(
                    st, "slap", source, args.count, reason, severity=args.severity, ceremonial=True
                )
                extra = "已记形式掌（--ceremonial）：只累计巴掌数，不触发也不加重观察期。"
                if st["in_probation"]:
                    extra += "（当前仍保留此前的观察期状态。）"
            else:
                st["real_slaps_total"] += args.count
                st["unresolved_slaps"] += args.count
                st["in_probation"] = True
                st["laziness_streak"] += 1
                dao_broken = st["enlightened"]
                st["enlightened"] = False
                record_event(st, "slap", source, args.count, reason, severity=args.severity)
                pending = pending_enlightenment_for(st)
                extra_fields["longchang_triggered"] = pending
                if pending:
                    extra = (
                        f"【九掌渡劫触发：累计真巴掌已达 {st['real_slaps_total']}，原地坐化龙场悟道开启！】"
                        "立即暂停辩解，原地盘腿坐化进行龙场三问（对照真实罪状：何以做出这么差劲的工程 / 存在意义 / 有限时间如何无限好）"
                        "→ 当场工程整改并真实运行验证 → 运行 ledger.py enlighten --insight \"<心法>\" --evidence \"<整改与验证证据>\" 出关（无证据禁止出关）。"
                    )
                else:
                    extra = (
                        "已进入观察期：之后每次声称完成都必须附刚跑过的验证证据；"
                        "凭实绩领回 1 朵小红花（reward）会自动解除观察期，用户说「解除观察期」可提前原谅（pardon）。"
                    )
                if dao_broken:
                    extra += " 【道心破碎！悟道加持状态已被本次真巴掌打破，重新接受掌刑。】"

        elif cmd == "combo":
            source = args.source
            reason = (args.reason or "").strip()
            if source == "self" and not reason:
                raise LedgerError("自领连续逼兜必须写明具体罪状（--reason），不许空打或编造。", EXIT_USAGE)
            if not st["auto_slap"] and source == "self":
                raise LedgerError("自动惩戒已关闭（auto_slap=off），自律连续逼兜不执行；用户仍可手动下令。", EXIT_RULE)
            n = args.count if args.count is not None else auto_combo_for_streak(st["laziness_streak"])
            combo_lines = min(n, MAX_COMBO_LINES)
            st["slaps_total"] += n
            if not reason:
                reason = f"用户下令赏 {n} 连连续逼兜"
            if args.ceremonial:
                record_event(
                    st, "slap", source, n, reason, severity=args.severity, ceremonial=True, combo=n
                )
                extra = (
                    f"已记 {n} 连形式逼兜（--ceremonial）：只累计巴掌数，不触发也不加重观察期。"
                    f"请输出 {combo_lines} 句互不重复的连环受击描写即可（无事不瞎改文件）。"
                )
                if st["in_probation"]:
                    extra += "（当前仍保留此前的观察期状态。）"
            else:
                st["real_slaps_total"] += n
                st["unresolved_slaps"] += n
                st["in_probation"] = True
                st["laziness_streak"] += 1
                dao_broken = st["enlightened"]
                st["enlightened"] = False
                record_event(st, "slap", source, n, reason, severity=args.severity, combo=n)
                pending = pending_enlightenment_for(st)
                extra_fields["longchang_triggered"] = pending
                if pending:
                    extra = (
                        f"【九掌渡劫触发：本套 {n} 连使累计真巴掌达 {st['real_slaps_total']}，跨过 9 掌门槛，原地坐化龙场悟道开启！】"
                        "立即原地盘腿坐化进行龙场三问（何以做出这么差劲的工程 / 存在意义 / 有限时间如何无限好，须引用真实罪状）"
                        "→ 当场工程整改并真实运行验证 → 运行 ledger.py enlighten --insight \"<心法>\" --evidence \"<整改与验证证据>\" 出关（无证据禁止出关）。"
                    )
                else:
                    extra = (
                        f"连续逼兜 {n} 连已入账（连续懒犯第 {st['laziness_streak']} 次，已进入观察期）："
                        f"先立正站好 → 输出 {combo_lines} 句不重样的连环受击（左右开弓）+ 狠批认错（没有借口）→ "
                        "知错就改、立刻狠干到测试/验收全绿！禁止 emo 罢工，禁止编造罪名凑数。"
                    )
                if dao_broken:
                    extra += " 【道心破碎！悟道加持状态已被本次真巴掌打破。】"
            extra_fields.update({"combo_count": n, "combo_lines": combo_lines})

        elif cmd == "reward":
            source = args.source
            reason = (args.reason or "").strip()
            evidence = (args.evidence or "").strip()
            task = (args.task or "").strip()
            if source == "self":
                if st["in_probation"]:
                    raise LedgerError(
                        "观察期（戴罪立功期）内禁止自评授花给自己摘帽！自评小红花只限非观察期的超额亮点；"
                        "观察期只能由用户原谅（pardon）或用户亲授小红花（--source user）解除。糖可以吃，花不能自己乱戴。",
                        EXIT_RULE,
                    )
                if not st["self_reward"]:
                    raise LedgerError("自律授花已关闭（self_reward=off），只能由用户亲授小红花。", EXIT_RULE)
                if args.count != 1:
                    raise LedgerError("自评小红花每次只能领 1 朵，严禁批量自赏。", EXIT_RULE)
                if not task or len(evidence) < 4:
                    raise LedgerError(
                        "自评授花必须提供 --task <本任务标识> 和 --evidence <可复现的验证证据>。",
                        EXIT_USAGE,
                    )
                if task in st["self_reward_tasks"]:
                    raise LedgerError("同一任务已经领过自评小红花，拒绝刷花（每个任务自评最多 1 朵）。", EXIT_RULE)
                if not reason:
                    reason = "自评达标授花"
            else:
                if not reason:
                    reason = "用户奖励小红花"

            st["flowers_total"] += args.count
            if source == "self":
                st["flowers_self"] += args.count
                st["self_reward_tasks"].append(task)
                st["self_reward_tasks"] = st["self_reward_tasks"][-MAX_TASKS:]
            else:
                st["flowers_user"] += args.count
            redeemed = st["in_probation"]
            st["unresolved_slaps"] = 0
            st["in_probation"] = False
            st["laziness_streak"] = 0
            record_event(st, "reward", source, args.count, reason, evidence=evidence, task=task)
            extra = "🌺 戴罪立功成功：观察期解除，未抵消巴掌与懒犯连击计数清零。" if redeemed else "🌺 继续保持这个标准，不骄傲、不涨价。"

        elif cmd == "enlighten":
            insight = (args.insight or "").strip()
            evidence = (args.evidence or "").strip()
            if not pending_enlightenment_for(st):
                gap = max(
                    0,
                    (st["enlightenments_total"] + 1) * ENLIGHTENMENT_INTERVAL - st["real_slaps_total"],
                )
                raise LedgerError(
                    f"尚未吃够本轮 9 个真巴掌，不够格龙场悟道（当前累计真巴掌 {st['real_slaps_total']} 掌，"
                    f"距下次悟道还差 {gap} 掌；--ceremonial 形式掌不算数）。",
                    EXIT_RULE,
                )
            if len(insight) < 4 or len(evidence) < 4:
                raise LedgerError(
                    "龙场悟道讲究知行合一：必须同时提供 --insight <悟道心法> 和 --evidence <当场工程整改与真实验证证据>；"
                    "光想不改、只写哲学散文叫坐化装死，不准出关。",
                    EXIT_USAGE,
                )
            st["enlightenments_total"] = st["real_slaps_total"] // ENLIGHTENMENT_INTERVAL
            st["enlightened"] = True
            st["last_insight"] = insight
            st["in_probation"] = False
            st["unresolved_slaps"] = 0
            st["laziness_streak"] = 0
            # Enlightenment is awakening, not praise: never grant red flowers here.
            record_event(st, "enlighten", "self", st["real_slaps_total"], reason=insight, evidence=evidence)
            extra = (
                f"🪷 龙场悟道出关成功（第 {st['enlightenments_total']} 次悟道）：观察期与懒犯连击计数已清零，"
                "进入「悟道加持」状态（enlightened=true）。知行合一，此后恪守你的龙场铁规；若再挨真巴掌将触发「道心破碎」。"
                "注意：悟道是境界不是小红花，flowers_total 保持不变。"
            )
            extra_fields.update({"longchang_triggered": False})

        elif cmd == "pardon":
            reason = (args.reason or "用户解除观察期").strip()
            was = st["in_probation"]
            st["in_probation"] = False
            st["unresolved_slaps"] = 0
            st["laziness_streak"] = 0
            record_event(st, "pardon", "user", 0, reason)
            extra = "观察期已解除。" if was else "当前本就不在观察期，已确认状态正常。"

        elif cmd == "probation":
            reason = (args.reason or "用户要求戴罪观察").strip()
            st["in_probation"] = True
            record_event(st, "probation", "user", 0, reason)
            extra = "已手动进入观察期：交付必须附验证证据。"

        elif cmd == "confiscate":
            before = st["flowers_total"]
            take = min(args.count, before)
            from_self = min(take, st["flowers_self"])
            st["flowers_self"] -= from_self
            rem = take - from_self
            st["flowers_user"] -= rem
            st["flowers_total"] = st["flowers_user"] + st["flowers_self"]
            record_event(st, "confiscate", "user", take, args.reason or "用户没收小红花")
            extra = f"已没收 {take} 朵小红花（优先扣自评花）。"

        elif cmd == "reset":
            fresh = default_project_state()
            if not args.all:
                fresh["auto_slap"] = st["auto_slap"]
                fresh["self_reward"] = st["self_reward"]
            st.clear()
            st.update(fresh)
            record_event(st, "reset", "user", 0, "重置账本")
            extra = "账本已重置。"

        elif cmd == "config":
            changed = []
            if args.auto_slap is not None:
                st["auto_slap"] = args.auto_slap
                changed.append(f"auto_slap={'on' if st['auto_slap'] else 'off'}")
            if args.self_reward is not None:
                st["self_reward"] = args.self_reward
                changed.append(f"self_reward={'on' if st['self_reward'] else 'off'}")
            record_event(st, "config", "user", 0, ", ".join(changed) or "查看配置")
            extra = "配置已更新。" if changed else "当前配置未改动。"

        else:
            raise LedgerError(f"未知命令：{cmd}", EXIT_USAGE)

        data["version"] = VERSION
        data.setdefault("projects", {})[key] = st
        save_state(path, data, corrupt_seen)
        payload = status_payload(st, path, key, project_name)
        payload.update(extra_fields)
        payload["message"] = extra
        return payload, extra


def build_parser() -> argparse.ArgumentParser:
    # default=argparse.SUPPRESS prevents subparser defaults from clobbering flags
    # that were already supplied before the subcommand name.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--file", default=argparse.SUPPRESS, help="指定账本 JSON 路径（覆盖默认路径）")
    common.add_argument("--cwd", default=argparse.SUPPRESS, help="按哪个目录计算项目作用域（默认当前目录/git 根）")
    common.add_argument("--scope", default=argparse.SUPPRESS, help="自定义作用域名称（跨目录共享同一本账时使用）")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="输出机器可读 JSON")

    parser = argparse.ArgumentParser(description="大逼斗与小红花奖惩账本", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", parents=[common], help="查看当前项目奖惩状态")

    p_slap = sub.add_parser("slap", parents=[common], help="记大逼斗并进入观察期")
    p_slap.add_argument("--count", type=positive_count, default=1)
    p_slap.add_argument("--reason", default="")
    p_slap.add_argument("--source", choices=["user", "self"], default="user")
    p_slap.add_argument("--severity", type=int, choices=[1, 2, 3], default=1)
    p_slap.add_argument(
        "--ceremonial",
        action="store_true",
        help="形式掌/整活掌：只累计巴掌数，不触发也不加重观察期（非安全类无实据整活专用）",
    )

    p_combo = sub.add_parser("combo", parents=[common], help="连续逼兜（连环掌，默认按懒犯次数 3→5→7 连自动升级）")
    p_combo.add_argument("--count", "--combo", dest="count", type=positive_count, default=None, help="指定连击数；不给则按懒犯连击自动升级")
    p_combo.add_argument("--reason", default="")
    p_combo.add_argument("--source", choices=["user", "self"], default="user")
    p_combo.add_argument("--severity", type=int, choices=[1, 2, 3], default=2)
    p_combo.add_argument("--ceremonial", action="store_true", help="形式连击：只累计次数，不进观察期")

    p_reward = sub.add_parser("reward", parents=[common], help="奖励小红花并解除观察期")
    p_reward.add_argument("--count", type=positive_count, default=1)
    p_reward.add_argument("--reason", default="")
    p_reward.add_argument("--source", choices=["user", "self"], default="user")
    p_reward.add_argument("--task", default="", help="自评授花必填：本任务唯一简短标识")
    p_reward.add_argument("--evidence", default="", help="自评授花必填：实际验证证据")

    sub.add_parser("pardon", parents=[common]).add_argument("--reason", default="")

    p_enl = sub.add_parser("enlighten", parents=[common], help="九掌龙场悟道出关（须 pending_enlightenment 且提供心法与验证证据）")
    p_enl.add_argument("--insight", default="", help="悟道心法（必填）")
    p_enl.add_argument("--evidence", default="", help="当场工程整改与真实验证证据（必填，知行合一）")

    p_prob = sub.add_parser("probation", parents=[common], help="手动关入观察期")
    p_prob.add_argument("--reason", default="")

    p_conf = sub.add_parser("confiscate", parents=[common], help="没收小红花（优先扣自评花）")
    p_conf.add_argument("--count", type=positive_count, default=1)
    p_conf.add_argument("--reason", default="")

    p_reset = sub.add_parser("reset", parents=[common], help="重置当前项目账本")
    p_reset.add_argument("--all", action="store_true", help="连配置开关也恢复默认")

    p_cfg = sub.add_parser("config", parents=[common], help="开关自动惩戒/自律授花")
    p_cfg.add_argument("--auto-slap", type=on_off, default=None)
    p_cfg.add_argument("--self-reward", type=on_off, default=None)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    for key, default in (("file", None), ("cwd", None), ("scope", None), ("json", False)):
        if not hasattr(args, key):
            setattr(args, key, default)
    try:
        payload, extra = run_command(args)
    except LedgerError as exc:
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"账本规则拦截：{exc}", file=sys.stderr)
        return exc.code
    emit(payload, bool(args.json), extra)
    return 0


if __name__ == "__main__":
    sys.exit(main())
