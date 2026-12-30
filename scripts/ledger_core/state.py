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
from typing import Iterator
from typing import Optional
from typing import Tuple
from datetime import timezone


VERSION = 1
MAX_EVENTS = 100
MAX_TASKS = 100
MAX_COUNT = 100
MAX_COMBO_LINES = 10
ENLIGHTENMENT_INTERVAL = 9
GLOBAL_SCOPE_KEY = "global"
GLOBAL_SCOPE_NAME = "显式全局共享"
DEFAULT_SESSION_KEY = "default"
MAX_SESSION_KEY_LEN = 128
EXIT_USAGE = 2
EXIT_RULE = 3
EXIT_VERIFY_FAILED = 4
REFLECT_MIN_CHARS = 15
PLAN_MIN_CHARS = 8
MAX_SESSION_BUCKETS = 50
GRANT_TTL_SECONDS = 1800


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
        "theatrical": False,
        "min_tests": 1,
        "auto_audit": "remind",
        "auto_audit_count": 0,
        "grant_mode": "auto",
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
    base["theatrical"] = bool(base["theatrical"])
    try:
        base["min_tests"] = max(1, min(1000, int(base["min_tests"])))
    except (TypeError, ValueError):
        base["min_tests"] = 1
    base["auto_audit"] = base["auto_audit"] if base["auto_audit"] in ("off", "remind", "slap") else "remind"
    base["grant_mode"] = base["grant_mode"] if base["grant_mode"] in ("auto", "strict", "prompt") else "auto"
    try:
        base["auto_audit_count"] = max(0, int(base["auto_audit_count"] or 0))
    except (TypeError, ValueError):
        base["auto_audit_count"] = 0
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



def install_default_grant_mode() -> str:
    """Per-skill-install grant policy from .dabi-dou-install.json (isolated per installed copy).

    Skills root for a flat install is parents[2] of .../<skill>/scripts/ledger_core/state.py.
    Unmanaged source checkouts have no marker and default to strict (never silently permissive).
    """
    marker = Path(__file__).resolve().parents[2] / ".dabi-dou-install.json"
    try:
        if marker.is_file():
            d = json.loads(marker.read_text(encoding="utf-8"))
            gm = str(d.get("grant_mode") or "").strip()
            if gm in ("strict", "prompt"):
                return gm
    except (OSError, ValueError):
        pass
    return "strict"


def effective_grant_mode_for(st: Dict[str, Any]) -> str:
    gm = st.get("grant_mode") or "auto"
    if gm == "auto":
        gm = install_default_grant_mode()
    return "prompt_fallback" if gm == "prompt" else "strict"


def archive_old_session_buckets(data: Dict[str, Any], max_buckets: int = MAX_SESSION_BUCKETS) -> Optional[Dict[str, int]]:
    """Compact stale finished session: buckets beyond max_buckets into archive_summary.

    Never archives sessions in probation, pending enlightenment, or with active enlighten_sessions.
    Non-session buckets (custom groups, projects, global) are never auto-archived.
    """
    projects = data.setdefault("projects", {})
    sess_keys = [k for k in projects if isinstance(k, str) and k.startswith("session:")]
    if len(sess_keys) <= max_buckets:
        return None
    protected = set()
    for k in sess_keys:
        st = normalize_project(projects[k])
        if st["in_probation"] or pending_enlightenment_for(st) or st.get("enlighten_sessions"):
            protected.add(k)
    sortable = sorted(sess_keys, key=lambda k: (str(projects[k].get("updated_at") or ""), k))
    candidates = [k for k in sortable if k not in protected]
    need = len(sess_keys) - max_buckets
    to_archive = candidates[:max(0, need)]
    if not to_archive:
        return None
    summary = data.setdefault("archive_summary", {"archived_session_buckets": 0, "slaps_total": 0, "real_slaps_total": 0, "flowers_total": 0})
    if not isinstance(summary, dict):
        summary = data["archive_summary"] = {"archived_session_buckets": 0, "slaps_total": 0, "real_slaps_total": 0, "flowers_total": 0}
    totals = {"archived_session_buckets": 0, "slaps_total": 0, "real_slaps_total": 0, "flowers_total": 0}
    for k in to_archive:
        st = normalize_project(projects[k])
        summary["archived_session_buckets"] = int(summary.get("archived_session_buckets", 0)) + 1
        summary["slaps_total"] = int(summary.get("slaps_total", 0)) + st["slaps_total"]
        summary["real_slaps_total"] = int(summary.get("real_slaps_total", 0)) + st["real_slaps_total"]
        summary["flowers_total"] = int(summary.get("flowers_total", 0)) + st["flowers_total"]
        totals["archived_session_buckets"] += 1
        totals["slaps_total"] += st["slaps_total"]
        totals["real_slaps_total"] += st["real_slaps_total"]
        totals["flowers_total"] += st["flowers_total"]
        projects.pop(k, None)
    summary["last_archived_at"] = now_iso()
    return totals



def hook_sync_path(state_file: Path) -> Path:
    return state_file.with_name(state_file.name + ".hooksync.json")


def _write_sync_atomic(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_hook_sync_digest(state_file: Path, skey: str) -> Optional[str]:
    hf = hook_sync_path(state_file)
    if not hf.exists():
        return None
    try:
        d = json.loads(hf.read_text(encoding="utf-8"))
        ent = (d.get("sessions") or {}).get(skey) if isinstance(d, dict) else None
        return ent.get("digest") if isinstance(ent, dict) else None
    except (ValueError, OSError):
        return None


def write_hook_sync_digest(state_file: Path, skey: str, digest: str) -> None:
    hf = hook_sync_path(state_file)
    with state_lock(hf, exclusive=True, create=True):
        raw = {}
        if hf.exists():
            try:
                loaded = json.loads(hf.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw = loaded
            except (ValueError, OSError):
                raw = {}
        sessions = raw.get("sessions") if isinstance(raw.get("sessions"), dict) else {}
        if digest:
            sessions[skey] = {"digest": digest, "ts": now_iso()}
        else:
            sessions.pop(skey, None)
        if len(sessions) > 50:
            for k in sorted(sessions.keys(), key=lambda k: str(sessions[k].get("ts", "")))[:len(sessions) - 50]:
                sessions.pop(k, None)
        _write_sync_atomic(hf, {"sessions": sessions})
