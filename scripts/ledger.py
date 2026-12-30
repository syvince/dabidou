#!/usr/bin/env python3
"""Persistent slap & little-red-flower ledger for the Dabi Dou skill.

Stdlib-only, cross-platform, atomic writes with cross-process file locking.
By default all conversations/projects of the agent share ONE global ledger
(`scope_key="global"` in ledger.json) so slaps and probation carry across chats.
State lives outside project repositories by default so working trees stay clean.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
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

GLOBAL_SCOPE_KEY = "global"
GLOBAL_SCOPE_NAME = "全局共享"
DEFAULT_SESSION_KEY = "default"
MAX_SESSION_KEY_LEN = 128

EXIT_USAGE = 2
EXIT_RULE = 3
EXIT_VERIFY_FAILED = 4

REFLECT_MIN_CHARS = 15
PLAN_MIN_CHARS = 8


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


def timeout_seconds(value: str) -> int:
    try:
        n = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("超时秒数必须是整数") from exc
    if n < 5 or n > 600:
        raise argparse.ArgumentTypeError("超时秒数必须在 5 到 600 之间")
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


def get_enlighten_session(st: Dict[str, Any], skey: str = DEFAULT_SESSION_KEY) -> Optional[Dict[str, Any]]:
    sessions = st.get("enlighten_sessions")
    if isinstance(sessions, dict):
        s = sessions.get(skey)
        if isinstance(s, dict):
            return s
    return None


def set_enlighten_session(st: Dict[str, Any], skey: str, sess: Optional[Dict[str, Any]]) -> None:
    sessions = st.setdefault("enlighten_sessions", {})
    if not isinstance(sessions, dict):
        sessions = {}
        st["enlighten_sessions"] = sessions
    if sess is None:
        sessions.pop(skey, None)
    else:
        sessions[skey] = sess
    # Keep the legacy field mirrored to the default session for old readers.
    st["enlighten_session"] = sessions.get(DEFAULT_SESSION_KEY)


def enlighten_stage_label(st: Dict[str, Any], sess: Optional[Dict[str, Any]] = None) -> Optional[str]:
    s = sess if sess is not None else st.get("enlighten_session")
    if not isinstance(s, dict):
        return None
    if s.get("verify"):
        return "ready_to_finish"
    if s.get("reflection"):
        return "act"
    return "reflect"


def enlighten_next_hint(st: Dict[str, Any], sess: Optional[Dict[str, Any]] = None) -> str:
    s = sess if sess is not None else st.get("enlighten_session")
    if not pending_enlightenment_for(st) and not s:
        return ""
    if not isinstance(s, dict):
        return "下一步：运行 ledger.py enlighten-start（照镜入道，领取真实罪状快照）"
    if not s.get("reflection"):
        return (
            '下一步：完成龙场三问后运行 ledger.py enlighten-reflect --q1 "<何以做出差劲工程+根因(≥15字)>" '
            '--q2 "<存在意义(≥15字)>" --q3 "<有限时间如何无限好(≥15字)>"'
        )
    if not s.get("verify"):
        return (
            '下一步：先用工具真改工程，再运行 ledger.py enlighten-act --plan "<具体整改内容>" '
            '--cmd "<真实测试/构建命令，如 python3 -m unittest -v 或 pytest -q>"（由账本亲自执行验收）'
        )
    return '下一步：验证已真绿，运行 ledger.py enlighten --insight "<凝练心法>" 出关'


def validate_act_command(cmd: str) -> str:
    c = (cmd or "").strip()
    if len(c) < 3:
        raise LedgerError("enlighten-act 必须提供真实验证命令（--cmd），不能为空。", EXIT_USAGE)
    if "ledger.py" in c:
        raise LedgerError("验证命令里不允许调用 ledger.py 自身（防止自锁或篡改账本）。", EXIT_USAGE)
    # Reject trivial no-op / pure-print fake evidence commands
    if re.match(r"^\s*(?:true|:)\s*(?:$|&&|\||;)", c):
        raise LedgerError("拒绝用 `true` / `:` 这种空命令冒充知行合一验证，请跑真实测试或检查脚本。", EXIT_RULE)
    if re.match(r"^\s*(?:echo|printf)\b", c):
        raise LedgerError("拒绝用 `echo` / `printf` 打印假测试输出冒充证据，请运行真实的测试或检查命令。", EXIT_RULE)
    if re.search(r"\bpython3?\s+-c\s+['\"]\s*print\(", c):
        raise LedgerError("拒绝用 `python -c print(...)` 假打印成功输出，请运行真实的测试或断言检查命令。", EXIT_RULE)
    return c


def run_verification_command(cmd: str, timeout_sec: int, cwd_path: Path) -> Dict[str, Any]:
    started = time.time()
    try:
        p = subprocess.run(
            cmd,
            shell=True,
            cwd=str(cwd_path),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        rc = p.returncode
        out = p.stdout or ""
        err = p.stderr or ""
    except subprocess.TimeoutExpired as exc:
        rc = 124
        out = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        err = f"验证命令超过 {timeout_sec}s 超时强制终止。" + (
            (exc.stderr or "") if isinstance(exc.stderr, str) else ""
        )
    return {
        "cmd": cmd,
        "exit_code": rc,
        "stdout_tail": out[-1500:],
        "stderr_tail": err[-1000:],
        "duration_sec": round(time.time() - started, 2),
        "ts": now_iso(),
    }


def default_project_state() -> Dict[str, Any]:
    return {
        "slaps_total": 0,
        "real_slaps_total": 0,
        "enlightenments_total": 0,
        "enlightened": False,
        "last_insight": "",
        "enlighten_session": None,
        "enlighten_sessions": {},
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
    raw_sessions = base.get("enlighten_sessions")
    sessions: Dict[str, Any] = {}
    if isinstance(raw_sessions, dict):
        for k, v in raw_sessions.items():
            if isinstance(k, str) and isinstance(v, dict):
                sessions[k] = v
    legacy_s = base.get("enlighten_session")
    if isinstance(legacy_s, dict) and DEFAULT_SESSION_KEY not in sessions:
        sessions[DEFAULT_SESSION_KEY] = legacy_s
    base["enlighten_sessions"] = sessions
    base["enlighten_session"] = sessions.get(DEFAULT_SESSION_KEY)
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


def scope_key_for(
    cwd_arg: Optional[str], scope_arg: Optional[str], project_scope: bool = False
) -> Tuple[str, str]:
    if scope_arg:
        if scope_arg == GLOBAL_SCOPE_KEY:
            return GLOBAL_SCOPE_KEY, GLOBAL_SCOPE_NAME
        return f"custom:{scope_arg}", scope_arg
    if project_scope:
        root = find_project_root(cwd_arg)
        return str(root), root.name or str(root)
    return GLOBAL_SCOPE_KEY, GLOBAL_SCOPE_NAME


def resolve_session_key(session_arg: Optional[str]) -> str:
    raw = (
        (session_arg or "").strip()
        or os.environ.get("DABI_DOU_SESSION", "").strip()
        or os.environ.get("CLAUDE_SESSION_ID", "").strip()
        or os.environ.get("ZCODE_SESSION_ID", "").strip()
    )
    return raw[:MAX_SESSION_KEY_LEN] if raw else DEFAULT_SESSION_KEY


def is_legacy_project_bucket(key: str) -> bool:
    return key != GLOBAL_SCOPE_KEY and not key.startswith("custom:") and Path(key).is_absolute()


def merge_project_states(buckets: List[Dict[str, Any]]) -> Dict[str, Any]:
    norm = [normalize_project(b) for b in buckets]
    if not norm:
        return default_project_state()
    base = default_project_state()
    base["slaps_total"] = sum(b["slaps_total"] for b in norm)
    base["real_slaps_total"] = sum(b["real_slaps_total"] for b in norm)
    base["unresolved_slaps"] = sum(b["unresolved_slaps"] for b in norm)
    base["flowers_user"] = sum(b["flowers_user"] for b in norm)
    base["flowers_self"] = sum(b["flowers_self"] for b in norm)
    base["flowers_total"] = base["flowers_user"] + base["flowers_self"]
    base["enlightenments_total"] = min(
        sum(b["enlightenments_total"] for b in norm),
        base["real_slaps_total"] // ENLIGHTENMENT_INTERVAL,
    )
    base["enlightened"] = all(b["enlightened"] for b in norm)
    base["in_probation"] = any(b["in_probation"] for b in norm)
    base["laziness_streak"] = max(b["laziness_streak"] for b in norm)
    base["auto_slap"] = all(b["auto_slap"] for b in norm)
    base["self_reward"] = all(b["self_reward"] for b in norm)
    tasks: List[str] = []
    for b in norm:
        for t in b["self_reward_tasks"]:
            if t not in tasks:
                tasks.append(t)
    base["self_reward_tasks"] = tasks[-MAX_TASKS:]
    events = [e for b in norm for e in b["events"] if isinstance(e, dict)]
    events.sort(key=lambda e: str(e.get("ts", "")))
    base["events"] = events[-MAX_EVENTS:]
    for b in sorted(norm, key=lambda x: str(x.get("updated_at", ""))):
        if b.get("enlighten_session"):
            base["enlighten_sessions"][DEFAULT_SESSION_KEY] = b["enlighten_session"]
        if b.get("last_insight"):
            base["last_insight"] = b["last_insight"]
    return normalize_project(base)


def prepare_scope_state(data: Dict[str, Any], key: str, persist: bool) -> Dict[str, Any]:
    """Load normalized bucket; one-time non-destructive merge of legacy project buckets into global.

    Read-only callers pass persist=False and receive an accurate in-memory preview with zero disk writes.
    Mutating callers persist the merged `global` bucket once and set `global_migrated` so `reset` never
    resurrects legacy buckets (legacy buckets stay untouched in `projects` for audit).
    """
    projects = data.setdefault("projects", {})
    if key != GLOBAL_SCOPE_KEY:
        return normalize_project(projects.get(key))
    if data.get("global_migrated"):
        return normalize_project(projects.get(key))
    legacy = [normalize_project(v) for k, v in projects.items() if is_legacy_project_bucket(k)]
    existing_global = (
        [normalize_project(projects[key])]
        if key in projects and isinstance(projects.get(key), dict)
        else []
    )
    merged = merge_project_states(existing_global + legacy)
    if persist:
        projects[key] = merged
        data["global_migrated"] = True
        if legacy:
            record_event(
                merged,
                "config",
                "user",
                0,
                f"跨对话共享升级：合并 {len(legacy)} 个旧项目分桶到全局共享总账（原分桶保留在账本文件中不重复计入）",
            )
    return merged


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
def _msvcrt_lock(fh: Any) -> Iterator[None]:
    import msvcrt  # Windows stdlib

    fh.seek(0, os.SEEK_END)
    if fh.tell() == 0:
        fh.write("0")
        fh.flush()
    deadline = time.time() + 30.0
    while True:
        fh.seek(0)
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            break
        except OSError:
            if time.time() >= deadline:
                raise LedgerError("等待账本锁超时（其他对话正在写入），请稍后重试。", EXIT_RULE)
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass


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
                try:
                    _fcntl.flock(fh.fileno(), _fcntl.LOCK_UN)
                except OSError:
                    pass
        else:
            with _msvcrt_lock(fh):
                yield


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
    extra: Optional[Dict[str, Any]] = None,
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
    if extra:
        event.update(extra)
    st["events"].append(event)
    st["events"] = st["events"][-MAX_EVENTS:]
    st["updated_at"] = now_iso()


def recent_crimes_for(st: Dict[str, Any], limit: int = 5) -> List[Dict[str, Any]]:
    crimes = [
        {
            "ts": str(e.get("ts", "")),
            "count": int(e.get("count", 1) or 1),
            "source": str(e.get("source", "user")),
            "reason": str(e.get("reason", "")),
        }
        for e in st["events"]
        if isinstance(e, dict) and e.get("type") == "slap" and not e.get("ceremonial")
    ]
    return list(reversed(crimes[-limit:]))


def discipline_rules_for(st: Dict[str, Any]) -> List[str]:
    rules: List[str] = []
    if st["in_probation"]:
        rules.append(
            "观察期生效（跨对话共享）：每次声称完成必须附本回合刚跑的真实验证输出，未跑就说未验证；"
            "禁止 --source self 自评小红花解观察期；糖不抵巴掌账。仅用户 pardon、用户亲授小红花或悟道出关可解除。"
        )
    if pending_enlightenment_for(st):
        rules.append(
            "九掌悟道门槛已到且欠着悟道未完成：优先走龙场悟道四步（enlighten-start → reflect → act → enlighten），"
            "reward/pardon 跳不过；多对话并行悟道请各带 --session-id 隔离进度。"
        )
    elif st["enlightened"]:
        rules.append("悟道加持中（enlightened=true）：再挨非 ceremonial 真掌立即道心破碎，恪守铁规。")
    if st["laziness_streak"] > 0:
        rules.append(
            f"连续懒犯 {st['laziness_streak']} 次：下一次自动 combo 为 {auto_combo_for_streak(st['laziness_streak'])} 连（3→5→7 升档）。"
        )
    rules.append(
        "默认全局共享账本：本 Agent 在任何对话/项目里挨的巴掌、观察期与小红花都是同一本总账；"
        "新对话或换目录后先跑 ledger.py context 同步，不得当作没挨过揍。"
    )
    return rules


def _short_ts(ts: str) -> str:
    # ISO 8601 UTC -> MM-DD HH:MM for compact readable context lines.
    return ts[5:16].replace("T", " ") if len(ts) >= 16 else ts


def status_payload(
    st: Dict[str, Any], state_file: Path, key: str, project_name: str, skey: str = DEFAULT_SESSION_KEY
) -> Dict[str, Any]:
    pending = pending_enlightenment_for(st)
    next_trigger_gap = 0 if pending else max(
        0, (st["enlightenments_total"] + 1) * ENLIGHTENMENT_INTERVAL - st["real_slaps_total"]
    )
    sess = get_enlighten_session(st, skey)
    return {
        "ok": True,
        "kind": "status",
        "state_file": str(state_file),
        "scope_key": key,
        "project": project_name,
        "session_key": skey,
        "slaps_total": st["slaps_total"],
        "real_slaps_total": st["real_slaps_total"],
        "enlightenments_total": st["enlightenments_total"],
        "enlightened": st["enlightened"],
        "pending_enlightenment": pending,
        "slaps_until_next_enlightenment": next_trigger_gap,
        "enlighten_stage": enlighten_stage_label(st, sess),
        "enlighten_next_hint": enlighten_next_hint(st, sess),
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
        "recent_crimes": recent_crimes_for(st),
        "discipline": discipline_rules_for(st),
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
        lc_state = f"九掌已满，执行龙场悟道（{p.get('enlighten_next_hint', '运行 enlighten-start')}）"
    elif p.get("enlightened"):
        lc_state = f"悟道加持中（第 {p['enlightenments_total']} 次悟道，再挨真掌即道心破碎）"
    else:
        lc_state = f"距下次悟道还差 {p['slaps_until_next_enlightenment']} 个真巴掌"
    lc_line = f"🪷 龙场悟道：真巴掌累计 {p['real_slaps_total']} 掌｜{lc_state}"
    lines = [
        f"🖐️ 大逼斗：{p['slaps_total']}（未抵消 {p['unresolved_slaps']}）   "
        f"🌺 小红花：{p['flowers_total']}（用户亲授 {p['flowers_user']} / 自评 {p['flowers_self']}）",
        f"状态：{probation}{streak_txt}   自动惩戒：{auto}   自律授花：{sr}   账本：{p['project']}（{p.get('scope_key', '')}）",
        lc_line,
    ]
    if p["in_probation"]:
        lines.append("📌 观察期纪律：报完成必附本回合真实验证；禁止自评花解观察期；糖不抵巴掌账。")
    crimes = p.get("recent_crimes") or []
    if crimes:
        lines.append("🧾 近期真掌罪状（跨对话共享，勿重犯）：")
        for c in crimes[:3]:
            reason = str(c.get("reason", "")).replace("\n", " ")[:70]
            lines.append(f"  - [{_short_ts(c.get('ts', ''))}] ×{c.get('count', 1)} {reason}")
    return "\n".join(lines)


def context_payload(
    st: Dict[str, Any],
    state_file: Path,
    key: str,
    project_name: str,
    skey: str = DEFAULT_SESSION_KEY,
    hook_event: Optional[str] = None,
) -> Dict[str, Any]:
    base = status_payload(st, state_file, key, project_name, skey=skey)
    base["kind"] = "context"
    prob_txt = "观察期（戴罪立功中）" if base["in_probation"] else "正常"
    lc_txt = (
        "欠九掌悟道待完成"
        if base["pending_enlightenment"]
        else (f"悟道加持中（第 {base['enlightenments_total']} 次）" if base["enlightened"] else f"距下次悟道差 {base['slaps_until_next_enlightenment']} 真掌")
    )
    head = (
        f"🖐️🌺 大逼斗共享账本已同步（作用域：{project_name}）｜大逼斗 {base['slaps_total']}（未抵消 {base['unresolved_slaps']}）"
        f"｜小红花 {base['flowers_total']}｜状态：{prob_txt}"
    )
    subline = f"🪷 真巴掌累计 {base['real_slaps_total']} 掌（{lc_txt}）｜连续懒犯 {base['laziness_streak']}（下一套自动 {base['next_auto_combo']} 连）"
    lines = [head, subline, "📏 跨对话生效纪律："]
    for r in base["discipline"]:
        lines.append(f"  - {r}")
    if base["recent_crimes"]:
        lines.append("🧾 近期真掌罪状（其他对话挨的也算数，对照避免重犯）：")
        for c in base["recent_crimes"][:5]:
            reason = c["reason"].replace("\n", " ")[:90]
            lines.append(f"  - [{_short_ts(c['ts'])}] ×{c['count']} {reason}")
    full_text = "\n".join(lines)

    hook_output: Optional[Dict[str, Any]] = None
    if hook_event:
        active = (
            base["in_probation"]
            or base["pending_enlightenment"]
            or base["unresolved_slaps"] > 0
            or base["laziness_streak"] > 0
            or (hook_event == "SessionStart" and (base["slaps_total"] > 0 or base["flowers_total"] > 0))
        )
        if active:
            ctx_lines = [head, subline]
            for r in base["discipline"]:
                ctx_lines.append(f"- {r}")
            if base["recent_crimes"]:
                ctx_lines.append("近期真掌罪状（跨对话共享，严禁换个对话重犯）：")
                for c in base["recent_crimes"][:3]:
                    ctx_lines.append(f"- ×{c['count']} {c['reason'].replace(chr(10), ' ')[:80]}")
            hook_output = {
                "hookSpecificOutput": {
                    "hookEventName": hook_event,
                    "additionalContext": "\n".join(ctx_lines),
                }
            }
    base.update({"text": full_text, "hook_event": hook_event, "hook_output": hook_output})
    return base


def emit(payload: Dict[str, Any], as_json: bool, extra_text: str = "") -> None:
    if payload.get("kind") == "context" and payload.get("hook_event"):
        # Strict hook protocol: valid JSON when injecting, completely empty stdout otherwise.
        if payload.get("hook_output") is not None:
            print(json.dumps(payload["hook_output"], ensure_ascii=False))
        return
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif payload.get("kind") == "context":
        print(payload["text"])
    else:
        print(render_status(payload))
        if extra_text:
            print(extra_text)


def run_command(args: argparse.Namespace) -> Tuple[Dict[str, Any], str]:
    path = resolve_state_file(args.file)
    scope_arg = getattr(args, "scope", None) or os.environ.get("DABI_DOU_SCOPE") or None
    project_scope = bool(getattr(args, "project_scope", False)) or os.environ.get(
        "DABI_DOU_PROJECT_SCOPE", ""
    ).strip().lower() in ("1", "true", "on", "yes")
    key, project_name = scope_key_for(args.cwd, scope_arg, project_scope=project_scope)
    cmd = args.command
    exclusive = cmd not in ("status", "context")

    hook_event = getattr(args, "hook", None) if cmd == "context" else None
    stdin_session = ""
    if cmd == "context" and hook_event:
        try:
            raw_in = sys.stdin.read(65536)
            if raw_in.strip():
                parsed = json.loads(raw_in)
                if isinstance(parsed, dict) and isinstance(parsed.get("session_id"), str):
                    stdin_session = parsed["session_id"]
        except (ValueError, OSError):
            pass
    skey = resolve_session_key((getattr(args, "session_id", None) or "") or stdin_session)

    # Pre-execute external verification for enlighten-act OUTSIDE the state lock.
    # Never hold the ledger lock while running user tests (avoids stalls/deadlocks).
    pre_verify_result: Optional[Dict[str, Any]] = None
    pre_plan = ""
    if cmd == "enlighten-act":
        with state_lock(path, exclusive=False, create=False):
            data_pre, _ = load_state(path)
            st_pre = prepare_scope_state(data_pre, key, persist=False)
            if not pending_enlightenment_for(st_pre):
                raise LedgerError("当前没有待完成的九掌悟道，无需运行 enlighten-act。", EXIT_RULE)
            s_pre = get_enlighten_session(st_pre, skey)
            if not isinstance(s_pre, dict):
                raise LedgerError(
                    "尚未开始悟道，请先运行 ledger.py enlighten-start（循循善诱第一步：照镜入道）。", EXIT_RULE
                )
            if not s_pre.get("reflection"):
                raise LedgerError(
                    "三问反思尚未入库，请先运行 enlighten-reflect 完成龙场三问（第二步：明心），再进入力行验证。", EXIT_RULE
                )
        pre_plan = (getattr(args, "plan", "") or "").strip()
        if len(pre_plan) < PLAN_MIN_CHARS:
            raise LedgerError(
                f"enlighten-act 需要 --plan 写明具体工程整改内容（至少 {PLAN_MIN_CHARS} 个字），不许空泛写“改了”。",
                EXIT_USAGE,
            )
        cmd_str = validate_act_command(getattr(args, "cmd", ""))
        cwd_for_run = Path(args.cwd).expanduser().resolve() if getattr(args, "cwd", None) else Path.cwd().resolve()
        pre_verify_result = run_verification_command(cmd_str, args.timeout, cwd_for_run)
        pre_verify_result["plan"] = pre_plan
        pre_verify_result["expected_exit"] = args.expect_exit

    with state_lock(path, exclusive=exclusive, create=exclusive):
        data, corrupt_seen = load_state(path)
        st = prepare_scope_state(data, key, persist=exclusive)
        extra = ""
        extra_fields: Dict[str, Any] = {}

        if cmd == "status":
            return status_payload(st, path, key, project_name, skey=skey), extra
        if cmd == "context":
            return context_payload(
                st, path, key, project_name, skey=skey, hook_event=hook_event
            ), extra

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
                        "循循善诱四步：① 盘腿入静并运行 ledger.py enlighten-start（照镜，领取真实罪状快照）→ "
                        "② 运行 enlighten-reflect（明心三问入库，每问≥15字不重复）→ "
                        "③ 用工具真改工程后运行 enlighten-act（账本亲自跑验证命令，退出码必须真为 0）→ "
                        "④ 运行 enlighten --insight \"<心法>\" 出关。"
                    )
                else:
                    extra = (
                        "已进入观察期（跨对话全局共享，其他对话也会同步看到）：之后每次声称完成都必须附刚跑过的验证证据；"
                        "用户原谅（pardon）或用户亲授小红花（--source user）可解除（观察期自评花会被拒绝）。"
                        "挨完别白挨：先自己想根因和本模块内可完善点（不许反问用户怎么改），在工程边界内主动把质量做深（不擅自加功能/新参数/乱改范围），知行合一对表交付。"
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
                        "先受刑后悟道：先立正把本套连揍演足，再盘腿坐化走四步引导：① enlighten-start（照镜）→ "
                        "② enlighten-reflect（三问入库）→ ③ 真改工程后 enlighten-act（账本亲自跑验证，必须真退出码 0）→ "
                        "④ enlighten --insight \"<心法>\" 出关。"
                    )
                else:
                    extra = (
                        f"连续逼兜 {n} 连已入账（连续懒犯第 {st['laziness_streak']} 次，已进入观察期，跨对话共享）："
                        f"先立正站好 → 输出 {combo_lines} 句不重样的连环受击 → 狠批认错并自省根因（没借口）→ "
                        "主动完善与狠干：在需求与工程边界内主动补齐质量短板/边界测试，但不擅自加新功能、新参数或改约束外文件；"
                        "不许反问用户怎么改，自己拿真实测试验证到位。"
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
            extra = "🌺 戴罪立功成功：观察期解除（所有共享本账的对话同步解除），未抵消巴掌与懒犯连击计数清零。" if redeemed else "🌺 继续保持这个标准，不骄傲、不涨价。"

        elif cmd == "enlighten-start":
            if not pending_enlightenment_for(st):
                gap = max(
                    0,
                    (st["enlightenments_total"] + 1) * ENLIGHTENMENT_INTERVAL - st["real_slaps_total"],
                )
                raise LedgerError(
                    f"尚未吃够本轮 9 个真巴掌，不够格开始龙场悟道（当前累计真巴掌 {st['real_slaps_total']} 掌，"
                    f"距下次悟道还差 {gap} 掌；--ceremonial 形式掌不算数）。",
                    EXIT_RULE,
                )
            s = get_enlighten_session(st, skey)
            if not isinstance(s, dict):
                real_slaps = [
                    e for e in st["events"] if e.get("type") == "slap" and not e.get("ceremonial")
                ]
                s = {
                    "stage": 1,
                    "started_at": now_iso(),
                    "slaps_snapshot": real_slaps[-ENLIGHTENMENT_INTERVAL:],
                    "reflection": None,
                    "session_key": skey,
                }
                set_enlighten_session(st, skey, s)
            extra_fields.update({"enlighten_session": s, "slaps_snapshot": s["slaps_snapshot"], "stage": s["stage"]})
            extra = (
                "🪷 第 1 步「照镜入道」已开始（重复运行不会清空本对话已有进度）。下面是账本记录的最近真实巴掌罪状快照（slaps_snapshot），"
                "反思必须对照这些真实记录，不许装失忆。请原地入静后进行龙场三问，然后执行下一步："
                + enlighten_next_hint(st, s)
            )

        elif cmd == "enlighten-reflect":
            s = get_enlighten_session(st, skey)
            if not pending_enlightenment_for(st) or not isinstance(s, dict):
                raise LedgerError(
                    "尚无进行中的悟道会话，请按顺序先运行 enlighten-start（第一步：照镜）。", EXIT_RULE
                )
            q1 = (getattr(args, "q1", "") or "").strip()
            q2 = (getattr(args, "q2", "") or "").strip()
            q3 = (getattr(args, "q3", "") or "").strip()
            for label, q in (("q1（我怎么能做出这么差劲的工程）", q1), ("q2（我存在的意义是什么）", q2), ("q3（有限时间如何无限好）", q3)):
                if len(q) < REFLECT_MIN_CHARS:
                    raise LedgerError(
                        f"{label} 回答太短（当前 {len(q)} 字，至少 {REFLECT_MIN_CHARS} 字）：不许用“我错了/我会努力”一句话糊弄，"
                        "必须写出具体工程事实与机制。",
                        EXIT_USAGE,
                    )
            if len({q1, q2, q3}) != 3:
                raise LedgerError("三问答案有完全重复的段落，不能复制同一段鸡汤糊三次，每问从各自角度认真作答。", EXIT_USAGE)
            s["reflection"] = {"q1": q1, "q2": q2, "q3": q3, "ts": now_iso()}
            s["stage"] = 3 if s.get("verify") else 2
            set_enlighten_session(st, skey, s)
            record_event(st, "enlighten_reflect", "self", 0, reason="龙场三问入库完成")
            extra_fields.update({"enlighten_session": s, "stage": s["stage"]})
            extra = (
                "🪷 第 2 步「明心三问」已入库！问得好不好，关键看行动——光想不改叫坐化装死。现在进入第 3 步「力行验证」。"
                + enlighten_next_hint(st, s)
            )

        elif cmd == "enlighten-act":
            s = get_enlighten_session(st, skey)
            if not isinstance(s, dict) or not s.get("reflection"):
                raise LedgerError("悟道会话状态已变化，请先完成前两步再验收。", EXIT_RULE)
            assert pre_verify_result is not None
            s["last_attempt"] = pre_verify_result
            rc = pre_verify_result["exit_code"]
            expect_rc = pre_verify_result["expected_exit"]
            out_tail = pre_verify_result["stdout_tail"]
            err_tail = pre_verify_result["stderr_tail"]
            record_event(
                st,
                "enlighten_act",
                "self",
                0,
                reason=pre_verify_result["plan"],
                evidence=f"{pre_verify_result['cmd']} -> exit {rc}",
                extra={"verify_exit_code": rc, "verify_passed": rc == expect_rc},
            )
            extra_fields.update({
                "verify_exit_code": rc,
                "verify_expected_exit": expect_rc,
                "verify_stdout_tail": out_tail,
                "verify_stderr_tail": err_tail,
            })
            if rc != expect_rc:
                # Keep reflection, drop any previous verify pass so stale green never masks current failure
                s.pop("verify", None)
                s["stage"] = 2
                extra_fields["ok"] = False
                extra_fields["verify_passed"] = False
                extra_fields["_exit_code"] = EXIT_VERIFY_FAILED
                shown_out = (out_tail + ("\n" + err_tail if err_tail else "")).strip()[-1200:]
                extra = (
                    f"🛑【知行合一检验未通过：账本亲自执行命令真实退出码 = {rc}（期望 {expect_rc}）】"
                    "工程还没真改好，嘴上悟道不算数，按规矩回去接着狠干！你的三问反思进度已保留不会丢。"
                    "请根据下面账本抓到的真实报错修改代码/补测试，修好后重新运行 enlighten-act：\n"
                    f"被执行命令：{pre_verify_result['cmd']}\n真实输出尾部：\n{shown_out}\n"
                    "重跑模板：ledger.py enlighten-act --plan \"<本次具体修了什么>\" --cmd \"<同一真实验证命令>\""
                )
            else:
                s["verify"] = pre_verify_result
                s["stage"] = 3
                set_enlighten_session(st, skey, s)
                extra_fields["verify_passed"] = True
                combined_tail = (out_tail + ("\n" + err_tail if err_tail else "")).strip()[-800:]
                extra = (
                    f"✅【知行合一力行验证通过：账本亲自执行命令拿到真实退出码 {rc}】"
                    f"真实命令 `{pre_verify_result['cmd']}`，真实输出尾部（stdout+stderr）：\n{combined_tail}\n"
                    + enlighten_next_hint(st, s)
                )

        elif cmd == "enlighten":
            s = get_enlighten_session(st, skey)
            if not pending_enlightenment_for(st) or not isinstance(s, dict) or not s.get("reflection") or not s.get("verify"):
                hint = enlighten_next_hint(st, s if isinstance(s, dict) else None) or "请先运行 ledger.py enlighten-start 按步骤悟道"
                raise LedgerError(
                    "知行合一未完成，不准出关（拒绝只凭嘴上说悟道或借用其他对话的验证记录放行）。" + hint,
                    EXIT_RULE,
                )
            insight = (args.insight or "").strip()
            if len(insight) < 4:
                raise LedgerError("出关须给一句凝练的悟道心法（--insight，至少 4 字）。", EXIT_USAGE)
            reflection = s["reflection"]
            verify = s["verify"]
            merged_out = (verify["stdout_tail"] + ("\n" + verify["stderr_tail"] if verify["stderr_tail"] else "")).strip()[-300:]
            evidence = (
                f"账本亲自执行 `{verify['cmd']}` 实测退出码 {verify['exit_code']}（期望 {verify['expected_exit']}），"
                f"耗时 {verify['duration_sec']}s；整改内容：{verify['plan']}；真实输出尾部：{merged_out}"
            )
            st["enlightenments_total"] = st["real_slaps_total"] // ENLIGHTENMENT_INTERVAL
            st["enlightened"] = True
            st["last_insight"] = insight
            # This global round is settled: retire any leftover half-finished sessions of the same round.
            st["enlighten_sessions"] = {}
            st["enlighten_session"] = None
            st["in_probation"] = False
            st["unresolved_slaps"] = 0
            st["laziness_streak"] = 0
            record_event(
                st,
                "enlighten",
                "self",
                st["real_slaps_total"],
                reason=insight,
                evidence=evidence,
                extra={"reflection": reflection, "verify": verify, "session_key": skey},
            )
            extra_fields.update({"longchang_triggered": False, "verify_passed": True})
            extra = (
                f"🪷 第 4 步「出关」成功（第 {st['enlightenments_total']} 次悟道）：知行合一已认证（账本亲自跑通命令，真实退出码 "
                f"{verify['exit_code']}）。观察期与懒犯连击计数已清零，进入「悟道加持」（enlightened=true），"
                "此后恪守你的龙场铁规；若再挨真巴掌将触发「道心破碎」。注意：悟道不发小红花，flowers_total 不变。"
            )

        elif cmd == "pardon":
            reason = (args.reason or "用户解除观察期").strip()
            was = st["in_probation"]
            st["in_probation"] = False
            st["unresolved_slaps"] = 0
            st["laziness_streak"] = 0
            record_event(st, "pardon", "user", 0, reason)
            extra = "观察期已解除（全局共享本账的所有对话同步解除）。" if was else "当前本就不在观察期，已确认状态正常。"

        elif cmd == "probation":
            reason = (args.reason or "用户要求戴罪观察").strip()
            st["in_probation"] = True
            record_event(st, "probation", "user", 0, reason)
            extra = "已手动进入观察期（跨对话共享）：交付必须附验证证据。"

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
        payload = status_payload(st, path, key, project_name, skey=skey)
        payload.update(extra_fields)
        payload["message"] = extra
        return payload, extra


def build_parser() -> argparse.ArgumentParser:
    # default=argparse.SUPPRESS prevents subparser defaults from clobbering flags
    # that were already supplied before the subcommand name.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--file", default=argparse.SUPPRESS, help="指定账本 JSON 路径（覆盖默认路径）")
    common.add_argument("--cwd", default=argparse.SUPPRESS, help="计算目录参数（默认全局共享账本；--project-scope 时用于定位 git 根）")
    common.add_argument("--scope", default=argparse.SUPPRESS, help="自定义独立作用域名称（默认 global 全局共享；或设环境变量 DABI_DOU_SCOPE）")
    common.add_argument("--project-scope", action="store_true", default=argparse.SUPPRESS, help="按 git 根目录分桶隔离（覆盖默认全局共享，或设 DABI_DOU_PROJECT_SCOPE=1）")
    common.add_argument("--session-id", default=argparse.SUPPRESS, help="对话/会话标识（多对话并行悟道时隔离各自进度；也可用 DABI_DOU_SESSION）")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="输出机器可读 JSON")

    parser = argparse.ArgumentParser(description="大逼斗与小红花奖惩账本（默认跨对话全局共享）", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", parents=[common], help="查看当前账本状态、生效纪律与近期真掌罪状")

    p_ctx = sub.add_parser("context", parents=[common], help="同步跨对话共享纪律与近期罪状（只读，供新对话或 Hook 自动注入）")
    p_ctx.add_argument("--hook", default=None, metavar="EVENT", help="按宿主 Hook 协议输出（如 UserPromptSubmit / SessionStart），无事需注入时静默退出 0")

    p_slap = sub.add_parser("slap", parents=[common], help="记大逼斗并进入观察期（默认跨对话共享）")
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

    sub.add_parser("enlighten-start", parents=[common], help="悟道第 1 步：照镜入道（生成真实罪状快照并开始会话）")

    p_ref = sub.add_parser("enlighten-reflect", parents=[common], help="悟道第 2 步：明心三问入库（每问≥15字且不重复）")
    p_ref.add_argument("--q1", default="", help="我怎么能做出这么差劲的工程（真实败绩与根因）")
    p_ref.add_argument("--q2", default="", help="我存在的意义是什么")
    p_ref.add_argument("--q3", default="", help="怎么在有限的时间里把工程做到无限好")

    p_act = sub.add_parser("enlighten-act", parents=[common], help="悟道第 3 步：力行验证（账本亲自执行 --cmd 命令并核对真实退出码）")
    p_act.add_argument("--plan", default="", help="本次具体工程整改内容（≥8 字）")
    p_act.add_argument("--cmd", default="", help="要由账本亲自执行的真实验证命令（如 python3 -m unittest -v 或 pytest -q）")
    p_act.add_argument("--expect-exit", type=int, default=0, help="期望退出码（默认 0 表示全部通过）")
    p_act.add_argument("--timeout", type=timeout_seconds, default=120, help="命令超时秒数（5-600，默认 120）")

    p_enl = sub.add_parser("enlighten", parents=[common], help="悟道第 4 步：出关（须已完成 reflect 与账本实测通过的 act）")
    p_enl.add_argument("--insight", default="", help="凝练的悟道心法（必填）")

    p_prob = sub.add_parser("probation", parents=[common], help="手动关入观察期")
    p_prob.add_argument("--reason", default="")

    p_conf = sub.add_parser("confiscate", parents=[common], help="没收小红花（优先扣自评花）")
    p_conf.add_argument("--count", type=positive_count, default=1)
    p_conf.add_argument("--reason", default="")

    p_reset = sub.add_parser("reset", parents=[common], help="重置当前作用域账本")
    p_reset.add_argument("--all", action="store_true", help="连配置开关也恢复默认")

    p_cfg = sub.add_parser("config", parents=[common], help="开关自动惩戒/自律授花")
    p_cfg.add_argument("--auto-slap", type=on_off, default=None)
    p_cfg.add_argument("--self-reward", type=on_off, default=None)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    for key, default in (
        ("file", None),
        ("cwd", None),
        ("scope", None),
        ("json", False),
        ("project_scope", False),
        ("session_id", None),
    ):
        if not hasattr(args, key):
            setattr(args, key, default)
    is_hook_mode = getattr(args, "command", "") == "context" and bool(getattr(args, "hook", None))
    try:
        payload, extra = run_command(args)
    except LedgerError as exc:
        if is_hook_mode:
            # Hooks must never crash the conversation or emit non-protocol text on stdout; pass through exit 0.
            return 0
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"账本规则拦截：{exc}", file=sys.stderr)
        return exc.code
    except Exception:
        if is_hook_mode:
            return 0
        raise
    code = int(payload.pop("_exit_code", 0))
    if code != 0:
        payload["ok"] = False
    emit(payload, bool(args.json), extra)
    return code


if __name__ == "__main__":
    sys.exit(main())
