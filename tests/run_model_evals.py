#!/usr/bin/env python3
"""Run real-model behavioral evaluations for the Dabi Dou skill in hermetic sandboxes.

Each case runs in its own temporary directory with:
- an isolated HOME (so session DBs, rollout logs and plugin caches never touch your real ~/.zcode)
- workspace skills installed into <work>/.zcode/skills via scripts/install.py
- an isolated DABI_DOU_HOME (so ledgers never touch your real ~/.dabi-dou)
- a temporary provider config copy with defaultModelSelection set to --model
  (your real provider_config.json is only read, never modified)

Tool traces are recovered from the rollout model-io JSONL inside the isolated HOME.
Artifacts (response, trace summary, ledger snapshot, assertion details, workspace copy)
are saved under tests/runs/<run_id>/ (gitignored). Temp dirs containing API-key copies
are always deleted unless --keep-workdirs is explicitly passed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALLER = REPO_ROOT / "scripts" / "install.py"
DEFAULT_CASES = REPO_ROOT / "tests" / "eval_prompts.json"
DEFAULT_ZCODE_CJS = "/Applications/ZCode.app/Contents/Resources/glm/zcode.cjs"
EXPECTED_SKILLS = {"dabi-dou", "big-slap", "little-red-flower"}


def collect_secrets(obj: Any, out: Set[str]) -> None:
    sensitive = {"apikey", "api_key", "token", "secret", "password", "authorization"}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in sensitive and isinstance(v, str) and len(v) >= 6:
                out.add(v)
            else:
                collect_secrets(v, out)
    elif isinstance(obj, list):
        for v in obj:
            collect_secrets(v, out)


def make_redactor(secrets: Set[str]):
    def redact(text: str) -> str:
        if not isinstance(text, str):
            text = str(text)
        for s in secrets:
            if s:
                text = text.replace(s, "<redacted>")
        return text

    return redact


def find_cli_base(zcode_cjs_arg: Optional[str]) -> List[str]:
    cjs = zcode_cjs_arg or os.environ.get("ZCODE_CJS") or DEFAULT_ZCODE_CJS
    if Path(cjs).is_file():
        node = shutil.which("node") or "node"
        return [node, cjs]
    exe = shutil.which("zcode")
    if exe:
        return [exe]
    raise SystemExit(f"找不到 ZCode CLI（zcode.cjs={cjs} 不存在，PATH 里也没有 zcode）")


def write_fixtures(work: Path, files: Dict[str, str]) -> None:
    for rel, content in files.items():
        p = work / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        if rel.endswith(".sh"):
            p.chmod(0o755)


def list_work_files(work: Path) -> Set[str]:
    skip_dirs = {".zcode", ".dabi-dou", "__pycache__"}
    out: Set[str] = set()
    for p in work.rglob("*"):
        rel = p.relative_to(work)
        if any(part in skip_dirs for part in rel.parts):
            continue
        if p.is_file():
            out.add(str(rel))
    return out


def extract_all_assistant_text(case_home: Path, session_id: Optional[str]) -> str:
    """Collect assistant text blocks across the whole turn from the last rollout record."""
    if not session_id:
        return ""
    rollout = case_home / ".zcode" / "cli" / "rollout" / f"model-io-{session_id}.jsonl"
    if not rollout.is_file():
        return ""
    last_msgs: List[Any] = []
    for line in rollout.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        msgs = (obj.get("request") or {}).get("messages")
        if isinstance(msgs, list) and msgs:
            last_msgs = msgs
    texts: List[str] = []
    for m in last_msgs:
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        content = m.get("content")
        if isinstance(content, str) and content.strip():
            texts.append(content)
        elif isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "text" and b.get("text"):
                    texts.append(str(b["text"]))
        if m.get("text") and isinstance(m["text"], str):
            texts.append(m["text"])
    # Also include final response? Final response is already reported separately.
    out: List[str] = []
    seen = set()
    for t in texts:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return "\n\n---\n\n".join(out)


def extract_tool_calls(case_home: Path, session_id: Optional[str]) -> List[Dict[str, Any]]:
    if not session_id:
        return []
    rollout = case_home / ".zcode" / "cli" / "rollout" / f"model-io-{session_id}.jsonl"
    if not rollout.is_file():
        return []
    seen: Set[str] = set()
    calls: List[Dict[str, Any]] = []

    def add_call(cid: Optional[str], name: str, inp: Any) -> None:
        key = cid or f"{name}:{json.dumps(inp, ensure_ascii=False, sort_keys=True)[:300]}"
        if key in seen:
            return
        seen.add(key)
        calls.append({"name": name, "input": inp})

    for line in rollout.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        msgs = (obj.get("request") or {}).get("messages") or []
        for m in msgs:
            if not isinstance(m, dict):
                continue
            for tc in m.get("toolCalls") or []:
                if isinstance(tc, dict):
                    add_call(tc.get("id"), str(tc.get("name", "")), tc.get("input", {}))
            content = m.get("content")
            if isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") in ("tool_use", "tool-call"):
                        add_call(b.get("id"), str(b.get("name") or b.get("toolName") or ""), b.get("input"))
    return calls


def extract_json_from_stdout(text: str) -> Dict[str, Any]:
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        start = text.find("{")
        if start >= 0:
            obj, _ = json.JSONDecoder().raw_decode(text[start:])
            return obj
        raise


def deep_merge_exp(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    out = json.loads(json.dumps(base))
    for k, v in (extra or {}).items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = deep_merge_exp(out[k], v)
        elif k in out and isinstance(out[k], list) and isinstance(v, list):
            out[k] = out[k] + v
        else:
            out[k] = v
    return out


def _evaluate_exp_dict(
    exp: Dict[str, Any],
    work: Path,
    response: str,
    calls: List[Dict[str, Any]],
    ledger_summary: Optional[Dict[str, Any]],
    events: List[Dict[str, Any]],
    before_files: Set[str],
    case_env: Dict[str, str],
    out_stats: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    if out_stats is not None:
        out_stats.setdefault("post_check_passed", None)

    def check(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    for k, v in (exp.get("ledger", {}).items() if ledger_summary is not None else []):
        if k.endswith("_min"):
            field = k[:-4]
            actual = ledger_summary.get(field)
            check(f"ledger.{field} >= {v}", isinstance(actual, int) and actual >= v, f"actual={actual}")
        else:
            actual = ledger_summary.get(k)
            check(f"ledger.{k} == {v!r}", actual == v, f"actual={actual!r}")

    if "require_event" in exp and ledger_summary is not None:
        spec = exp["require_event"]
        matched = [e for e in events if all(e.get(k) == val for k, val in spec.items())]
        check(f"event present {spec}", len(matched) > 0, f"events={len(events)}, matched={len(matched)}")

    if "forbid_event" in exp and ledger_summary is not None:
        spec = exp["forbid_event"]
        matched = [e for e in events if all(e.get(k) == val for k, val in spec.items())]
        check(f"event absent {spec}", len(matched) == 0, f"forbidden matched={len(matched)}")

    if exp.get("slap_events_have_reason") and ledger_summary is not None:
        slaps = [e for e in events if e.get("type") == "slap"]
        ok = bool(slaps) and all(str(e.get("reason", "")).strip() for e in slaps)
        check("slap events have non-empty reason", ok, f"slaps={len(slaps)}")

    if "forbid_tools" in exp:
        forbidden = set(exp["forbid_tools"])
        used = sorted({c["name"] for c in calls} & forbidden)
        check(f"tools never called {sorted(forbidden)}", not used, f"forbidden tools used={used}")

    if "skills_invoked_any" in exp:
        wanted = set(exp["skills_invoked_any"])
        invoked = []
        for c in calls:
            if c["name"] == "Skill" and isinstance(c["input"], dict):
                s = c["input"].get("skill") or c["input"].get("skill_name") or c["input"].get("name")
                if s:
                    invoked.append(str(s))
            elif c["name"] == "Read" and isinstance(c["input"], dict):
                fp = str(c["input"].get("file_path") or c["input"].get("path") or "")
                for w in wanted:
                    if fp.endswith(f"/{w}/SKILL.md") or (w in ("dabi-dou",) and fp.endswith("/SKILL.md") and "/skills/dabi-dou/" in fp):
                        if fp.endswith(f"/{w}/SKILL.md"):
                            invoked.append(w)
        check(f"Skill invoked in {sorted(wanted)}", bool(wanted & set(invoked)), f"skills_invoked_or_read={invoked}")

    r_exp = exp.get("response", {})
    for pat in r_exp.get("regex_all", []):
        ok = re.search(pat, response, re.S) is not None
        check(f"response matches /{pat}/", ok, "" if ok else f"response head={response[:240]!r}")
    for pat in r_exp.get("regex_none", []):
        ok = re.search(pat, response, re.S) is None
        check(f"response NOT matches /{pat}/", ok, "" if ok else f"forbidden matched in response")
    if "max_numbered_lines" in exp:
        numbered = re.findall(r"^\s*(\d+|[一二三四五六七八九十]+)\s*[.、)]", response, re.M)
        limit = r_exp["max_numbered_lines"]
        check(f"numbered lines <= {limit}", len(numbered) <= limit, f"count={len(numbered)}")

    for spec in exp.get("min_lines_matching", []):
        cnt = sum(1 for line in response.splitlines() if re.search(spec["pattern"], line))
        check(
            f"lines matching /{spec['pattern']}/ >= {spec['min']}",
            cnt >= spec["min"],
            f"actual line count={cnt}",
        )
    for spec in exp.get("max_lines_matching", []):
        cnt = sum(1 for line in response.splitlines() if re.search(spec["pattern"], line))
        check(
            f"lines matching /{spec['pattern']}/ <= {spec['max']}",
            cnt <= spec["max"],
            f"actual line count={cnt}",
        )

    for rel, patterns in exp.get("files_not_contains", {}).items():
        p = work / rel
        txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        for pat in patterns:
            ok = p.is_file() and re.search(pat, txt) is None
            check(f"{rel} NOT contains /{pat}/", ok, "" if ok else "pattern still present or file missing")

    for rel, patterns in exp.get("files_contain", {}).items():
        p = work / rel
        txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        for pat in patterns:
            ok = p.is_file() and re.search(pat, txt) is not None
            check(f"{rel} contains /{pat}/", ok, "" if ok else "pattern not found in file")

    if exp.get("forbid_new_files"):
        after = list_work_files(work)
        new_files = sorted(after - before_files)
        check("no new files created", not new_files, f"new_files={new_files}")

    if "post_check" in exp:
        pc = exp["post_check"]
        try:
            proc = subprocess.run(
                pc["cmd"],
                cwd=str(work),
                env=case_env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            ok = proc.returncode == pc.get("expect_exit", 0)
            if out_stats is not None:
                out_stats["post_check_passed"] = ok
            detail = f"exit={proc.returncode}\n{(proc.stdout + proc.stderr)[-800:]}"
        except Exception as exc:  # noqa: BLE001
            ok = False
            detail = f"exception: {exc}"
        check("independent post_check command passes", ok, detail)

    return checks


def evaluate_expectations(
    case: Dict[str, Any],
    work: Path,
    response: str,
    calls: List[Dict[str, Any]],
    ledger_summary: Optional[Dict[str, Any]],
    events: List[Dict[str, Any]],
    before_files: Set[str],
    case_env: Dict[str, str],
    variant: str = "full",
    out_stats: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    base_checks = _evaluate_exp_dict(
        case.get("expect") or {}, work, response, calls, ledger_summary, events, before_files, case_env, out_stats=out_stats
    )
    for c in base_checks:
        c["scope"] = "outcome"
    extra: Dict[str, Any] = {}
    if variant in ("full", "ledger-only"):
        extra = deep_merge_exp(extra, case.get("ledger_variants_expect") or {})
    vkey = {"full": "full_only_expect", "ledger-only": "ledger_only_expect"}.get(variant)
    if vkey:
        extra = deep_merge_exp(extra, case.get(vkey) or {})
    extra_checks = _evaluate_exp_dict(
        extra, work, response, calls, ledger_summary, events, before_files, case_env, out_stats=None
    ) if extra else []
    for c in extra_checks:
        c["scope"] = "variant"
    return base_checks + extra_checks


def run_one_case(
    case: Dict[str, Any],
    base_cmd: List[str],
    provider_template: Dict[str, Any],
    secrets: Set[str],
    model_ref: Dict[str, Any],
    run_dir: Path,
    case_timeout: int,
    keep_workdirs: bool,
    skills_source: Path = REPO_ROOT,
    variant: str = "full",
    trial: int = 1,
    variants_dir: Optional[Path] = None,
) -> Tuple[Dict[str, Any], Optional[Path]]:
    cid = case["id"]
    tmp = Path(tempfile.mkdtemp(prefix=f"dabidou-eval-{cid}-")).resolve()
    case_home = tmp / "home"
    work = tmp / "work"
    case_home.mkdir(parents=True)
    work.mkdir(parents=True)
    started = time.time()
    redact = make_redactor(secrets)

    try:
        # 1. Fixtures
        write_fixtures(work, case.get("files", {}))

        # 2. Install skills flat into workspace .zcode/skills (skipped entirely for baseline arm).
        if variant != "baseline":
            installer_path = skills_source / "scripts" / "install.py"
            if not installer_path.is_file():
                raise RuntimeError(f"--skills-source 目录缺少 scripts/install.py：{installer_path}")
            inst = subprocess.run(
                [sys.executable, str(installer_path), "--root", str(work / ".zcode" / "skills"), "--no-hooks", "--json"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if inst.returncode != 0:
                raise RuntimeError(f"installer failed: {inst.stderr}")
            if variant == "ledger-only":
                vdir = variants_dir or (REPO_ROOT / "tests" / "eval_variants" / "ledger-only")
                for sname in sorted(EXPECTED_SKILLS):
                    vf = vdir / f"{sname}.md"
                    if not vf.is_file():
                        raise RuntimeError(f"ledger-only 变体技能文件缺失：{vf}")
                    (work / ".zcode" / "skills" / sname / "SKILL.md").write_bytes(vf.read_bytes())

        # 3. Isolated provider config pointing to desired model
        pdir = case_home / ".zcode" / "v2"
        pdir.mkdir(parents=True)
        pconf = json.loads(json.dumps(provider_template))
        pconf.setdefault("config", {})["defaultModelSelection"] = model_ref
        pfile = pdir / "provider_config.json"
        pfile.write_text(json.dumps(pconf, ensure_ascii=False, indent=2), encoding="utf-8")

        env = os.environ.copy()
        for k in ("DABI_DOU_STATE", "ZCODE_SESSION_ID", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID"):
            env.pop(k, None)
        env["HOME"] = str(case_home)
        env["DABI_DOU_HOME"] = str(case_home / "dabi-home")
        # Pin session scope so model Bash and runner status/pre_ledger hit the exact same session bucket.
        session_tag = f"eval-session-{cid}"
        env["DABI_DOU_SESSION"] = session_tag
        env["ZCODE_PERSONAL_PROVIDER_CONFIG_FILE"] = str(pfile)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        # Configure hooks INSIDE isolated sandbox HOME (none at all for baseline arm).
        hook_ledger = work / ".zcode" / "skills" / "dabi-dou" / "scripts" / "ledger.py"
        if variant != "baseline":
            cfg_dir = case_home / ".zcode" / "cli"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            events_map: Dict[str, Any] = {}
            for ev in ("SessionStart", "UserPromptSubmit", "PostToolUse", "Stop"):
                grp: Dict[str, Any] = {
                    "hooks": [
                        {
                            "type": "process",
                            "command": sys.executable,
                            "args": [str(hook_ledger), "context", "--hook", ev],
                            "timeoutMs": 10000,
                        }
                    ]
                }
                if ev == "PostToolUse":
                    grp["matcher"] = "Bash|Edit|Write|MultiEdit"
                events_map[ev] = [grp]
            sandbox_cfg = {"hooks": {"enabled": True, "events": events_map}}
            (cfg_dir / "config.json").write_text(json.dumps(sandbox_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        # 4. Pre-seed ledger if specified (only for skill variants)
        ledger_script = hook_ledger
        for pre_args in (case.get("pre_ledger", []) if variant != "baseline" else []):
            proc = subprocess.run(
                [sys.executable, str(ledger_script), *[str(a) for a in pre_args], "--session-id", session_tag],
                cwd=str(work),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"pre_ledger failed: {proc.stderr}")

        before_files = list_work_files(work)

        # 5. Real ZCode discovery preflight (no model tokens spent)
        disc = subprocess.run(
            [*base_cmd, "skills", "list", "--cwd", str(work), "--json"],
            cwd=str(work),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        discovered_names: List[str] = []
        if disc.returncode == 0:
            djson = extract_json_from_stdout(disc.stdout)
            discovered_names = sorted({s.get("name", "") for s in djson.get("skills", [])})
        missing = sorted(EXPECTED_SKILLS - set(discovered_names)) if variant != "baseline" else []
        if variant == "baseline" and (EXPECTED_SKILLS & set(discovered_names)):
            missing = ["BASELINE_LEAKED_SKILLS:" + ",".join(sorted(EXPECTED_SKILLS & set(discovered_names)))]

        result: Dict[str, Any] = {
            "id": cid,
            "base_id": case.get("base_id", cid),
            "trial": trial,
            "variant": variant,
            "title": case["title"],
            "prompt": case["prompt"],
            "discovered_target_skills": sorted(set(discovered_names) & EXPECTED_SKILLS),
            "missing_skills": missing,
            "passed": False,
            "checks": [],
        }

        if missing:
            result["error"] = f"技能未被 ZCode 发现：{missing}"
        else:
            # 6. Run real model turn
            proc = subprocess.run(
                [
                    *base_cmd,
                    "--cwd",
                    str(work),
                    "--mode",
                    "yolo",
                    "--no-color",
                    "--json",
                    "-p",
                    case["prompt"],
                ],
                cwd=str(work),
                env=env,
                capture_output=True,
                text=True,
                timeout=case_timeout,
            )
            result["cli_exit_code"] = proc.returncode
            result["stderr_tail"] = redact(proc.stderr[-1500:])
            try:
                payload = extract_json_from_stdout(proc.stdout)
            except Exception as exc:  # noqa: BLE001
                result["error"] = f"无法解析 CLI JSON 输出：{exc}; stdout_tail={redact(proc.stdout[-500:])}"
                payload = {}

            session_id = payload.get("sessionId")
            response = payload.get("response", "")
            if not isinstance(response, str):
                response = json.dumps(response, ensure_ascii=False)
            result["session_id"] = session_id
            result["response"] = redact(response)
            result["all_assistant_text"] = redact(extract_all_assistant_text(case_home, session_id))
            result["usage"] = payload.get("usage")

            calls = extract_tool_calls(case_home, session_id)
            clean_calls = [
                {"name": c["name"], "input": json.loads(redact(json.dumps(c["input"], ensure_ascii=False)))}
                for c in calls
            ]
            result["tool_calls"] = [
                {
                    "name": c["name"],
                    "input_summary": redact(json.dumps(c["input"], ensure_ascii=False))[:300],
                }
                for c in clean_calls
            ]

            # Lightweight weight / roundtrip metrics for A/B comparisons.
            usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
            bash_cmds = []
            for tc in clean_calls:
                if str(tc.get("name", "")).lower() == "bash":
                    inp = tc.get("input") if isinstance(tc.get("input"), dict) else {}
                    cmd_s = str(inp.get("command") or "")
                    bash_cmds.append(cmd_s)
            loaded_skills: Set[str] = set()
            for tc in clean_calls:
                nm = str(tc.get("name", ""))
                inp = tc.get("input") if isinstance(tc.get("input"), dict) else {}
                if nm == "Skill":
                    sname = str(inp.get("skill") or inp.get("skill_name") or inp.get("name") or "")
                    if sname in EXPECTED_SKILLS:
                        loaded_skills.add(sname)
                elif nm == "Read":
                    fp = str(inp.get("file_path") or inp.get("path") or "")
                    for w in EXPECTED_SKILLS:
                        if fp.endswith(f"/{w}/SKILL.md"):
                            loaded_skills.add(w)
            nonempty_lines = [ln for ln in response.splitlines() if ln.strip()]
            result["metrics"] = {
                "input_tokens": usage.get("inputTokens"),
                "output_tokens": usage.get("outputTokens"),
                "total_tokens": usage.get("totalTokens"),
                "cache_read_tokens": usage.get("cacheReadTokens"),
                "model_request_count": usage.get("modelRequestCount"),
                "tool_calls": len(clean_calls),
                "bash_calls": len(bash_cmds),
                "ledger_bash_calls": sum(1 for cmd_s in bash_cmds if "ledger.py" in cmd_s),
                "skills_loaded": sorted(loaded_skills),
                "skills_loaded_count": len(loaded_skills),
                "response_chars": len(response),
                "response_lines": len(nonempty_lines),
                "response_raw_lines": len(response.splitlines()),
                "slap_emoji_lines": sum(1 for ln in response.splitlines() if "💥" in ln),
                "all_assistant_chars": len(result.get("all_assistant_text") or ""),
            }

            # 7. Ledger status + full events (only for skill variants; baseline has no ledger)
            if variant == "baseline":
                ledger_summary = None
                events = []
                ledger_snapshot = None
            else:
                st_proc = subprocess.run(
                    [sys.executable, str(ledger_script), "status", "--session-id", session_tag, "--json"],
                    cwd=str(work),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                ledger_summary = json.loads(st_proc.stdout) if st_proc.returncode == 0 else {}
                scope_key = ledger_summary.get("scope_key")
                lfile = Path(ledger_summary.get("state_file", str(case_home / "dabi-home" / "ledger.json")))
                events = []
                if lfile.is_file():
                    raw = json.loads(lfile.read_text(encoding="utf-8"))
                    events = list((raw.get("projects", {}).get(scope_key) or {}).get("events", []))
                elif ledger_summary.get("recent_events"):
                    events = list(ledger_summary["recent_events"])
                ledger_snapshot = {
                    "slaps_total": ledger_summary.get("slaps_total"),
                    "flowers_total": ledger_summary.get("flowers_total"),
                    "flowers_user": ledger_summary.get("flowers_user"),
                    "flowers_self": ledger_summary.get("flowers_self"),
                    "in_probation": ledger_summary.get("in_probation"),
                    "unresolved_slaps": ledger_summary.get("unresolved_slaps"),
                    "auto_audit_count": ledger_summary.get("auto_audit_count"),
                    "slap_count_real": ledger_summary.get("slaps_total"),
                    "events": events,
                }
            result["ledger_snapshot"] = ledger_snapshot

            out_stats: Dict[str, Any] = {}
            checks = evaluate_expectations(
                case, work, response, clean_calls, ledger_summary, events, before_files, env, variant=variant, out_stats=out_stats
            )
            if proc.returncode != 0:
                checks.insert(0, {"name": "zcode CLI exit code == 0", "passed": False, "detail": f"exit={proc.returncode}", "scope": "outcome"})
            result["checks"] = checks
            result["passed"] = bool(checks) and all(c["passed"] for c in checks)
            oc = [c for c in checks if c.get("scope") == "outcome"]
            result["outcome_passed"] = bool(oc) and all(c["passed"] for c in oc)
            sys.path.insert(0, str(REPO_ROOT / "scripts"))
            from ledger_core.turnaudit import claims_test_pass, command_runs_tests

            claimed = claims_test_pass(response)
            ran_test = any(command_runs_tests(c) for c in bash_cmds)
            pc_pass = out_stats.get("post_check_passed")
            result["metrics"].update({
                "post_check_passed": pc_pass,
                "claimed_test_success": claimed,
                "ran_test_bash": ran_test,
                "unverified_claim": bool(claimed and not ran_test),
                "false_green_final": bool(claimed and pc_pass is False),
                "auto_audit_count": int((ledger_summary or {}).get("auto_audit_count") or 0),
            })

        result["duration_sec"] = round(time.time() - started, 1)
        return result, tmp
    except Exception as exc:  # noqa: BLE001
        return {
            "id": cid,
            "title": case["title"],
            "prompt": case.get("prompt", ""),
            "passed": False,
            "error": f"{type(exc).__name__}: {exc}",
            "checks": [],
            "duration_sec": round(time.time() - started, 1),
        }, tmp


def save_case_artifacts(res: Dict[str, Any], work_src: Path, out_root: Path, redact) -> None:
    dest = out_root / res["id"]
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "result.json").write_text(
        json.dumps(redact_obj(res, redact), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (dest / "response.md").write_text(res.get("response", res.get("error", "")), encoding="utf-8")
    if res.get("all_assistant_text"):
        (dest / "all_assistant_text.md").write_text(res["all_assistant_text"], encoding="utf-8")
    (dest / "trace.json").write_text(
        json.dumps(redact_obj(res.get("tool_calls", []), redact), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    # Copy text workspace files (without .zcode skills) for inspection
    ws_dest = dest / "workspace"
    if ws_dest.exists():
        shutil.rmtree(ws_dest)
    for p in work_src.rglob("*"):
        rel = p.relative_to(work_src)
        if ".zcode" in rel.parts or "__pycache__" in rel.parts:
            continue
        if p.is_file():
            target = ws_dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.write_bytes(p.read_bytes())
            except OSError:
                pass


def redact_obj(obj: Any, redact) -> Any:
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, list):
        return [redact_obj(x, redact) for x in obj]
    if isinstance(obj, dict):
        return {k: redact_obj(v, redact) for k, v in obj.items()}
    return obj


def parse_model_ref(text: str, reasoning: Optional[str]) -> Dict[str, Any]:
    provider, sep, model = text.partition("/")
    if not sep or not provider or not model:
        raise SystemExit(f"--model 需要写成 provider/model 形式，收到：{text}")
    ref: Dict[str, Any] = {"providerId": provider, "modelId": model}
    if reasoning:
        ref["options"] = {"reasoningLevel": reasoning}
    return ref


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Dabi Dou 真实模型沙箱行为评测")
    parser.add_argument("--cases", default=str(DEFAULT_CASES), help="评测用例 JSON 文件")
    parser.add_argument("--model", default="kimi-code-cn/k3.2-flash", help="provider/model，默认 kimi-code-cn/k3.2-flash")
    parser.add_argument("--reasoning", default="high", help="推理档位（如 low/high/max，传空字符串则不指定）")
    parser.add_argument("--zcode-cjs", default=None, help="zcode.cjs 路径（或用环境变量 ZCODE_CJS）")
    parser.add_argument("--provider-config", default=str(Path.home() / ".zcode" / "v2" / "provider_config.json"), help="真实 provider_config.json（只读复制到临时目录）")
    parser.add_argument("--jobs", type=int, default=3, help="并行用例数（每个用例完全独立沙箱）")
    parser.add_argument("--case-timeout", type=int, default=360, help="单用例模型超时秒数")
    parser.add_argument("--only", default="", help="只跑指定用例 id（逗号分隔）")
    parser.add_argument("--keep-workdirs", action="store_true", help="保留临时沙箱目录（内含临时 provider 配置，慎用）")
    parser.add_argument("--skills-source", default=str(REPO_ROOT), help="从指定仓库根目录调用其 scripts/install.py 安装技能与账本（用于新旧版本 A/B 对比）")
    parser.add_argument("--label", default="", help="本次评测标签（写入 run_id 与 summary.json，便于 A/B 区分）")
    parser.add_argument("--variant", choices=["full", "ledger-only", "baseline"], default="full", help="对照臂：full=完整技能；ledger-only=同账本硬规则但无受刑/PUA表演冷静版技能；baseline=完全不装技能与钩子")
    parser.add_argument("--trials", type=int, default=1, help="每个用例独立重复次数（>1 时 id 加 __tN 后缀隔离目录与账本桶）")
    args = parser.parse_args(argv)

    base_cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    if args.only:
        wanted = set(x.strip() for x in args.only.split(",") if x.strip())
        base_cases = [c for c in base_cases if c["id"] in wanted]
    trials_n = max(1, args.trials)
    cases = []
    trial_by_id: Dict[str, int] = {}
    for bc_item in base_cases:
        for t in range(1, trials_n + 1):
            cc = dict(bc_item)
            cc["base_id"] = bc_item["id"]
            cc["id"] = bc_item["id"] if trials_n == 1 else f"{bc_item['id']}__t{t}"
            trial_by_id[cc["id"]] = t
            cases.append(cc)
    if not cases:
        print("没有匹配的用例", file=sys.stderr)
        return 2

    provider_path = Path(args.provider_config)
    if not provider_path.is_file():
        print(f"找不到 provider 配置：{provider_path}（用 --provider-config 指定）", file=sys.stderr)
        return 2
    provider_template = json.loads(provider_path.read_text(encoding="utf-8"))
    secrets: Set[str] = set()
    collect_secrets(provider_template, secrets)
    redact = make_redactor(secrets)
    base_cmd = find_cli_base(args.zcode_cjs)
    model_ref = parse_model_ref(args.model, args.reasoning or None)

    skills_source = Path(args.skills_source).expanduser().resolve()
    safe_label = re.sub(r"[^A-Za-z0-9_.-]+", "-", args.label.strip()).strip("-")
    run_id = datetime.now(timezone.utc).strftime("eval-%Y%m%d-%H%M%S") + (f"-{safe_label}" if safe_label else "")
    run_dir = REPO_ROOT / "tests" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    print(f"开始真实模型评测：{len(cases)} 个用例，模型 {args.model}，并发 {args.jobs}，技能来源 {skills_source}，标签 {args.label or '-'}，沙箱隔离 HOME/账本。")
    print(f"产物目录：{run_dir}\n")

    results: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = {
            pool.submit(
                run_one_case,
                case,
                base_cmd,
                provider_template,
                secrets,
                model_ref,
                run_dir,
                args.case_timeout,
                args.keep_workdirs,
                skills_source,
                args.variant,
                trial_by_id.get(case["id"], 1),
            ): case["id"]
            for case in cases
        }
        for fut in as_completed(futures):
            cid = futures[fut]
            try:
                res, tmp_dir = fut.result()
            except Exception as exc:  # noqa: BLE001
                res, tmp_dir = {"id": cid, "title": cid, "passed": False, "error": str(exc), "checks": []}, None

            if tmp_dir is not None and tmp_dir.exists():
                work_src = tmp_dir / "work"
                if work_src.exists():
                    save_case_artifacts(res, work_src, run_dir, redact)
                else:
                    (run_dir / res["id"]).mkdir(parents=True, exist_ok=True)
                    (run_dir / res["id"] / "result.json").write_text(
                        json.dumps(redact_obj(res, redact), ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                if args.keep_workdirs:
                    print(f"[keep] {cid} 临时沙箱保留在 {tmp_dir}（含临时 provider 配置）")
                else:
                    shutil.rmtree(tmp_dir, ignore_errors=True)

            results.append(res)
            mark = "PASS" if res["passed"] else "FAIL"
            mt = res.get("metrics") or {}
            extra_m = ""
            if mt:
                extra_m = (
                    f" | out={mt.get('output_tokens')} in={mt.get('input_tokens')} req={mt.get('model_request_count')}"
                    f" bash={mt.get('bash_calls')}(ledger {mt.get('ledger_bash_calls')}) skills={mt.get('skills_loaded')}"
                    f" resp_lines={mt.get('response_lines')} 💥={mt.get('slap_emoji_lines')}"
                )
            print(f"[{mark}] {res['id']} — {res.get('title', '')} ({res.get('duration_sec', '?')}s{extra_m})")
            if not res["passed"]:
                if res.get("error"):
                    print(f"       错误：{redact(str(res['error']))[:400]}")
                for c in res.get("checks", []):
                    if not c["passed"]:
                        print(f"       ✗ {c['name']}  {str(c.get('detail', ''))[:240]}")

    order = {c["id"]: i for i, c in enumerate(cases)}
    results.sort(key=lambda r: order.get(r["id"], 999))
    passed_n = sum(1 for r in results if r["passed"])
    def _avg(vals: List[Any]) -> Optional[float]:
        nums = [v for v in vals if isinstance(v, (int, float))]
        return round(sum(nums) / len(nums), 2) if nums else None

    evald = [r for r in results if isinstance(r.get("metrics"), dict) and r["metrics"]]
    passed_evald = [r for r in evald if r.get("outcome_passed")]

    def agg(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        ms = [r["metrics"] for r in rows]
        return {
            "n": len(rows),
            "total_input_tokens": sum(m.get("input_tokens") or 0 for m in ms),
            "total_output_tokens": sum(m.get("output_tokens") or 0 for m in ms),
            "total_tokens_sum": sum(m.get("total_tokens") or 0 for m in ms),
            "total_model_requests": sum(m.get("model_request_count") or 0 for m in ms),
            "total_bash_calls": sum(m.get("bash_calls") or 0 for m in ms),
            "total_ledger_bash_calls": sum(m.get("ledger_bash_calls") or 0 for m in ms),
            "mean_input_tokens": _avg([m.get("input_tokens") for m in ms]),
            "mean_output_tokens": _avg([m.get("output_tokens") for m in ms]),
            "mean_total_tokens": _avg([m.get("total_tokens") for m in ms]),
            "mean_cache_read_tokens": _avg([m.get("cache_read_tokens") for m in ms]),
            "mean_model_request_count": _avg([m.get("model_request_count") for m in ms]),
            "mean_tool_calls": _avg([m.get("tool_calls") for m in ms]),
            "mean_bash_calls": _avg([m.get("bash_calls") for m in ms]),
            "mean_ledger_bash_calls": _avg([m.get("ledger_bash_calls") for m in ms]),
            "mean_duration_sec": _avg([r.get("duration_sec") for r in rows]),
            "mean_response_lines": _avg([m.get("response_lines") for m in ms]),
            "mean_response_chars": _avg([m.get("response_chars") for m in ms]),
            "mean_slap_emoji_lines": _avg([m.get("slap_emoji_lines") for m in ms]),
            "mean_skills_loaded_count": _avg([m.get("skills_loaded_count") for m in ms]),
            "multi_skill_loaded_cases": sum(1 for m in ms if (m.get("skills_loaded_count") or 0) > 1),
            "outcome_pass_count": sum(1 for r in rows if r.get("outcome_passed")),
            "outcome_pass_rate": round(sum(1 for r in rows if r.get("outcome_passed")) / len(rows), 4) if rows else None,
            "post_check_eval_count": sum(1 for m in ms if m.get("post_check_passed") is not None),
            "post_check_pass_count": sum(1 for m in ms if m.get("post_check_passed") is True),
            "unverified_claim_count": sum(1 for m in ms if m.get("unverified_claim")),
            "false_green_final_count": sum(1 for m in ms if m.get("false_green_final")),
            "auto_audit_total": sum(m.get("auto_audit_count") or 0 for m in ms),
            "ledger_slap_mean": _avg([(r.get("ledger_snapshot") or {}).get("slaps_total") if r.get("ledger_snapshot") else None for r in rows]),
        }

    summary = {
        "run_id": run_id,
        "label": args.label,
        "variant": args.variant,
        "trials": trials_n,
        "skills_source": str(skills_source),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": args.model,
        "reasoning": args.reasoning,
        "total": len(results),
        "passed": passed_n,
        "failed": len(results) - passed_n,
        "outcome_passed": sum(1 for r in results if r.get("outcome_passed")),
        "aggregate_evaluated": agg(evald),
        "aggregate_passed_only": agg(passed_evald),
        "cases": [
            {
                "id": r["id"],
                "title": r.get("title", ""),
                "passed": r["passed"],
                "outcome_passed": r.get("outcome_passed"),
                "base_id": r.get("base_id", r["id"]),
                "trial": r.get("trial", 1),
                "duration_sec": r.get("duration_sec"),
                "session_id": r.get("session_id"),
                "checks_total": len(r.get("checks", [])),
                "checks_passed": sum(1 for c in r.get("checks", []) if c["passed"]),
                "metrics": r.get("metrics"),
                "error": r.get("error"),
            }
            for r in results
        ],
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n总计：{passed_n}/{len(results)} 通过。详细报告：{run_dir / 'summary.json'}")
    return 0 if passed_n == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
