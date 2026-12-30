from __future__ import annotations

import argparse
import contextlib
import hashlib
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
from .turnaudit import handle_stop_hook, record_turn_start, record_turn_tool_use
from .enlighten import apply_enlighten_finish, enlighten_next_hint, parse_tests_run, run_verification_command, validate_act_command
from .grants import consume_grant, extract_user_prompt_from_hook, record_hook_user_intent
from .scope import prepare_scope_state, resolve_session_key, scope_key_for
from .state import effective_grant_mode_for, read_hook_sync_digest, write_hook_sync_digest, ENLIGHTENMENT_INTERVAL, EXIT_RULE, EXIT_USAGE, EXIT_VERIFY_FAILED, LedgerError, MAX_COMBO_LINES, MAX_TASKS, PLAN_MIN_CHARS, REFLECT_MIN_CHARS, VERSION, archive_old_session_buckets, auto_combo_for_streak, default_project_state, get_enlighten_session, load_state, now_iso, pending_enlightenment_for, record_event, resolve_state_file, save_state, set_enlighten_session, state_lock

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
        prompt_txt = extract_user_prompt_from_hook(hook_stdin_obj)
        record_hook_user_intent(path, skey, prompt_txt)
        record_turn_start(path, skey, prompt_txt)
    if cmd == "context" and hook_event == "PostToolUse":
        record_turn_tool_use(path, skey, hook_stdin_obj)
        return {"ok": True, "kind": "context", "hook_event": hook_event, "hook_output": None}, ""
    if cmd == "context" and hook_event == "Stop":
        return handle_stop_hook(path, key, skey, hook_stdin_obj), ""

    # Code-level enforcement of user forgiveness / user flower via one-time hook grants.
    grant_used: Optional[Dict[str, Any]] = None
    manual_override = False
    fallback_prompt_auth = False
    if cmd == "pardon" or (cmd == "reward" and getattr(args, "source", "user") == "user"):
        if bool(getattr(args, "allow_manual", False)):
            manual_override = True
        else:
            kind = "pardon" if cmd == "pardon" else "user_flower"
            need_cnt = 1 if cmd == "pardon" else int(getattr(args, "count", 1) or 1)
            grant_used = consume_grant(path, skey, kind, need_cnt)
            if grant_used is None and not manual_override:
                with state_lock(path, exclusive=False, create=False):
                    data_g, _ = load_state(path)
                    st_g = prepare_scope_state(data_g, key, persist=False)
                if effective_grant_mode_for(st_g) == "prompt_fallback":
                    fallback_prompt_auth = True
            if grant_used is None and not fallback_prompt_auth:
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
                    "尚未开始悟道，请先运行 ledger.py enlighten-reflect --q1 ... --q2 ... --q3 ...（自动内部照镜；也可先 enlighten-start）。", EXIT_RULE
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
        insight_pre = (getattr(args, "insight", "") or "").strip()
        if insight_pre and len(insight_pre) < 4:
            raise LedgerError("enlighten-act 的 --insight 若填写须至少 4 个字（不填则只验测试、稍后 enlighten 出关）。", EXIT_USAGE)
        cmd_str = validate_act_command(getattr(args, "cmd", ""))
        cwd_for_run = Path(args.cwd).expanduser().resolve() if getattr(args, "cwd", None) else Path.cwd().resolve()
        pre_verify_result = run_verification_command(cmd_str, args.timeout, cwd_for_run)
        pre_verify_result["plan"] = pre_plan
        pre_verify_result["expected_exit"] = args.expect_exit
        combined_out = pre_verify_result["stdout_tail"] + "\n" + pre_verify_result["stderr_tail"]
        pre_verify_result["tests_run"] = parse_tests_run(combined_out)
        tr = pre_verify_result["tests_run"]
        eff_min_tests = int(getattr(args, "min_tests", None) or st_pre.get("min_tests", 1) or 1)
        pre_verify_result["min_tests_required"] = eff_min_tests
        if tr is not None:
            count_ok = tr >= eff_min_tests
        else:
            # Custom assertion scripts without "Ran N tests" output stay supported at default min_tests=1.
            count_ok = eff_min_tests <= 1
        pre_verify_result["pass_ok"] = (
            pre_verify_result["exit_code"] == args.expect_exit and count_ok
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
                if hook_event == "UserPromptSubmit":
                    if payload["hook_output"] is not None:
                        txt_full = payload["hook_output"]["hookSpecificOutput"]["additionalContext"]
                        dg = hashlib.sha256(txt_full.encode("utf-8")).hexdigest()[:24]
                        prev = read_hook_sync_digest(path, skey)
                        if prev == dg:
                            last_crime_txt = ""
                            for cp in cps:
                                rc = cp.get("recent_crimes") or []
                                if rc and rc[0].get("reason"):
                                    last_crime_txt = str(rc[0]["reason"]).replace("\n", " ")[:24]
                                    break
                            micro_txt = (
                                f"🖐️ 账本约束状态同前（最近罪状：{last_crime_txt}）：报完成必附本回合真实验证，禁自解。"
                                if last_crime_txt
                                else "🖐️ 账本约束状态同前（观察期/欠账未解除）：报完成必附本回合真实验证，禁自解。"
                            )
                            payload["hook_output"] = {
                                "hookSpecificOutput": {
                                    "hookEventName": hook_event,
                                    "additionalContext": micro_txt,
                                }
                            }
                        else:
                            write_hook_sync_digest(path, skey, dg)
                    elif read_hook_sync_digest(path, skey):
                        write_hook_sync_digest(path, skey, "")
            return payload, extra

        if cmd == "slap":
            theatrical = bool(getattr(args, "theatrical", False) or st["theatrical"])
            sev = int(getattr(args, "severity", 1) or 1)
            n_slap = args.count if args.count is not None else {1: 1, 2: 3, 3: 5}.get(sev, 1)
            impact_target_s = ({1: 2, 2: 3, 3: 4} if not theatrical else {1: 3, 2: 5, 3: 7}).get(sev, 2)
            extra_fields["theatrical"] = theatrical
            extra_fields["impact_lines_target"] = impact_target_s
            extra_fields["slap_count"] = n_slap
            extra_fields["severity"] = sev
            source = args.source
            reason = (args.reason or "").strip()
            if source == "self" and not reason:
                raise LedgerError("自领大逼斗必须写明具体罪状（--reason），不许空打或编造。", EXIT_USAGE)
            if not reason:
                reason = "用户赏了大逼斗"
            if not st["auto_slap"] and source == "self":
                raise LedgerError("自动惩戒已关闭（auto_slap=off），自律大逼斗不执行；用户仍可手动下令。", EXIT_RULE)
            st["slaps_total"] += n_slap
            if args.ceremonial:
                # Form slap only: record count without imposing or extending probation.
                record_event(
                    st, "slap", source, n_slap, reason, severity=args.severity, ceremonial=True
                )
                extra = "已记形式掌（--ceremonial）：只累计巴掌数，不触发也不加重观察期。"
                if st["in_probation"]:
                    extra += "（当前仍保留此前的观察期状态。）"
            else:
                st["real_slaps_total"] += n_slap
                st["unresolved_slaps"] += n_slap
                st["in_probation"] = True
                st["laziness_streak"] += 1
                dao_broken = st["enlightened"]
                st["enlightened"] = False
                record_event(st, "slap", source, n_slap, reason, severity=args.severity)
                pending = pending_enlightenment_for(st)
                extra_fields["longchang_triggered"] = pending
                if pending:
                    extra = (
                        f"【九掌悟道触发：真巴掌累计 {st['real_slaps_total']}】先写 {extra_fields['impact_lines_target']} 行 💥 受击，随后走精简悟道："
                        "enlighten-reflect（自动照镜入库三问）→ 真改工程 → enlighten-act --cmd 真测试 --insight 心法一步出关（兼容分步 enlighten-start / enlighten）。"
                    )
                else:
                    extra = (
                        "进入当前账本观察期（模型禁自解）。挨完不白挨：先找根因与模块内完善点（不问用户怎么改、不加戏），"
                        "直接狠干并用真实测试绿勾对表交付。"
                    )
                if dao_broken:
                    extra += " 【道心破碎！悟道加持状态已被本次真巴掌打破，重新接受掌刑。】"

        elif cmd == "combo":
            theatrical = bool(getattr(args, "theatrical", False) or st["theatrical"])
            source = args.source
            reason = (args.reason or "").strip()
            if source == "self" and not reason:
                raise LedgerError("自领连续逼兜必须写明具体罪状（--reason），不许空打或编造。", EXIT_USAGE)
            if not st["auto_slap"] and source == "self":
                raise LedgerError("自动惩戒已关闭（auto_slap=off），自律连续逼兜不执行；用户仍可手动下令。", EXIT_RULE)
            n = args.count if args.count is not None else auto_combo_for_streak(st["laziness_streak"])
            combo_lines = min(n, MAX_COMBO_LINES)
            impact_target = (combo_lines if theatrical else min(3, combo_lines))
            st["slaps_total"] += n
            if not reason:
                reason = f"用户下令赏 {n} 连连续逼兜"
            if args.ceremonial:
                record_event(
                    st, "slap", source, n, reason, severity=args.severity, ceremonial=True, combo=n
                )
                extra = (
                    f"已记 {n} 连形式逼兜（--ceremonial）：只累计巴掌数，不触发也不加重观察期。"
                    f"写 {impact_target} 行 💥 受击并标“形式掌”（--theatrical 写满 {combo_lines} 行；无事不瞎改文件）。"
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
                        f"【九掌悟道触发：{n} 连使真巴掌累计 {st['real_slaps_total']}】先受刑后悟道：精悍写 "
                        f"{impact_target} 行 💥 受击，随后走精简悟道。"
                    )
                else:
                    extra = (
                        f"连续逼兜 {n} 连已入当前账本（懒犯第 {st['laziness_streak']} 次，观察期）。按 impact_lines_target 写 💥 受击、"
                        "短狠批认错自省与糖，随即狠干拿真实测试验证，禁 emo 罢工与假罪。"
                    )
                if dao_broken:
                    extra += " 【道心破碎！悟道加持状态已被本次真巴掌打破。】"
            extra_fields["impact_lines_target"] = impact_target
            extra_fields.update({"combo_count": n, "combo_lines": combo_lines, "theatrical": theatrical})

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
            rev_extra = ({"grant_mode": "hook_token", "grant_id": grant_used["id"], "grant_prompt": grant_used.get("prompt_excerpt", "")} if grant_used else ({"grant_mode": "manual_override", "manual_override": True} if manual_override else ({"grant_mode": "prompt_fallback", "unverified_user_intent": True} if fallback_prompt_auth else None)))
            record_event(st, "reward", source, args.count, reason, evidence=evidence, task=task, extra=rev_extra)
            extra = "🌺 当前账本戴罪立功成功：观察期解除，未抵消巴掌与懒犯连击计数清零。" if redeemed else "🌺 继续保持这个标准，不骄傲、不涨价。"
            if fallback_prompt_auth:
                extra += "（当前桶为无 Hook 降级授权 prompt_fallback，已留审计标记。）"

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
            extra = "🪷 照镜快照已内部存档（重复跑幂等）。" + enlighten_next_hint(st, s)

        elif cmd == "enlighten-reflect":
            if not pending_enlightenment_for(st):
                raise LedgerError("尚未吃够本轮 9 个真巴掌，悟道门槛未到，不能提前三问入库。", EXIT_RULE)
            s = get_enlighten_session(st, skey)
            auto_mirrored = not isinstance(s, dict)
            if auto_mirrored:
                real_slaps = [e for e in st["events"] if e.get("type") == "slap" and not e.get("ceremonial")]
                s = {
                    "stage": 1,
                    "started_at": now_iso(),
                    "slaps_snapshot": real_slaps[-ENLIGHTENMENT_INTERVAL:],
                    "reflection": None,
                    "session_key": skey,
                }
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
            extra_fields.update({"enlighten_session": s, "stage": s["stage"], "auto_mirrored": auto_mirrored})
            extra = "🪷 三问已入库" + ("（已自动内部照镜存档）" if auto_mirrored else "") + "。" + enlighten_next_hint(st, s)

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
                "min_tests_required": pre_verify_result.get("min_tests_required", 1),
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
                tr_num = pre_verify_result.get("tests_run")
                min_req = pre_verify_result.get("min_tests_required", 1)
                if rc == expect_rc and tr_num == 0:
                    fail_reason = "命令退出码为 0 但实际运行测试数为 0（Ran 0 tests 空测试集不算验证！）"
                elif rc == expect_rc and min_req > 1 and (tr_num is None or tr_num < min_req):
                    shown_tr = str(tr_num) if tr_num is not None else "未识别到 Ran N tests / N passed 统计"
                    fail_reason = f"测试充分度不足：要求至少 {min_req} 个测试，实测可解析测试数 = {shown_tr}（勿只跑一个芝麻测试敷衍，请跑足量测试套件）"
                else:
                    fail_reason = f"账本亲自执行命令真实退出码 = {rc}（期望 {expect_rc}）"
                extra = (
                    f"🛑【知行合一检验未通过：{fail_reason}】"
                    "工程还没真改好，嘴上悟道不算数，按规矩回去接着狠干！你的三问反思进度已保留不会丢。"
                    "请根据下面账本抓到的真实报错修改代码/补测试，修好后重新运行 enlighten-act：\n"
                    f"被执行命令：{pre_verify_result['cmd']}\n真实输出尾部：\n{shown_out}\n"
                    f"重跑模板：ledger.py enlighten-act --plan \"<本次具体修了什么>\" --cmd \"<同一真实验证命令>\""
                    + (f" --min-tests {min_req}" if min_req > 1 else "")
                )
            else:
                s["verify"] = pre_verify_result
                s["stage"] = 3
                set_enlighten_session(st, skey, s)
                insight_arg = (getattr(args, "insight", "") or "").strip()
                if insight_arg:
                    msg_fin, meta_fin = apply_enlighten_finish(st, s, insight_arg, skey)
                    extra_fields.update(meta_fin)
                    combined_short = (out_tail + ("\n" + err_tail if err_tail else "")).strip()[-240:]
                    extra = f"{msg_fin} 实测尾部：{combined_short}"
                else:
                    extra_fields["verify_passed"] = True
                    combined_tail = (out_tail + ("\n" + err_tail if err_tail else "")).strip()[-400:]
                    extra = f"✅ 账本实测通过（退出码 {rc}）。" + enlighten_next_hint(st, s)

        elif cmd == "enlighten":
            s = get_enlighten_session(st, skey)
            if not pending_enlightenment_for(st) or not isinstance(s, dict) or not s.get("reflection") or not s.get("verify"):
                hint = enlighten_next_hint(st, s if isinstance(s, dict) else None) or "请先运行 enlighten-start"
                raise LedgerError("知行合一未完成，不准出关。" + hint, EXIT_RULE)
            msg_fin, meta_fin = apply_enlighten_finish(st, s, (args.insight or "").strip(), skey)
            extra_fields.update(meta_fin)
            extra = msg_fin

        elif cmd == "pardon":
            reason = (args.reason or "用户解除观察期").strip()
            was = st["in_probation"]
            st["in_probation"] = False
            st["unresolved_slaps"] = 0
            st["laziness_streak"] = 0
            par_extra = ({"grant_mode": "hook_token", "grant_id": grant_used["id"], "grant_prompt": grant_used.get("prompt_excerpt", "")} if grant_used else ({"grant_mode": "manual_override", "manual_override": True} if manual_override else ({"grant_mode": "prompt_fallback", "unverified_user_intent": True} if fallback_prompt_auth else None)))
            record_event(st, "pardon", "user", 0, reason, extra=par_extra)
            extra = "当前账本观察期已解除。" if was else "当前本就不在观察期，已确认状态正常。"
            if fallback_prompt_auth:
                extra += "（当前桶为无 Hook 降级授权 prompt_fallback，已留审计标记。）"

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
                fresh["theatrical"] = st["theatrical"]
                fresh["min_tests"] = st["min_tests"]
                fresh["auto_audit"] = st["auto_audit"]
                fresh["grant_mode"] = st["grant_mode"]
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
            th_cfg = getattr(args, "theatrical_cfg", None)
            if th_cfg is not None:
                st["theatrical"] = th_cfg
                changed.append(f"theatrical={'on' if st['theatrical'] else 'off'}")
            mt_cfg = getattr(args, "min_tests_cfg", None)
            if mt_cfg is not None:
                st["min_tests"] = mt_cfg
                changed.append(f"min_tests={st['min_tests']}")
            aa_cfg = getattr(args, "auto_audit_cfg", None)
            if aa_cfg is not None:
                st["auto_audit"] = aa_cfg
                changed.append(f"auto_audit={st['auto_audit']}")
            gm_cfg = getattr(args, "grant_mode_cfg", None)
            if gm_cfg is not None:
                st["grant_mode"] = gm_cfg
                changed.append(f"grant_mode={gm_cfg}")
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
        payload["action_cmd"] = cmd
        return payload, extra

