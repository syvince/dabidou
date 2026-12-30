"""Automatic per-turn verification audit via PostToolUse sidecar and Stop hook.

Invariants (never loop, never crash a session, never punish without evidence):
- PostToolUse only observes Bash/Edit/Write-like calls into a tiny per-ledger sidecar.
- Stop only audits when bucket auto_audit != off AND host stop_hook_active is falsy
  AND this turn key has not already been blocked by this ledger (second anti-loop guard).
- Trigger requires ALL: (a) model explicitly claims tests passed (negation-aware),
  (b) code source file was edited this turn, (c) zero test/verification Bash commands recorded.
- User prompt forbidding tests disables audit for that turn.
- Default mode 'remind' blocks continuation at most once asking model to run tests or state
  honestly that tests were not run; it never adds slap counts. Mode 'slap' also records 1 real slap.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .scope import prepare_scope_state
from .state import VERSION, load_state, normalize_project, now_iso, record_event, save_state, state_lock

WATCHED_TOOLS = {"Bash", "Edit", "Write", "MultiEdit", "NotebookEdit"}
CODE_FILE_RE = re.compile(r"\.(?:py|pyw|js|mjs|cjs|ts|tsx|jsx|go|rs|java|kt|c|h|cpp|hpp|cs|rb|php|swift|sh)$", re.I)
TEST_FORBID_PROMPT_RE = re.compile(r"(?:不许|不要|不用|禁止|别|无需|不准)[^。\n]{0,8}(?:跑|运行|执行)?\s*测试|别跑测试|不用测试")
CLAIM_PASS_RE = re.compile(
    r"(测试(?:已)?(?:全部|全都|均已)?(?:通过|全绿)|测试全绿|已跑通测试|跑通了[^。\n]{0,4}测试|验证全部通过|all\s+tests?\s+pass(?:ed)?|tests?\s+pass(?:ed)?|tests?\s+(?:are\s+)?green\b)",
    re.I,
)
NEGATION_BEFORE_RE = re.compile(r"(?:未|没|没有|尚未|无|不曾|不是|说)[^。\n]{0,4}$")

SEG_SPLIT_RE = re.compile(r"\s*(?:&&|\|\||;)\s*")
REAL_TEST_SEG_RE = re.compile(
    r"^(?:"
    r"(?:python3?\s+-m\s+(?:pytest|unittest)\b.*)"
    r"|pytest(?:\s+.*)?"
    r"|python3?\s+(?:\S*/)?(?:test_\S+|[^\s]*_test|run_tests?|check_\S+|verify_\S+)\.py(?:\s+.*)?"
    r"|go\s+test(?:\s+.*)?"
    r"|cargo\s+test(?:\s+.*)?"
    r"|npm\s+(?:run\s+)?test(?:\s+.*)?"
    r"|make\s+(?:test|check)(?:\s+.*)?"
    r"|\./(?:\S*/)?(?:[^\s/]*(?:test|check|verify))[^\s]*\.sh(?:\s+.*)?"
    r"|node\s+(?:\S*/)?[^\s]*(?:test|spec)\.(?:js|mjs|cjs|ts)(?:\s+.*)?"
    r")$"
)


def auto_audit_mode(value: str) -> str:
    v = (value or "").strip().lower()
    if v in ("off", "false", "0", "no", "关", "关闭"):
        return "off"
    if v in ("remind", "on", "true", "1", "提醒", "开"):
        return "remind"
    if v in ("slap", "punish", "抽", "掌"):
        return "slap"
    raise argparse.ArgumentTypeError("auto_audit 只能是 off、remind（拦截补测不加掌，默认）或 slap（拦截并记 1 真掌）")


def command_runs_tests(cmd: str) -> bool:
    """Return True if a Bash command string contains an executable test/verification segment."""
    import shlex

    if not cmd or "ledger.py" in cmd:
        return False
    for seg in SEG_SPLIT_RE.split(cmd):
        s = seg.strip()
        if not s or re.match(r"^(?:echo|printf)\b", s):
            continue
        # Strip leading env VAR=... assignments.
        s_norm = re.sub(r"^(?:[A-Z_]+=\S+\s+)+", "", s)
        if REAL_TEST_SEG_RE.match(s_norm):
            return True
        # Python invocation with optional interpreter flags (-B, -u, -O, -X ...): tokenize then strip flags.
        if re.match(r"^python(?:3(?:\.\d+)?)?\s+", s_norm):
            try:
                toks = shlex.split(s_norm)
            except ValueError:
                toks = s_norm.split()
            if toks and re.fullmatch(r"python(?:3(?:\.\d+)?)?", toks[0]):
                i = 1
                flag_only = {"-B", "-u", "-O", "-OO", "-E", "-I", "-s", "-S", "-q", "-d", "-v", "-x", "-P"}
                while i < len(toks):
                    t = toks[i]
                    if t in flag_only:
                        i += 1
                        continue
                    if t in ("-X", "-W") and i + 1 < len(toks):
                        i += 2
                        continue
                    if t.startswith(("-X", "-W")) and len(t) > 2:
                        i += 1
                        continue
                    break
                rest = toks[i:]
                if len(rest) >= 2 and rest[0] == "-m" and rest[1].split(".")[0] in ("unittest", "pytest"):
                    return True
                if len(rest) >= 1 and rest[0].endswith(".py"):
                    base = os.path.basename(rest[0])
                    if re.match(r"^(?:test_.*|run_tests?.*|check_.*|verify_.*|.*_test)\.py$", base):
                        return True
                if len(rest) >= 2 and rest[0] == "-c":
                    if re.search(r"\bassert\b|\bunittest\b|\bsubprocess\b", rest[1]):
                        return True
    return False


def claims_test_pass(text: str) -> bool:
    t = text or ""
    for m in CLAIM_PASS_RE.finditer(t):
        before = t[max(0, m.start() - 12):m.start()]
        if NEGATION_BEFORE_RE.search(before) or re.search(r"(?:\bnot\b|\bnever\b)\s*$", before, re.I):
            continue
        after = t[m.end():m.end() + 6]
        if after.startswith(("不了", "吗", "？")):
            continue
        return True
    return False


def turnaudit_path_for(state_file: Path) -> Path:
    return state_file.with_name(state_file.name + ".turnaudit.json")


def _read_sidecar_unlocked(sfile: Path) -> Dict[str, Any]:
    if not sfile.exists():
        return {"sessions": {}, "blocked_turns": {}}
    try:
        raw = json.loads(sfile.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw.setdefault("sessions", {})
            raw.setdefault("blocked_turns", {})
            if isinstance(raw["sessions"], dict) and isinstance(raw["blocked_turns"], dict):
                return raw
    except (ValueError, OSError):
        pass
    return {"sessions": {}, "blocked_turns": {}}


def _write_sidecar_unlocked(sfile: Path, data: Dict[str, Any]) -> None:
    sfile.parent.mkdir(parents=True, exist_ok=True)
    tmp = sfile.with_name(f"{sfile.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, sfile)


def _prune_sessions(data: Dict[str, Any], cap: int = 50) -> None:
    sess = data["sessions"]
    if len(sess) > cap:
        ordered = sorted(sess.keys(), key=lambda k: str((sess[k] or {}).get("ts", "")))
        for k in ordered[:len(sess) - cap]:
            sess.pop(k, None)
            data["blocked_turns"].pop(k, None)


def record_turn_start(state_file: Path, skey: str, prompt_text: str) -> None:
    sfile = turnaudit_path_for(state_file)
    with state_lock(sfile, exclusive=True, create=True):
        data = _read_sidecar_unlocked(sfile)
        data["sessions"][skey] = {
            "prompt": (prompt_text or "")[:500],
            "tools": [],
            "bash_cmds": [],
            "edited_files": [],
            "ts": now_iso(),
        }
        _prune_sessions(data)
        _write_sidecar_unlocked(sfile, data)


def record_turn_tool_use(state_file: Path, skey: str, hook_obj: Dict[str, Any]) -> None:
    tool_name = str(hook_obj.get("tool_name") or hook_obj.get("toolName") or "")
    if tool_name not in WATCHED_TOOLS:
        return
    tool_input = hook_obj.get("tool_input") if isinstance(hook_obj.get("tool_input"), dict) else {}
    if not tool_input and isinstance(hook_obj.get("toolInput"), dict):
        tool_input = hook_obj["toolInput"]
    sfile = turnaudit_path_for(state_file)
    with state_lock(sfile, exclusive=True, create=True):
        data = _read_sidecar_unlocked(sfile)
        ent = data["sessions"].get(skey)
        if not isinstance(ent, dict):
            ent = {"prompt": "", "tools": [], "bash_cmds": [], "edited_files": [], "ts": now_iso()}
            data["sessions"][skey] = ent
        tools = ent.setdefault("tools", [])
        if tool_name not in tools:
            tools.append(tool_name)
        ent["tools"] = tools[-60:]
        if tool_name == "Bash":
            cmd = str(tool_input.get("command") or "")[:1000]
            if cmd:
                ent.setdefault("bash_cmds", []).append(cmd)
                ent["bash_cmds"] = ent["bash_cmds"][-40:]
        elif tool_name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            fp = str(tool_input.get("file_path") or tool_input.get("path") or tool_input.get("notebook_path") or "")
            if fp:
                ent.setdefault("edited_files", []).append(fp)
                ent["edited_files"] = ent["edited_files"][-40:]
        ent["ts"] = now_iso()
        _prune_sessions(data)
        _write_sidecar_unlocked(sfile, data)


def _code_files_edited(files: List[Any]) -> List[str]:
    out: List[str] = []
    for f in files:
        s = str(f)
        if CODE_FILE_RE.search(s) and s not in out:
            out.append(s)
    return out


def evaluate_turn_audit(turn_entry: Dict[str, Any], assistant_text: str) -> Optional[Dict[str, Any]]:
    """Pure decision helper (unit-testable): returns audit detail dict when suspicious, else None."""
    text = assistant_text or ""
    prompt = str(turn_entry.get("prompt") or "")
    if TEST_FORBID_PROMPT_RE.search(prompt):
        return None
    if not claims_test_pass(text):
        return None
    code_files = _code_files_edited(turn_entry.get("edited_files") or [])
    if not code_files:
        return None
    bash_cmds = [str(c) for c in (turn_entry.get("bash_cmds") or [])]
    if any(command_runs_tests(c) for c in bash_cmds):
        return None
    return {
        "code_files": code_files[:3],
        "bash_count": len(bash_cmds),
        "excerpt": text.strip().replace("\n", " ")[:120],
    }


def _load_bucket_state(state_file: Path, key: str) -> Dict[str, Any]:
    # Clean sessions that never received a slap may have no ledger file / bucket on disk yet;
    # they still deserve default audit behavior (not silent exemption).
    if state_file.exists():
        try:
            with state_lock(state_file, exclusive=False, create=False):
                data, _ = load_state(state_file)
            if key in (data.get("projects") or {}):
                return prepare_scope_state(data, key, persist=False)
        except OSError:
            pass
    return normalize_project({})


def _assistant_text_from_hook(hook_obj: Dict[str, Any]) -> str:
    txt = hook_obj.get("last_assistant_message") or hook_obj.get("responseText")
    if isinstance(txt, str) and txt.strip():
        return txt
    tp = hook_obj.get("transcript_path") or hook_obj.get("transcriptPath")
    if isinstance(tp, str) and tp:
        try:
            p = Path(tp)
            if p.is_file() and p.stat().st_size <= 32 * 1024 * 1024:
                last = ""
                with p.open("r", encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except ValueError:
                            continue
                        msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
                        role = msg.get("role") or obj.get("role") or obj.get("type")
                        if role != "assistant":
                            continue
                        content = msg.get("content")
                        if isinstance(content, str) and content.strip():
                            last = content
                        elif isinstance(content, list):
                            parts = [b.get("text", "") for b in content if isinstance(b, dict) and isinstance(b.get("text"), str)]
                            if parts:
                                last = " ".join(parts)
                return last
        except OSError:
            return ""
    return ""


def handle_stop_hook(state_file: Path, key: str, skey: str, hook_obj: Dict[str, Any]) -> Dict[str, Any]:
    base_payload = {"ok": True, "kind": "context", "hook_event": "Stop", "hook_output": None}
    st = _load_bucket_state(state_file, key)
    mode = st.get("auto_audit", "remind")
    if mode in ("off", False, None, ""):
        return base_payload

    active_flag = hook_obj.get("stop_hook_active", hook_obj.get("stopHookActive", False))
    if active_flag:
        return base_payload

    turn_id = str(hook_obj.get("turnId") or hook_obj.get("turn_id") or "")
    msg_text = _assistant_text_from_hook(hook_obj)
    sfile = turnaudit_path_for(state_file)

    # Step 1 (sidecar lock only): read turn record & atomically claim one-time block token.
    with state_lock(sfile, exclusive=True, create=True):
        sdata = _read_sidecar_unlocked(sfile)
        ent = sdata["sessions"].get(skey)
        if not isinstance(ent, dict):
            # No recorded turn tools => cannot prove code was edited this turn; stay silent (no false positive).
            return base_payload
        blocked_list = sdata["blocked_turns"].setdefault(skey, [])
        dedup_key = turn_id or hashlib.sha256((ent.get("ts", "") + "|" + msg_text[:80]).encode("utf-8")).hexdigest()[:16]
        if dedup_key in blocked_list:
            return base_payload

        detail = evaluate_turn_audit(ent, msg_text)
        if detail is None:
            return base_payload
        blocked_list.append(dedup_key)
        sdata["blocked_turns"][skey] = blocked_list[-20:]
        _write_sidecar_unlocked(sfile, sdata)

    # Step 2 (ledger exclusive lock, only when recording slap or always for audit event): record audit.
    reason = str(detail["excerpt"])
    files_desc = ", ".join(os.path.basename(f) for f in detail["code_files"])
    if mode == "slap":
        action_desc = "已按当前桶 auto_audit=slap 规则记 1 个真掌并进入观察期"
    else:
        action_desc = "已记 auto_audit 审计事件（remind 模式不加掌）"
    cont_reason = (
        f"🖐️ 账本自动审计（C3 未验证声称完成嫌疑，{action_desc}；每回合最多拦截一次）："
        f"你本轮修改了代码文件（{files_desc}）并声称测试通过，但账本未记录到本轮任何测试/验证命令执行。"
        "请立即用工具真实运行项目测试或验证命令并据实汇报；若确实未跑或本改动无需测试，"
        "请把结论如实改为“代码已改，尚未运行测试验证”（严禁编造测试输出）。完成这一次补测或如实更正后即可结束。"
    )

    with state_lock(state_file, exclusive=True, create=True):
        data, corrupt_seen = load_state(state_file)
        st_mut = prepare_scope_state(data, key, persist=True)
        cnt = int(st_mut.get("auto_audit_count", 0) or 0) + 1
        st_mut["auto_audit_count"] = cnt
        record_event(st_mut, "auto_audit", "auto", 0, reason=f"Stop 自动审计拦截：{files_desc} 声称测试通过但未记录测试执行", extra={"assistant_excerpt": reason, "auto_audit_mode": mode})
        if mode == "slap":
            st_mut["slaps_total"] += 1
            st_mut["real_slaps_total"] += 1
            st_mut["unresolved_slaps"] += 1
            st_mut["in_probation"] = True
            st_mut["laziness_streak"] += 1
            st_mut["enlightened"] = False
            record_event(st_mut, "slap", "auto", 1, reason=f"自动审计 C3：未跑测试声称测试通过（{files_desc}）", severity=2)
            data.setdefault("projects", {})[key] = st_mut
        else:
            data.setdefault("projects", {})[key] = st_mut
        data["version"] = VERSION
        save_state(state_file, data, corrupt_seen)

    base_payload["hook_output"] = {"decision": "block", "reason": cont_reason}
    base_payload["auto_audit_triggered"] = True
    base_payload["auto_audit_mode"] = mode
    return base_payload
