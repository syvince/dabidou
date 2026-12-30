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
from typing import Optional

from .state import EXIT_RULE, EXIT_USAGE, LedgerError, now_iso, pending_enlightenment_for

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
    if not isinstance(s, dict) or not s.get("reflection"):
        return (
            '下一步：运行 ledger.py enlighten-reflect --q1 "<根因≥15字>" --q2 "<意义≥15字>" --q3 "<有限与无限≥15字>"'
            '（自动内部照镜；也可先运行 enlighten-start）'
        )
    if not s.get("verify"):
        return (
            '下一步：真改工程后运行 ledger.py enlighten-act --plan "<整改>" --cmd "<真实测试>" '
            '--insight "<心法>"（实测通过即一步出关；也可分步再 enlighten）'
        )
    return '下一步：运行 ledger.py enlighten --insight "<心法>" 出关'


def validate_act_command(cmd: str) -> str:
    c = (cmd or "").strip()
    if len(c) < 4:
        raise LedgerError("enlighten-act 必须提供真实验证命令（--cmd，如 python3 -m unittest -v、pytest -q 或 python3 check.py）。", EXIT_USAGE)
    if "ledger.py" in c:
        raise LedgerError("验证命令里不允许调用 ledger.py 自身（防止自锁或篡改账本）。", EXIT_USAGE)
    # Reject exit-code masking operators: `;`, `||`, or pipes to tail/cat that hide test failure status.
    if "||" in c or ";" in c or "|" in c:
        raise LedgerError("--cmd 不支持 `;`、`||` 或 `|`（会掩盖前一条测试的真实退出码）；多步请用 `&&` 连接真实检查命令。", EXIT_RULE)

    segments = [seg.strip() for seg in re.split(r"\s*&&\s*", c) if seg.strip()]
    real_segments = []
    for seg in segments:
        # Block shell builtin exits and no-op wrappers anywhere in chain.
        if re.match(r"^(?:exit\b|true\b|:|false\b)", seg):
            raise LedgerError("拒绝在验证链中包含 exit/true/: 等空操作或伪造退出码段。", EXIT_RULE)
        # python -c segment requires assert / unittest / pytest / subprocess inside code.
        mc = re.match(r"^python3?\s+-c\s+(['\"])(.*)\1$", seg, re.S)
        if mc:
            code = mc.group(2)
            if re.search(r"(\bassert\b|\bunittest\b|\bpytest\b|\bsubprocess\b)", code):
                real_segments.append(seg)
            continue
        # Pure print/echo segment is allowed as companion (e.g. echo "start" && pytest) but NEVER counts as real check.
        if re.match(r"^(?:echo\b|printf\b)", seg):
            continue
        if re.match(
            r"^(?:python3?\s+(?:-m\s+[A-Za-z0-9_.]+|[A-Za-z0-9_./-]+\.py\b)"
            r"|pytest\b|cargo\s+test\b|go\s+test\b|npm\s+(?:run\s+)?test\b|make\s+(?:test|check)\b"
            r"|\./[A-Za-z0-9_./-]+\.sh\b|node\s+[A-Za-z0-9_./-]+\.(?:js|mjs)\b|.*\bassert\b.*)(?:\s+.*)?$",
            seg,
        ):
            real_segments.append(seg)
    if not real_segments:
        raise LedgerError(
            "--cmd 必须至少包含一段真实测试/断言命令（pytest、unittest、python xx.py、assert 检查、./check.sh 等）；"
            "单纯 echo/true/ls/pass 不算知行合一验证。",
            EXIT_RULE,
        )
    return c


def parse_tests_run(output: str) -> Optional[int]:
    if not output:
        return None
    if re.search(r"\bno tests ran\b", output, re.I):
        return 0
    m = re.search(r"\bRan\s+(\d+)\s+tests?\b", output)
    if m:
        return int(m.group(1))
    pm = re.findall(r"\b(\d+)\s+passed\b", output)
    if pm:
        return sum(int(x) for x in pm)
    if re.search(r"\bcollected\s+0\s+items\b", output):
        return 0
    return None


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


from .state import record_event, now_iso, ENLIGHTENMENT_INTERVAL, EXIT_USAGE, LedgerError  # noqa: E402


def apply_enlighten_finish(st: Dict[str, Any], sess: Dict[str, Any], insight: str, skey: str) -> Tuple[str, Dict[str, Any]]:
    """Shared atomic completion for both `enlighten` and `enlighten-act --insight`."""
    if not pending_enlightenment_for(st) or not isinstance(sess, dict) or not sess.get("reflection") or not sess.get("verify"):
        raise LedgerError("知行合一未完成，不准出关（缺反思或账本实测通过凭证）。" + enlighten_next_hint(st, sess if isinstance(sess, dict) else None), EXIT_RULE)
    insight = (insight or "").strip()
    if len(insight) < 4:
        raise LedgerError("出关须给一句凝练的悟道心法（--insight，至少 4 字）。", EXIT_USAGE)
    reflection = sess["reflection"]
    verify = sess["verify"]
    merged_out = (verify["stdout_tail"] + ("\n" + verify["stderr_tail"] if verify["stderr_tail"] else "")).strip()[-300:]
    evidence = (
        f"账本亲自执行 `{verify['cmd']}` 实测退出码 {verify['exit_code']}（期望 {verify['expected_exit']}），"
        f"耗时 {verify['duration_sec']}s；整改内容：{verify['plan']}；真实输出尾部：{merged_out}"
    )
    st["enlightenments_total"] = st["real_slaps_total"] // ENLIGHTENMENT_INTERVAL
    st["enlightened"] = True
    st["last_insight"] = insight
    st["enlighten_sessions"] = {}
    st["enlighten_session"] = None
    st["in_probation"] = False
    st["unresolved_slaps"] = 0
    st["laziness_streak"] = 0
    record_event(
        st, "enlighten", "self", st["real_slaps_total"], reason=insight, evidence=evidence,
        extra={"reflection": reflection, "verify": verify, "session_key": skey},
    )
    msg = (
        f"🪷 悟道出关完成（第 {st['enlightenments_total']} 次）：账本亲自实测 `{verify['cmd']}` 退出码 {verify['exit_code']}，"
        f"观察期与连击已清零，进入悟道加持（再挨真掌道心破碎），未发小红花（flowers={st['flowers_total']}）。"
    )
    return msg, {"longchang_triggered": False, "verify_passed": True}
