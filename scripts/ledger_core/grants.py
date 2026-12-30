"""Hook-issued one-time user intent grants for pardon and user-flower rewards."""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from .state import GRANT_TTL_SECONDS, now_iso, state_lock

CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _parse_cn_num(s: str) -> int:
    if s.isdigit():
        return int(s)
    if "十" in s:
        parts = s.split("十", 1)
        tens = CN_DIGITS.get(parts[0], 1) if parts[0] else 1
        ones = CN_DIGITS.get(parts[1], 0) if len(parts) > 1 and parts[1] else 0
        return tens * 10 + ones
    return sum(CN_DIGITS.get(ch, 0) for ch in s) or 1


def detect_user_intents(prompt: str) -> Dict[str, int]:
    text = (prompt or "").strip()
    if not text:
        return {"pardon": 0, "flower": 0}
    neg_pardon = re.search(r"(不原谅|别原谅|不赦免|不解除观察|不取消观察|不能解除|不许解除|不准解除|不想原谅|不会原谅)", text)
    pos_pardon = re.search(r"(原谅|饶了你|饶恕|赦免|解除观察期|观察期解除|取消观察期|不用观察了|不罚了|免罚|pardon)", text, re.I)
    pardon = 0 if (neg_pardon or not pos_pardon) else 1
    neg_flower = re.search(r"(没收|扣回|收回去|收回小红花|不配|别给[^。]{0,4}花|不许[^。]{0,4}花|不准[^。]{0,4}花|取消[^。]{0,4}花)", text)
    flower = 0
    if not neg_flower:
        flower_kw = ("小红花" in text and re.search(r"(奖励|赏|亲授|颁发|给你|送你|发你)", text))
        n_num = re.search(r"(?:奖励|赏)你\s*([0-9]{1,2}|[一二两三四五六七八九十]{1,3})\s*朵", text)
        if flower_kw or n_num:
            m = re.search(r"([0-9]{1,2}|[一二两三四五六七八九十]{1,3})\s*朵", text)
            cnt = _parse_cn_num(m.group(1)) if m else 1
            flower = max(1, min(50, cnt))
    return {"pardon": pardon, "flower": flower}


def grants_path_for(state_file: Path) -> Path:
    return state_file.with_name(state_file.name + ".grants.json")


def _write_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _prune_items(items: Any) -> list:
    now_epoch = time.time()
    valid = []
    for g in (items if isinstance(items, list) else []):
        if not isinstance(g, dict):
            continue
        if int(g.get("remaining", 0)) <= 0:
            continue
        if float(g.get("expires_at", 0)) <= now_epoch:
            continue
        valid.append(g)
    return valid


def record_hook_user_intent(state_file: Path, session_key: str, prompt_text: str) -> Dict[str, int]:
    intents = detect_user_intents(prompt_text)
    if not intents["pardon"] and not intents["flower"]:
        return intents
    gfile = grants_path_for(state_file)
    with state_lock(gfile, exclusive=True, create=True):
        raw = {}
        if gfile.exists():
            try:
                loaded = json.loads(gfile.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw = loaded
            except (ValueError, OSError):
                raw = {}
        items = _prune_items(raw.get("grants"))
        now_ep = time.time()
        base = {
            "expires_at": now_ep + GRANT_TTL_SECONDS,
            "session_key": session_key,
            "source": "UserPromptSubmit",
            "prompt_excerpt": (prompt_text or "").strip()[:120],
            "created_at": now_iso(),
        }
        if intents["pardon"]:
            g = dict(base)
            g.update({"id": uuid.uuid4().hex[:16], "type": "pardon", "remaining": 1})
            items.append(g)
        if intents["flower"]:
            g = dict(base)
            g.update({"id": uuid.uuid4().hex[:16], "type": "user_flower", "remaining": intents["flower"]})
            items.append(g)
        raw["grants"] = items[-40:]
        _write_json_atomic(gfile, raw)
    return intents


def consume_grant(state_file: Path, session_key: str, kind: str, count: int = 1) -> Optional[Dict[str, Any]]:
    gfile = grants_path_for(state_file)
    if not gfile.exists():
        return None
    with state_lock(gfile, exclusive=True, create=False):
        if not gfile.exists():
            return None
        raw = {}
        try:
            raw = json.loads(gfile.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            raw = {}
        orig_items = list(raw.get("grants")) if isinstance(raw, dict) else []
        items = _prune_items(orig_items)
        matched_idx = None
        for i, g in enumerate(items):
            if g.get("session_key") == session_key and g.get("type") == kind and int(g.get("remaining", 0)) >= count:
                matched_idx = i
                break
        if matched_idx is None:
            if len(items) != len(orig_items):
                _write_json_atomic(gfile, {"grants": items})
            return None
        g = items[matched_idx]
        g["remaining"] = int(g["remaining"]) - count
        info = {
            "id": g["id"],
            "type": kind,
            "source": g.get("source", "UserPromptSubmit"),
            "prompt_excerpt": g.get("prompt_excerpt", ""),
        }
        items = [x for x in items if int(x.get("remaining", 0)) > 0]
        _write_json_atomic(gfile, {"grants": items})
        return info


def extract_user_prompt_from_hook(stdin_data: Dict[str, Any]) -> str:
    direct = stdin_data.get("prompt")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    tp = stdin_data.get("transcript_path") or stdin_data.get("transcriptPath")
    if not isinstance(tp, str) or not tp:
        return ""
    try:
        p = Path(tp)
        if not p.is_file() or p.stat().st_size > 4 * 1024 * 1024:
            return ""
        last_text = ""
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                msg = obj.get("message") if isinstance(obj, dict) else None
                if not isinstance(msg, dict) or msg.get("role") != "user":
                    continue
                content = msg.get("content")
                if isinstance(content, str):
                    last_text = content
                elif isinstance(content, list):
                    texts = [b.get("text", "") for b in content if isinstance(b, dict) and isinstance(b.get("text"), str)]
                    if texts:
                        last_text = " ".join(texts)
        return last_text[-4000:].strip()
    except OSError:
        return ""
