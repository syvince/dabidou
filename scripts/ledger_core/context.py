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

from .enlighten import enlighten_next_hint, enlighten_stage_label
from .state import DEFAULT_SESSION_KEY, ENLIGHTENMENT_INTERVAL, GLOBAL_SCOPE_KEY, auto_combo_for_streak, effective_grant_mode_for, get_enlighten_session, pending_enlightenment_for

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


def discipline_rules_for(st: Dict[str, Any], scope_key: str = "") -> List[str]:
    rules: List[str] = []
    if st["in_probation"]:
        rules.append(
            "观察期生效（仅当前账本）：每次声称完成必须附本回合刚跑的真实验证输出，未跑就说未验证；"
            "禁止 --source self 自评小红花解观察期；糖不抵巴掌账；模型不得自调 pardon 自解。"
            "仅用户明确原谅（持有效 Hook 令牌 pardon）、用户亲授小红花或悟道出关可解除。"
        )
    if pending_enlightenment_for(st):
        rules.append("欠九掌悟道：enlighten-reflect 三问（自动照镜）→ 真改工程 → enlighten-act --cmd 真测试 --insight 出关（分步兼容 enlighten-start / enlighten），reward/pardon 跳不过。")
    elif st["enlightened"]:
        rules.append("悟道加持中（enlightened=true）：再挨非 ceremonial 真掌立即道心破碎，恪守铁规。")
    if st["laziness_streak"] > 0:
        rules.append(f"连续懒犯 {st['laziness_streak']} 次：下一次自动 combo 为 {auto_combo_for_streak(st['laziness_streak'])} 连（3→5→7 升档）。")
    if scope_key.startswith("custom:") or scope_key == GLOBAL_SCOPE_KEY:
        rules.append("当前为显式共享组账本：只与共用同一 --scope 的对话共享；解罚只解本共享组。")
    elif not scope_key.startswith("custom:") and not scope_key.startswith("session:"):
        rules.append("当前为项目共享桶账本：同项目共享、跨项目隔离；解罚只解本项目桶。")
    else:
        rules.append("默认按会话隔离：一个会话一本独立账（不同会话各自独立，换目录不变账）；其他会话挨的巴掌与你无关。")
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
        "theatrical": st["theatrical"],
        "min_tests": st["min_tests"],
        "auto_audit": st["auto_audit"],
        "auto_audit_count": st["auto_audit_count"],
        "grant_mode": st["grant_mode"],
        "effective_grant_mode": effective_grant_mode_for(st),
        "self_reward": st["self_reward"],
        "self_reward_tasks": list(st["self_reward_tasks"]),
        "recent_events": list(st["events"][-5:]),
        "recent_crimes": recent_crimes_for(st),
        "discipline": discipline_rules_for(st, key),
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
        lines.append("🧾 本账本近期真掌罪状（勿重犯）：")
        for c in crimes[:3]:
            reason = str(c.get("reason", "")).replace("\n", " ")[:70]
            lines.append(f"  - [{_short_ts(c.get('ts', ''))}] ×{c.get('count', 1)} {reason}")
    return "\n".join(lines)


def emit(payload: Dict[str, Any], as_json: bool, extra_text: str = "") -> None:
    if payload.get("kind") == "context" and payload.get("hook_event"):
        if payload.get("hook_output") is not None:
            print(json.dumps(payload["hook_output"], ensure_ascii=False))
        return
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif payload.get("kind") == "context":
        print(payload["text"])
    elif payload.get("kind") == "status" and payload.get("action_cmd") in (
        "slap", "combo", "reward", "pardon", "config", "probation",
        "enlighten-start", "enlighten-reflect", "enlighten-act", "enlighten", "confiscate",
    ):
        sc = str(payload.get("scope_key", ""))
        short_sc = sc if len(sc) <= 24 else ("…" + sc[-22:])
        print(
            f"[账本回执] 掌{payload.get('slaps_total')} 花{payload.get('flowers_total')}"
            f" 观察期={'是' if payload.get('in_probation') else '否'} 连懒{payload.get('laziness_streak')}"
            f" 受击行{payload.get('impact_lines_target', '-')} 桶={short_sc}"
            + (" 授权=prompt降级" if payload.get("effective_grant_mode") == "prompt_fallback" else "")
        )
        if extra_text:
            lines = [ln for ln in extra_text.splitlines() if ln.strip()]
            limit = 12 if ("未通过" in extra_text[:14] or "硬拦截" in extra_text[:14]) else 3
            print("\n".join(lines[:limit]))
    else:
        print(render_status(payload))
        if extra_text:
            print(extra_text)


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
        f"🖐️🌺 账本已同步（作用域：{project_name}）｜大逼斗 {base['slaps_total']}（未抵消 {base['unresolved_slaps']}）"
        f"｜小红花 {base['flowers_total']}｜状态：{prob_txt}"
    )
    subline = f"🪷 真巴掌累计 {base['real_slaps_total']} 掌（{lc_txt}）｜连续懒犯 {base['laziness_streak']}（下一套自动 {base['next_auto_combo']} 连）"
    lines = [head, subline, "📏 当前账本生效纪律："]
    for r in base["discipline"]:
        lines.append(f"  - {r}")
    if base["recent_crimes"]:
        lines.append("🧾 本账本近期真掌罪状（对照避免重犯）：")
        for c in base["recent_crimes"][:5]:
            reason = c["reason"].replace("\n", " ")[:90]
            lines.append(f"  - [{_short_ts(c['ts'])}] ×{c['count']} {reason}")
    full_text = "\n".join(lines)

    hook_output: Optional[Dict[str, Any]] = None
    if hook_event:
        hook_output = build_hook_envelope([base], hook_event)
    base.update({"text": full_text, "hook_event": hook_event, "hook_output": hook_output})
    return base


def _scope_label_of(key: str, fallback: str) -> str:
    if key.startswith("custom:"):
        return f"共享组({key[7:]})"
    if key == GLOBAL_SCOPE_KEY:
        return "手动全局组"
    return fallback


def _bucket_active(base: Dict[str, Any], hook_event: str) -> bool:
    return bool(
        base["in_probation"]
        or base["pending_enlightenment"]
        or base["unresolved_slaps"] > 0
        or base["laziness_streak"] > 0
        or (hook_event == "SessionStart" and (base["slaps_total"] > 0 or base["flowers_total"] > 0))
    )


def hook_lines_for(base: Dict[str, Any], hook_event: str) -> List[str]:
    if not _bucket_active(base, hook_event):
        return []
    label = _scope_label_of(base["scope_key"], base["project"])
    st_txt = "观察期" if base["in_probation"] else "正常"
    lines = [
        f"🖐️🌺 账本[{label}] 大逼斗 {base['slaps_total']}（未抵消 {base['unresolved_slaps']}）｜小红花 {base['flowers_total']}｜{st_txt}"
    ]
    if base["in_probation"]:
        lines.append("- 观察期：完成必附本回合真实验证；禁自评花/自调 pardon；仅用户原谅/亲授花/悟道可解。")
    if base["pending_enlightenment"]:
        lines.append("- 欠九掌悟道：enlighten-reflect 三问（自动照镜）→ 真改工程 → enlighten-act --cmd 真测试 --insight 出关（兼容 enlighten-start 分步），reward/pardon 跳不过。")
    if base["laziness_streak"] > 0:
        lines.append(f"- 连懒 {base['laziness_streak']} 次，下次自动 combo {base['next_auto_combo']} 连。")
    for c in base["recent_crimes"][:2]:
        lines.append(f"- 罪状 ×{c['count']} {c['reason'].replace(chr(10), ' ')[:70]}")
    return lines


def build_hook_envelope(cpayloads: List[Dict[str, Any]], hook_event: str) -> Optional[Dict[str, Any]]:
    sections: List[List[str]] = []
    for c in cpayloads:
        ls = hook_lines_for(c, hook_event)
        if ls:
            sections.append(ls)
        if len(sections) >= 3:
            break
    if not sections:
        return None
    text = "\n".join("\n".join(sec) for sec in sections[:3])
    return {"hookSpecificOutput": {"hookEventName": hook_event, "additionalContext": text}}

