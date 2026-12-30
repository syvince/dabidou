#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLISH_PY = ROOT / "scripts" / "publish.py"


def load_publish_module():
    spec = importlib.util.spec_from_file_location("dabidou_publish", PUBLISH_PY)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class ReadmeRenderTest(unittest.TestCase):
    def test_github_render_has_zero_intranet_and_gitea_render_has_internal(self):
        mod = load_publish_module()
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        gh = mod.render_readme_for_target(text, "github")
        gt = mod.render_readme_for_target(text, "gitea")

        self.assertIn("https://github.com/syvince/dabidou.git", gh)
        self.assertNotIn("180.201.12.46", gh)
        self.assertNotIn(":6700", gh)

        self.assertIn("http://180.201.12.46:6700/vincegnu/dabidou.git", gt)
        self.assertNotIn("https://github.com/syvince/dabidou.git", gt)

        # Idempotency
        self.assertEqual(mod.render_readme_for_target(gh, "github"), gh)
        self.assertEqual(mod.render_readme_for_target(gh, "gitea"), gt)

    def test_canonical_main_readme_has_no_intranet_ip(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://github.com/syvince/dabidou.git", text)
        self.assertNotIn("180.201.12.46", text)


class DualRemotePublishIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(prefix="dabidou-publish-test-")
        self.base = Path(self.tmpdir.name).resolve()
        self.gh_bare = self.base / "gh.git"
        self.gt_bare = self.base / "gt.git"
        self.work = self.base / "work"

        subprocess.run(["git", "init", "--bare", str(self.gh_bare)], check=True, capture_output=True)
        subprocess.run(["git", "init", "--bare", str(self.gt_bare)], check=True, capture_output=True)
        self.work.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        (self.work / "README.md").write_text(readme, encoding="utf-8")
        (self.work / "feature.py").write_text("VALUE = 1\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-m", "init")
        self.git("remote", "add", "github", str(self.gh_bare))
        self.git("remote", "add", "origin", str(self.gt_bare))

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def git(self, *args: str, cwd: Path | None = None) -> str:
        p = subprocess.run(
            ["git", "-C", str(cwd or self.work)] + list(args),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        return p.stdout.strip()

    def bare_show(self, bare: Path, ref: str = "main:README.md") -> str:
        p = subprocess.run(["git", "--git-dir", str(bare), "show", ref], capture_output=True, text=True, check=True)
        return p.stdout

    def run_publish(self) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env.pop("GITHUB_TOKEN", None)
        env.pop("GITEA_PASSWORD", None)
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            [sys.executable, str(PUBLISH_PY), "--root", str(self.work), "--skip-tests"],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )

    def test_two_consecutive_publishes_keep_readmes_separated_and_linear(self):
        # First publish
        p1 = self.run_publish()
        self.assertEqual(p1.returncode, 0, p1.stderr)
        gh1 = self.bare_show(self.gh_bare)
        gt1 = self.bare_show(self.gt_bare)
        self.assertIn("https://github.com/syvince/dabidou.git", gh1)
        self.assertNotIn("180.201.12.46", gh1)
        self.assertIn("http://180.201.12.46:6700/vincegnu/dabidou.git", gt1)
        self.assertNotIn("https://github.com/syvince/dabidou.git", gt1)
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), "main")
        self.assertEqual(self.git("status", "--porcelain"), "")

        # Second publish after new code commit on main: Gitea must fast-forward without force push
        (self.work / "feature.py").write_text("VALUE = 2\n", encoding="utf-8")
        self.git("add", "feature.py")
        self.git("commit", "-m", "update feature")
        p2 = self.run_publish()
        self.assertEqual(p2.returncode, 0, p2.stderr)

        self.assertIn("VALUE = 2", self.bare_show(self.gh_bare, "main:feature.py"))
        self.assertIn("VALUE = 2", self.bare_show(self.gt_bare, "main:feature.py"))
        gh2 = self.bare_show(self.gh_bare)
        gt2 = self.bare_show(self.gt_bare)
        self.assertNotIn("180.201.12.46", gh2)
        self.assertIn("http://180.201.12.46:6700/vincegnu/dabidou.git", gt2)
        # Ensure no leftover temp branch
        self.assertNotIn("gitea-publish-tmp", self.git("branch"))


if __name__ == "__main__":
    unittest.main()
