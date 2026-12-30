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
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple
from typing import Dict
from typing import List
from typing import Optional
from typing import Tuple

from .context import _scope_label_of, build_hook_envelope, context_payload, status_payload
from .enlighten import enlighten_next_hint, parse_tests_run, run_verification_command, validate_act_command
from .grants import consume_grant, extract_user_prompt_from_hook, record_hook_user_intent
from .scope import prepare_scope_state, resolve_session_key, scope_key_for
from .state import ENLIGHTENMENT_INTERVAL, EXIT_RULE, EXIT_USAGE, EXIT_VERIFY_FAILED, LedgerError, MAX_COMBO_LINES, MAX_TASKS, PLAN_MIN_CHARS, REFLECT_MIN_CHARS, VERSION, archive_old_session_buckets, auto_combo_for_streak, default_project_state, get_enlighten_session, load_state, now_iso, pending_enlightenment_for, record_event, resolve_state_file, save_state, set_enlighten_session, state_lock

def run_command(args: argparse.Namespace) -> Tuple[Dict[str, Any], str]:
    path = resolve_state_file(args.file)
    cmd = args.command
    exclusive = cmd not in ("status", "context")

    hook_event = getattr(args, "hook", None) if cmd == "context" else None
    stdin_session = ""
    hook_stdin_obj: Dict[str, Any] = {}
    if cmd == "context" and hook_event:
        try:
            raw_in = sys.stdin.read(65536)
            if raw_in.strip():
                parsed = json.loads(raw_in)
                if isinstance(parsed, dict):
                    hook_stdin_obj = parsed
                    if isinstance(parsed.get("session_id"), str):
                        stdin_session = parsed["session_id"]
        except (ValueError, OSError):
            pass
    skey = resolve_session_key(getattr(args, "session_id", None), stdin_session)
    scope_arg = getattr(args, "scope", None) or os.environ.get("DABI_DOU_SCOPE") or None
    project_scope = bool(getattr(args, "project_scope", False)) or os.environ.get(
        "DABI_DOU_PROJECT_SCOPE", ""
    ).strip().lower() in ("1", "true", "on", "yes")
    key, project_name = scope_key_for(args.cwd, scope_arg, project_scope=project_scope, session_key=skey)

    # Hook mints user authorization grants from host-written transcript (sidecar only, ledger untouched).
    if cmd == "context" and hook_event == "UserPromptSubmit":
        record_hook_user_intent(path, skey, extract_user_prompt_from_hook(hook_stdin_obj))

    # Code-level enforcement of user forgiveness / user flower via one-time hook grants.
    grant_used: Optional[Dict[str, Any]] = None
    manual_override = False
    if cmd == "pardon" or (cmd == "reward" and getattr(args, "source", "user") == "user"):
        if bool(getattr(args, "allow_manual", False)):
            manual_override = True
        else:
            kind = "pardon" if cmd == "pardon" else "user_flower"
            need_cnt = 1 if cmd == "pardon" else int(getattr(args, "count", 1) or 1)
            grant_used = consume_grant(path, skey, kind, need_cnt)
            if grant_used is None:
                what = "用户原谅（pardon）令牌" if cmd == "pardon" else f"用户赏花令牌（需 {need_cnt} 朵额度）"
                raise LedgerError(
                    f"账本硬拦截：无有效{what}（宿主 Hook 未从用户真实消息签发，或令牌已用/过期/额度不足）。"
                    "模型严禁自行解罚或冒充用户亲授！如为人类终端手动记账请加 --allow-manual（会记入 manual_override 审计）。",
                    EXIT_RULE,
                )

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
        combined_out = pre_verify_result["stdout_tail"] + "\n" + pre_verify_result["stderr_tail"]
        pre_verify_result["tests_run"] = parse_tests_run(combined_out)
        tr = pre_verify_result["tests_run"]
        pre_verify_result["pass_ok"] = (
            pre_verify_result["exit_code"] == args.expect_exit and (tr is None or tr > 0)
        )

    with state_lock(path, exclusive=exclusive, create=exclusive):
        data, corrupt_seen = load_state(path)
        st = prepare_scope_state(data, key, persist=exclusive)
        extra = ""
        extra_fields: Dict[str, Any] = {}

        if cmd == "status":
            return status_payload(st, path, key, project_name, skey=skey), extra
        if cmd == "context":
            payload = context_payload(st, path, key, project_name, skey=skey, hook_event=None)
            payload["hook_event"] = hook_event
            if hook_event:
                cps: List[Dict[str, Any]] = [payload]
                usage_map = (data.get("session_scope_usage") or {}).get(skey) or {}
                if isinstance(usage_map, dict):
                    other_keys = [k for k in sorted(usage_map.keys(), key=lambda k: str(usage_map.get(k, "")), reverse=True) if k != key]
                    for ok in other_keys[:6]:
                        if ok not in data.get("projects", {}):
                            continue
                        ost = prepare_scope_state(data, ok, False)
                        opname = _scope_label_of(ok, ok)
                        cps.append(context_payload(ost, path, ok, opname, skey=skey, hook_event=None))
                payload["hook_output"] = build_hook_envelope(cps, hook_event)
            return payload, extra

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
                        "已进入当前账本观察期（仅当前会话账本，不影响其他会话）：之后每次声称完成都必须附刚跑过的验证证据；"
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
                        f"连续逼兜 {n} 连已入账（连续懒犯第 {st['laziness_streak']} 次，已进入当前账本观察期）："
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
            rev_extra = ({"grant_id": grant_used["id"], "grant_prompt": grant_used.get("prompt_excerpt", "")} if grant_used else ({"manual_override": True} if manual_override else None))
            record_event(st, "reward", source, args.count, reason, evidence=evidence, task=task, extra=rev_extra)
            extra = "🌺 当前账本戴罪立功成功：观察期解除，未抵消巴掌与懒犯连击计数清零。" if redeemed else "🌺 继续保持这个标准，不骄傲、不涨价。"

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
                extra={"verify_exit_code": rc, "verify_passed": pre_verify_result.get("pass_ok", False), "tests_run": pre_verify_result.get("tests_run")},
            )
            extra_fields.update({
                "verify_exit_code": rc,
                "verify_expected_exit": expect_rc,
                "verify_stdout_tail": out_tail,
                "verify_stderr_tail": err_tail,
                "tests_run": pre_verify_result.get("tests_run"),
            })
            verify_ok = bool(pre_verify_result.get("pass_ok", False))
            if not verify_ok:
                # Keep reflection, drop any previous verify pass so stale green never masks current failure
                s.pop("verify", None)
                s["stage"] = 2
                extra_fields["ok"] = False
                extra_fields["verify_passed"] = False
                extra_fields["_exit_code"] = EXIT_VERIFY_FAILED
                shown_out = (out_tail + ("\n" + err_tail if err_tail else "")).strip()[-1200:]
                fail_reason = (
                    "命令退出码为 0 但实际运行测试数为 0（Ran 0 tests 空测试集不算验证！）"
                    if rc == expect_rc and pre_verify_result.get("tests_run") == 0
                    else f"账本亲自执行命令真实退出码 = {rc}（期望 {expect_rc}）"
                )
                extra = (
                    f"🛑【知行合一检验未通过：{fail_reason}】"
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
                    f"✅【知行合一力行验证通过：账本亲自执行命令退出码 {rc}，实测测试数 {pre_verify_result.get('tests_run') if pre_verify_result.get('tests_run') is not None else '非计数检查'}】"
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
            par_extra = ({"grant_id": grant_used["id"], "grant_prompt": grant_used.get("prompt_excerpt", "")} if grant_used else ({"manual_override": True} if manual_override else None))
            record_event(st, "pardon", "user", 0, reason, extra=par_extra)
            extra = "当前账本观察期已解除。" if was else "当前本就不在观察期，已确认状态正常。"

        elif cmd == "probation":
            reason = (args.reason or "用户要求戴罪观察").strip()
            st["in_probation"] = True
            record_event(st, "probation", "user", 0, reason)
            extra = "已手动进入观察期（当前账本）：交付必须附验证证据。"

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
        if exclusive:
            if key != f"session:{skey}":
                usage = data.setdefault("session_scope_usage", {})
                if not isinstance(usage, dict):
                    usage = data["session_scope_usage"] = {}
                u = usage.setdefault(skey, {})
                if not isinstance(u, dict):
                    u = usage[skey] = {}
                u[key] = now_iso()
                for ks in sorted(list(u.keys()), key=lambda k: str(u.get(k, "")), reverse=True)[5:]:
                    u.pop(ks, None)
            archive_old_session_buckets(data)
        save_state(path, data, corrupt_seen)
        payload = status_payload(st, path, key, project_name, skey=skey)
        payload.update(extra_fields)
        payload["message"] = extra
        return payload, extra

