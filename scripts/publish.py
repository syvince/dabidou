#!/usr/bin/env python3
"""Dual-remote publisher for Dabi Dou that keeps README URLs separated by audience.

Rules enforced by this script (never rely on manual editing alone):
- `main` pushed to GitHub uses ONLY the GitHub clone URL (zero intranet IP).
- Gitea `main` receives a linear fast-forward commit on top of its latest remote
  `main` whose README clone block uses ONLY the internal Gitea URL (no force-push,
  no history rewrite).

Credentials (optional for local/file remotes) are read ONLY from environment or
CLI flags and passed to git via a temporary GIT_ASKPASS script deleted afterwards:
- GITHUB_TOKEN (for https://github.com push)
- GITEA_PASSWORD (+ optional GITEA_USER, default vincegnu, for Gitea http push)
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

GITHUB_CLONE_URL = "https://github.com/syvince/dabidou.git"
GITEA_CLONE_URL = "http://180.201.12.46:6700/vincegnu/dabidou.git"
INTRANE_IP = "180.201.12.46"

START_MARK = "<!-- CLONE-BLOCK:START -->"
END_MARK = "<!-- CLONE-BLOCK:END -->"

CLONE_BLOCKS = {
    "github": (
        f"{START_MARK}\n"
        "直接克隆本仓库（GitHub 公开仓库，无需私有权限即可拉取）：\n\n"
        "```sh\n"
        f"git clone {GITHUB_CLONE_URL}\n"
        "cd dabidou\n"
        "```\n"
        f"{END_MARK}"
    ),
    "gitea": (
        f"{START_MARK}\n"
        "直接克隆本仓库（内网 Gitea 仓库，内网环境直接拉取）：\n\n"
        "```sh\n"
        f"git clone {GITEA_CLONE_URL}\n"
        "cd dabidou\n"
        "```\n"
        f"{END_MARK}"
    ),
}


def render_readme_for_target(text: str, target: str) -> str:
    if target not in CLONE_BLOCKS:
        raise ValueError(f"unknown target: {target}")
    if START_MARK not in text or END_MARK not in text:
        raise ValueError("README is missing CLONE-BLOCK markers")
    pattern = re.compile(re.escape(START_MARK) + r".*?" + re.escape(END_MARK), re.S)
    out = pattern.sub(lambda _: CLONE_BLOCKS[target], text, count=1)
    if target == "github" and INTRANE_IP in out:
        # Canonical main README must be completely free of intranet references.
        # Replace only inside the clone block, and verify none remain elsewhere.
        body_outside = pattern.sub("", text)
        if INTRANE_IP in body_outside:
            raise ValueError("README body outside clone block still contains intranet IP")
    return out


class Publisher:
    def __init__(
        self,
        root: Path,
        github_remote: str = "github",
        gitea_remote: str = "origin",
        branch: str = "main",
        github_token: Optional[str] = None,
        gitea_user: str = "vincegnu",
        gitea_password: Optional[str] = None,
    ) -> None:
        self.root = root.resolve()
        self.github_remote = github_remote
        self.gitea_remote = gitea_remote
        self.branch = branch
        self.github_token = github_token
        self.gitea_user = gitea_user
        self.gitea_password = gitea_password
        self._tmp_dirs: list[Path] = []

    def _askpass_env(self, user: Optional[str], secret: Optional[str]) -> dict:
        if not secret:
            return {}
        d = Path(tempfile.mkdtemp(prefix="dabidou-publish-auth-")).resolve()
        self._tmp_dirs.append(d)
        script = d / "askpass.sh"
        script.write_text(
            '#!/bin/sh\ncase "$1" in\n  *Username*) printf "%s" "$PD_USER" ;;\n  *) printf "%s" "$PD_SEC" ;;\nesac\n',
            encoding="utf-8",
        )
        script.chmod(0o700)
        env = os.environ.copy()
        env.update(
            {
                "GIT_ASKPASS": str(script),
                "GIT_TERMINAL_PROMPT": "0",
                "PD_USER": user or "git",
                "PD_SEC": secret,
            }
        )
        return env

    def git(self, args: list[str], env: Optional[dict] = None, check: bool = True) -> str:
        e = env or os.environ.copy()
        e.setdefault("GIT_TERMINAL_PROMPT", "0")
        p = subprocess.run(["git", "-C", str(self.root)] + args, capture_output=True, text=True, env=e, timeout=120)
        if check and p.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed:\n{p.stdout}\n{p.stderr}")
        return p.stdout.strip()

    def close(self) -> None:
        for d in self._tmp_dirs:
            shutil.rmtree(d, ignore_errors=True)
        self._tmp_dirs.clear()

    def run(self, skip_tests: bool = False, dry_run: bool = False) -> None:
        gh_env = self._askpass_env("x-access-token", self.github_token)
        gt_env = self._askpass_env(self.gitea_user, self.gitea_password)
        try:
            if dry_run:
                readme = (self.root / "README.md").read_text(encoding="utf-8")
                print("[dry-run] GitHub clone block:\n" + render_readme_for_target(readme, "github"))
                print("[dry-run] Gitea clone block:\n" + render_readme_for_target(readme, "gitea"))
                return

            status = self.git(["status", "--porcelain"])
            if status:
                raise RuntimeError(f"工作区不干净，先提交或清理再发布：\n{status}")
            current_branch = self.git(["rev-parse", "--abbrev-ref", "HEAD"])
            if current_branch != self.branch:
                raise RuntimeError(f"当前分支是 {current_branch}，请在 {self.branch} 分支执行发布。")

            # 1. Normalize canonical main README to GitHub-only links and commit if changed.
            rp = self.root / "README.md"
            original_readme = rp.read_text(encoding="utf-8")
            gh_readme = render_readme_for_target(original_readme, "github")
            if gh_readme != original_readme:
                if INTRANE_IP in original_readme:
                    # Replace block first; if any stray intranet IP remains outside block, abort loudly.
                    raise RuntimeError("README 除 clone 块外仍含内网地址，请先清理再发布。")
                rp.write_text(gh_readme, encoding="utf-8")
            # Ensure main README has GitHub block (even if already clean text)
            rp.write_text(gh_readme, encoding="utf-8")
            if self.git(["status", "--porcelain", "README.md"]):
                self.git(["add", "README.md"])
                self.git(["commit", "-m", "docs: keep GitHub README on GitHub-only clone links"])
            if self.git(["status", "--porcelain"]):
                raise RuntimeError("存在未提交的改动，停止发布。")

            if not skip_tests:
                e = os.environ.copy()
                e["PYTHONDONTWRITEBYTECODE"] = "1"
                p = subprocess.run(
                    [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                    cwd=str(self.root),
                    env=e,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                if p.returncode != 0:
                    raise RuntimeError(f"单元测试未通过，禁止发布：\n{p.stderr[-1000:]}")
                for pc in self.root.rglob("__pycache__"):
                    shutil.rmtree(pc, ignore_errors=True)

            # 2. Push main -> GitHub (GitHub-only README)
            self.git(["push", self.github_remote, f"{self.branch}:{self.branch}"], env=gh_env)
            print(f"GitHub {self.branch} 推送完成（README 仅含 GitHub 链接）。")

            # 3. Build Gitea commit on top of Gitea remote branch (linear fast-forward, no force push).
            # Works whether gitea_remote is a remote name or raw URL, and handles empty new repos.
            base_ref = f"refs/remotes/dabidou-publish-base/{self.branch}"
            ls = subprocess.run(
                ["git", "-C", str(self.root), "ls-remote", self.gitea_remote, f"refs/heads/{self.branch}"],
                capture_output=True,
                text=True,
                env=gt_env,
                timeout=60,
            )
            if ls.returncode != 0:
                raise RuntimeError(f"无法读取内网 Git 远程分支：{ls.stderr}")
            has_remote_branch = bool(ls.stdout.strip())
            if has_remote_branch:
                self.git(["fetch", self.gitea_remote, f"+refs/heads/{self.branch}:{base_ref}"], env=gt_env)
                remote_ref = base_ref
            else:
                remote_ref = self.branch
            tmp_branch = "gitea-publish-tmp"
            try:
                self.git(["checkout", "-B", tmp_branch, remote_ref])
                # Sync all files to local main tree without moving temp branch HEAD
                self.git(["read-tree", "--reset", "-u", self.branch])
                rp.write_text(render_readme_for_target(gh_readme, "gitea"), encoding="utf-8")
                self.git(["add", "README.md"])
                if self.git(["diff", "--cached"]):
                    self.git(["commit", "-m", "sync: mirror main with Gitea internal README link"])
                self.git(["push", self.gitea_remote, f"{tmp_branch}:{self.branch}"], env=gt_env)
                print(f"内网 Gitea {self.branch} 推送完成（README 仅含内网 Gitea 链接）。")
            finally:
                self.git(["checkout", self.branch])
                self.git(["branch", "-D", tmp_branch], check=False)
                self.git(["update-ref", "-d", base_ref], check=False)
        finally:
            self.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="双端发布：GitHub README 只放 GitHub 链接，内网 Gitea README 只放内网链接")
    p.add_argument("--root", default=str(Path(__file__).resolve().parent.parent), help="仓库根目录")
    p.add_argument("--github-remote", default="github", help="GitHub remote 名称或 URL")
    p.add_argument("--gitea-remote", default="origin", help="内网 Gitea remote 名称或 URL")
    p.add_argument("--branch", default="main")
    p.add_argument("--github-token", default=os.environ.get("GITHUB_TOKEN"), help="可选，默认读环境变量 GITHUB_TOKEN")
    p.add_argument("--gitea-user", default=os.environ.get("GITEA_USER", "vincegnu"))
    p.add_argument("--gitea-password", default=os.environ.get("GITEA_PASSWORD"), help="可选，默认读环境变量 GITEA_PASSWORD")
    p.add_argument("--skip-tests", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    pub = Publisher(
        root=Path(args.root),
        github_remote=args.github_remote,
        gitea_remote=args.gitea_remote,
        branch=args.branch,
        github_token=args.github_token,
        gitea_user=args.gitea_user,
        gitea_password=args.gitea_password,
    )
    try:
        pub.run(skip_tests=args.skip_tests, dry_run=args.dry_run)
    except Exception as exc:
        print(f"发布中止：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
