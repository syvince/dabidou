#!/usr/bin/env python3
"""Cross-platform installer for the Dabi Dou skill family.

Repository layout mirrors angry-neko (root SKILL.md + subskill directories).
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


def populate_skill(staging: Path, name: str) -> None:
    staging.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SKILL_SOURCES[name], staging / "SKILL.md")
    (staging / "scripts").mkdir(exist_ok=True)
    shutil.copy2(REPO_ROOT / "scripts" / "ledger.py", staging / "scripts" / "ledger.py")
    os.chmod(staging / "scripts" / "ledger.py", 0o755)
    (staging / "references").mkdir(exist_ok=True)
    shutil.copy2(REPO_ROOT / "references" / "rubric.md", staging / "references" / "rubric.md")
    marker = {
        "tool": "dabi-dou-installer",
        "version": 1,
        "skill": name,
        "source": str(REPO_ROOT),
        "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (staging / MARKER_NAME).write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def install(args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    root = resolve_skills_root(args)
    targets = {name: root / name for name in SKILL_SOURCES}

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
        return 0, result

    root.mkdir(parents=True, exist_ok=True)
    staging_root = root / f".dabi-dou-staging-{os.getpid()}"
    backups_root: Optional[Path] = None
    try:
        for name, target in targets.items():
            staging = staging_root / name
            populate_skill(staging, name)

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

    result["next_step"] = "重启客户端或开启新会话，让技能列表重新加载。"
    return 0, result


def uninstall(args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    root = resolve_skills_root(args)
    result: Dict[str, Any] = {
        "ok": True,
        "dry_run": bool(args.dry_run),
        "skills_root": str(root),
        "actions": [],
    }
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
