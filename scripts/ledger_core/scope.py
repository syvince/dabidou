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
from typing import Tuple

from .state import DEFAULT_SESSION_KEY, GLOBAL_SCOPE_KEY, GLOBAL_SCOPE_NAME, MAX_SESSION_KEY_LEN, normalize_project

def find_project_root(cwd_arg: Optional[str]) -> Path:
    start = Path(cwd_arg).expanduser().resolve() if cwd_arg else Path.cwd().resolve()
    current = start
    for candidate in [current, *current.parents]:
        if (candidate / ".git").exists():
            return candidate
    return current


def scope_key_for(
    cwd_arg: Optional[str],
    scope_arg: Optional[str],
    project_scope: bool = False,
    session_key: str = DEFAULT_SESSION_KEY,
) -> Tuple[str, str]:
    """Resolve isolated bucket key. Default is ONE SESSION = ONE LEDGER bucket.

    - Default: session:<session_id> (stable across cwd changes inside one chat; distinct across chats)
    - Explicit --scope <name>: custom:<name> shared group (including manual --scope global -> "global")
    - Explicit --project-scope: git root path key (project group, never merged elsewhere)
    """
    if scope_arg:
        if scope_arg == GLOBAL_SCOPE_KEY:
            return GLOBAL_SCOPE_KEY, GLOBAL_SCOPE_NAME
        return f"custom:{scope_arg}", scope_arg
    if project_scope:
        root = find_project_root(cwd_arg)
        return str(root), f"项目:{root.name or root}"
    sk = (session_key or DEFAULT_SESSION_KEY)[:MAX_SESSION_KEY_LEN]
    return f"session:{sk}", f"会话({sk[-8:]})"


def resolve_session_key(session_arg: Optional[str], stdin_session: str = "") -> str:
    """Canonical session key shared by model Bash calls and hooks.

    Priority: --session-id > DABI_DOU_SESSION > ZCODE_SESSION_ID > CLAUDE_SESSION_ID
              > CLAUDE_CODE_SESSION_ID > hook stdin session_id > "default".
    In ZCode both Bash and hook subprocesses carry the same ZCODE_SESSION_ID,
    and hook stdin session_id is the same session id.
    """
    raw = (
        (session_arg or "").strip()
        or os.environ.get("DABI_DOU_SESSION", "").strip()
        or os.environ.get("ZCODE_SESSION_ID", "").strip()
        or os.environ.get("CLAUDE_SESSION_ID", "").strip()
        or os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
        or (stdin_session or "").strip()
    )
    return raw[:MAX_SESSION_KEY_LEN] if raw else DEFAULT_SESSION_KEY


def prepare_scope_state(data: Dict[str, Any], key: str, persist: bool = False) -> Dict[str, Any]:
    """Return ONLY the exact requested bucket, normalized. Never auto-merge other buckets.

    Legacy buckets from older versions stay untouched in data["projects"] for audit,
    and are never merged into session, project, custom, or global buckets.
    """
    projects = data.setdefault("projects", {})
    return normalize_project(projects.get(key))

