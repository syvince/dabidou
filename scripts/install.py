#!/usr/bin/env python3
"""Cross-platform installer for the Dabi Dou skill family.

Repository layout: root SKILL.md plus subskill directories.
ZCode discovers skills directly under a skills root, so this installer lays out
three flat sibling skills, each self-contained with its ledger script and rules:
  <skills_root>/dabi-dou/
  <skills_root>/big-slap/
  <skills_root>/little-red-flower/
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
MARKER_NAME = ".dabi-dou-install.json"
SKILL_SOURCES = {
    "dabi-dou": REPO_ROOT / "SKILL.md",
    "big-slap": REPO_ROOT / "big-slap" / "SKILL.md",
    "little-red-flower": REPO_ROOT / "little-red-flower" / "SKILL.md",
}

PLATFORMS = {
    "zcode": (Path(".zcode/skills"), Path(".zcode/skills")),
    "claude": (Path(".claude/skills"), Path(".claude/skills")),
    "opencode": (Path(".config/opencode/skills"), Path(".opencode/skills")),
    "agents": (Path(".agents/skills"), Path(".agents/skills")),
}

EXIT_CONFLICT = 2


def resolve_skills_root(args: argparse.Namespace) -> Path:
    if args.root:
        return Path(args.root).expanduser().resolve()
    user_rel, proj_rel = PLATFORMS[args.platform]
    if args.scope == "user":
        return (Path.home() / user_rel).resolve()
    project_dir = Path(args.project_dir).expanduser().resolve() if args.project_dir else Path.cwd().resolve()
    return (project_dir / proj_rel).resolve()


def is_managed(target: Path) -> bool:
    marker = target / MARKER_NAME
    if not marker.is_file():
        return False
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        return data.get("tool") == "dabi-dou-installer"
    except (ValueError, OSError):
        return False


def backup_dir() -> Path:
    home = os.environ.get("DABI_DOU_HOME")
    base = Path(home).expanduser() if home else Path.home() / ".dabi-dou"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    return (base / "install-backups" / stamp).resolve()


def populate_skill(staging: Path, name: str, platform: str = "zcode") -> None:
    staging.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SKILL_SOURCES[name], staging / "SKILL.md")
    (staging / "scripts").mkdir(exist_ok=True)
    shutil.copy2(REPO_ROOT / "scripts" / "ledger.py", staging / "scripts" / "ledger.py")
    os.chmod(staging / "scripts" / "ledger.py", 0o755)
    shutil.copytree(
        REPO_ROOT / "scripts" / "ledger_core",
        staging / "scripts" / "ledger_core",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (staging / "references").mkdir(exist_ok=True)
    for ref_md in sorted((REPO_ROOT / "references").glob("*.md")):
        shutil.copy2(ref_md, staging / "references" / ref_md.name)
    marker = {
        "tool": "dabi-dou-installer",
        "version": 1,
        "skill": name,
        "platform": platform,
        "grant_mode": ("strict" if platform in ("zcode", "claude") else "prompt"),
        "source": str(REPO_ROOT),
        "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (staging / MARKER_NAME).write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


HOOK_EVENTS = ("SessionStart", "UserPromptSubmit", "PostToolUse", "Stop")
HOOK_MATCHERS = {"PostToolUse": "Bash|Edit|Write|MultiEdit"}


def resolve_hooks_config_path(args: argparse.Namespace) -> Optional[Path]:
    cfg_arg = getattr(args, "config_file", None)
    if cfg_arg:
        return Path(cfg_arg).expanduser().resolve()
    project_dir = (
        Path(args.project_dir).expanduser().resolve()
        if getattr(args, "project_dir", None)
        else Path.cwd().resolve()
    )
    if args.platform == "zcode":
        if args.scope == "user":
            return (Path.home() / ".zcode" / "cli" / "config.json").resolve()
        return (project_dir / ".zcode" / "config.json").resolve()
    if args.platform == "claude":
        if args.scope == "user":
            return (Path.home() / ".claude" / "settings.json").resolve()
        return (project_dir / ".claude" / "settings.json").resolve()
    return None


def hooks_sidecar_path() -> Path:
    home = os.environ.get("DABI_DOU_HOME")
    base = Path(home).expanduser() if home else Path.home() / ".dabi-dou"
    return (base / "hooks-install.json").resolve()


def _is_dabidou_hook_group(group: Any) -> bool:
    if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
        return False
    for h in group["hooks"]:
        if not isinstance(h, dict):
            continue
        if h.get("type") == "process" and isinstance(h.get("args"), list):
            args = [str(a) for a in h["args"]]
            if "context" in args and "--hook" in args and any(
                Path(a).name == "ledger.py"
                and Path(a).parent.name == "scripts"
                and Path(a).parent.parent.name in SKILL_SOURCES
                for a in args
            ):
                return True
        elif h.get("type") == "command" and isinstance(h.get("command"), str):
            c = h["command"]
            if "ledger.py" in c and "context" in c and "--hook" in c and "dabi-dou" in c:
                return True
    return False


def build_hook_group(platform: str, ledger_path: Path, event: str) -> Dict[str, Any]:
    if platform == "zcode":
        inner = {
            "type": "process",
            "command": sys.executable,
            "args": [str(ledger_path), "context", "--hook", event],
            "timeoutMs": 10000,
        }
    else:
        cmd = f"{shlex.quote(sys.executable)} {shlex.quote(str(ledger_path))} context --hook {event}"
        inner = {"type": "command", "command": cmd, "timeout": 10}
    group: Dict[str, Any] = {"hooks": [inner]}
    if event in HOOK_MATCHERS:
        group["matcher"] = HOOK_MATCHERS[event]
    return group


def _events_container(cfg: Dict[str, Any], platform: str, create: bool = True) -> Optional[Dict[str, Any]]:
    if platform == "zcode":
        hooks = cfg.get("hooks")
        if not isinstance(hooks, dict):
            if not create:
                return None
            hooks = {}
            cfg["hooks"] = hooks
        events = hooks.get("events")
        if not isinstance(events, dict):
            if not create:
                return None
            events = {}
            hooks["events"] = events
        return events
    hooks = cfg.get("hooks")
    if not isinstance(hooks, dict):
        if not create:
            return None
        hooks = {}
        cfg["hooks"] = hooks
    return hooks


def apply_hooks_config(
    args: argparse.Namespace, root: Path, installing: bool
) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
    """Add or remove only Dabi Dou hook groups; never touch other tools' hooks."""
    cfg_path = resolve_hooks_config_path(args)
    if cfg_path is None:
        return False, "--with-hooks 钩子自动配置仅支持 zcode 与 claude，其他平台请手动加 hook。", None
    platform = args.platform
    sidecar = hooks_sidecar_path()

    cfg: Dict[str, Any] = {}
    exists = cfg_path.exists()
    if not installing and not exists:
        # Uninstall on missing host config must be a pure no-op and never create an empty config file.
        return True, None, {"config_path": str(cfg_path), "removed_config": False, "skipped_missing": True}
    if exists:
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                return False, f"配置文件不是 JSON 对象，拒绝改动：{cfg_path}", None
            cfg = loaded
        except (OSError, ValueError) as exc:
            return False, f"读取配置文件失败，拒绝改动：{cfg_path}（{exc}）", None

    if args.dry_run:
        return True, None, {"config_path": str(cfg_path), "platform": platform}

    if installing:
        sidecar_info = {}
        if sidecar.is_file():
            try:
                saved = json.loads(sidecar.read_text(encoding="utf-8"))
                if (
                    isinstance(saved, dict)
                    and saved.get("config_path") == str(cfg_path)
                    and saved.get("platform") == platform
                ):
                    sidecar_info = saved
            except (OSError, ValueError):
                pass
        if not sidecar_info:
            prev_enabled = None
            h_existing = cfg.get("hooks")
            if isinstance(h_existing, dict) and "enabled" in h_existing:
                prev_enabled = h_existing["enabled"]
            sidecar_info = {
                "config_path": str(cfg_path),
                "platform": platform,
                "created_config": not exists,
                "prior_enabled": prev_enabled,
                "had_enabled_key": isinstance(h_existing, dict) and "enabled" in h_existing,
            }
    else:
        sidecar_info = {}
        if sidecar.is_file():
            try:
                saved = json.loads(sidecar.read_text(encoding="utf-8"))
                if isinstance(saved, dict) and saved.get("config_path") == str(cfg_path):
                    sidecar_info = saved
            except (OSError, ValueError):
                pass

    ledger_path = (root / "dabi-dou" / "scripts" / "ledger.py").resolve()
    events = _events_container(cfg, platform, create=installing)
    if events is not None:
        for ev in HOOK_EVENTS:
            lst = events.get(ev)
            lst = list(lst) if isinstance(lst, list) else []
            lst = [g for g in lst if not _is_dabidou_hook_group(g)]
            if installing:
                lst.append(build_hook_group(platform, ledger_path, ev))
            if lst:
                events[ev] = lst
            else:
                events.pop(ev, None)

    if platform == "zcode":
        hooks_obj = cfg.get("hooks")
        if isinstance(hooks_obj, dict):
            if installing:
                hooks_obj["enabled"] = True
            else:
                ev_obj = hooks_obj.get("events")
                no_other_events = not isinstance(ev_obj, dict) or not ev_obj
                if no_other_events and sidecar_info.get("created_config") and len(cfg) == 1:
                    cfg_path.unlink(missing_ok=True)
                    if sidecar.is_file():
                        sidecar.unlink(missing_ok=True)
                    return True, None, {"config_path": str(cfg_path), "removed_config": True}
                if no_other_events and not sidecar_info.get("had_enabled_key", True):
                    hooks_obj.pop("enabled", None)
                elif sidecar_info.get("had_enabled_key") and "prior_enabled" in sidecar_info:
                    hooks_obj["enabled"] = sidecar_info["prior_enabled"]
                if not hooks_obj:
                    cfg.pop("hooks", None)

    if not installing:
        ev_obj = _events_container(cfg, platform, create=False)
        if ev_obj is not None and not ev_obj:
            if platform == "zcode" and isinstance(cfg.get("hooks"), dict):
                cfg["hooks"].pop("events", None)
                if not cfg["hooks"] and not sidecar_info.get("had_enabled_key"):
                    cfg.pop("hooks", None)
            else:
                cfg.pop("hooks", None)

    if exists or installing:
        bdir = backup_dir()
        bdir.mkdir(parents=True, exist_ok=True)
        if exists:
            shutil.copy2(cfg_path, bdir / "config-backup.json")
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if installing:
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text(json.dumps(sidecar_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif sidecar.is_file():
        try:
            sidecar.unlink()
        except OSError:
            pass

    return True, None, {"config_path": str(cfg_path), "platform": platform}


def install(args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    explicit_with = bool(getattr(args, "with_hooks", False))
    no_hooks = bool(getattr(args, "no_hooks", False))
    # Hooks are on by default for zcode/claude because hook-issued user grants authorize pardon/user flowers.
    # Explicit --with-hooks on unsupported platforms still errors out for backward compatibility.
    args.with_hooks = bool(explicit_with or (not no_hooks and args.platform in ("zcode", "claude")))
    root = resolve_skills_root(args)
    targets = {name: root / name for name in SKILL_SOURCES}

    if getattr(args, "with_hooks", False) and resolve_hooks_config_path(args) is None:
        return EXIT_CONFLICT, {
            "ok": False,
            "error": "--with-hooks 钩子自动配置仅支持 --platform zcode 或 claude。",
            "skills_root": str(root),
        }

    conflicts: List[str] = []
    if not args.force:
        for name, target in targets.items():
            if target.exists() and not is_managed(target):
                conflicts.append(str(target))

    if conflicts:
        result = {
            "ok": False,
            "error": "目标目录已存在且不是本安装器管理的技能；未做任何改动。确认要覆盖请加 --force（会先备份）。",
            "conflicts": conflicts,
            "skills_root": str(root),
        }
        return EXIT_CONFLICT, result

    result: Dict[str, Any] = {
        "ok": True,
        "dry_run": bool(args.dry_run),
        "skills_root": str(root),
        "actions": [],
    }

    if args.dry_run:
        for name, target in targets.items():
            result["actions"].append({"action": "install", "skill": name, "path": str(target)})
        if getattr(args, "with_hooks", False):
            ok, err, info = apply_hooks_config(args, root, installing=True)
            if not ok:
                return EXIT_CONFLICT, {"ok": False, "error": err, "skills_root": str(root)}
            result["actions"].append({"action": "install-hooks", "path": info["config_path"]})
        return 0, result

    root.mkdir(parents=True, exist_ok=True)
    staging_root = root / f".dabi-dou-staging-{os.getpid()}"
    backups_root: Optional[Path] = None
    try:
        for name, target in targets.items():
            staging = staging_root / name
            populate_skill(staging, name, platform=args.platform)

            if target.exists() and not is_managed(target) and args.force:
                if backups_root is None:
                    backups_root = backup_dir()
                backups_root.mkdir(parents=True, exist_ok=True)
                shutil.move(str(target), str(backups_root / name))
                result["actions"].append({"action": "backup", "path": str(backups_root / name)})

            if target.exists():
                shutil.rmtree(target)
            os.replace(staging, target)
            result["actions"].append({"action": "install", "skill": name, "path": str(target)})
    finally:
        if staging_root.exists():
            shutil.rmtree(staging_root, ignore_errors=True)

    if getattr(args, "with_hooks", False):
        ok, err, info = apply_hooks_config(args, root, installing=True)
        if not ok:
            result["ok"] = False
            result["error"] = err
            return EXIT_CONFLICT, result
        result["actions"].append({"action": "install-hooks", "path": info["config_path"]})

    result["next_step"] = (
        "技能已安装并配置自动同步钩子；开启新会话后自动同步当前会话独立账本状态（支持显式共享组）。"
        if getattr(args, "with_hooks", False)
        else "重启客户端或开启新会话，让技能列表重新加载。"
    )
    return 0, result


def uninstall(args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    root = resolve_skills_root(args)
    result: Dict[str, Any] = {
        "ok": True,
        "dry_run": bool(args.dry_run),
        "skills_root": str(root),
        "actions": [],
    }
    # Always remove hooks pointing to this skills root so uninstall never leaves dangling hooks.
    ok, err, info = apply_hooks_config(args, root, installing=False)
    if info is not None:
        result["actions"].append({"action": "uninstall-hooks", "path": info["config_path"]})
    for name in SKILL_SOURCES:
        target = root / name
        if not target.exists():
            result["actions"].append({"action": "absent", "path": str(target)})
            continue
        if not is_managed(target) and not args.force:
            result["actions"].append({"action": "skip-unmanaged", "path": str(target)})
            continue
        if not args.dry_run:
            shutil.rmtree(target)
        result["actions"].append({"action": "uninstall", "path": str(target)})
    if not args.dry_run:
        result["next_step"] = "重启客户端或开启新会话，卸载才会从技能列表消失。"
    return 0, result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="安装/卸载大逼斗与小红花技能")
    parser.add_argument(
        "--platform",
        choices=sorted(PLATFORMS.keys()),
        default="zcode",
        help="目标平台（默认 zcode）。--root 指定后忽略此项。",
    )
    parser.add_argument("--scope", choices=["user", "project"], default="user", help="用户级还是项目级安装")
    parser.add_argument("--project-dir", default=None, help="项目根目录（scope=project 时有效，默认当前目录）")
    parser.add_argument("--root", default=None, help="直接指定 skills 根目录（优先级最高）")
    parser.add_argument("--force", action="store_true", help="覆盖未受本安装器管理的同名目录（先备份到技能根目录之外）")
    parser.add_argument("--uninstall", action="store_true", help="卸载本安装器管理的技能（未受管理的同名目录默认跳过）")
    parser.add_argument(
        "--with-hooks",
        action="store_true",
        help="显式开启自动配置钩子（zcode/claude 默认已开启；用于无默认平台如 opencode 时尝试或明确声明）",
    )
    parser.add_argument("--no-hooks", action="store_true", help="关闭默认自动钩子配置（注意：无钩子时模型执行 pardon/--source user 无令牌会被拒，人类终端可用 --allow-manual）")
    parser.add_argument("--config-file", default=None, help="自定义钩子配置文件路径（默认按平台/范围自动定位）")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不写任何文件")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    code, result = uninstall(args) if args.uninstall else install(args)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        verb = "卸载" if args.uninstall else "安装"
        prefix = "[dry-run] " if args.dry_run else ""
        print(f"{prefix}{verb}目标技能根目录：{result['skills_root']}")
        if not result["ok"]:
            print(result["error"], file=sys.stderr)
            for c in result.get("conflicts", []):
                print(f"  冲突：{c}", file=sys.stderr)
        else:
            for item in result["actions"]:
                print(f"  [{item['action']}] {item['path']}")
            if result.get("next_step"):
                print(result["next_step"])
    return code


if __name__ == "__main__":
    sys.exit(main())
