#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "scripts" / "install.py"
SKILLS = ("dabi-dou", "big-slap", "little-red-flower")
ZCODE_CJS = Path(os.environ.get("ZCODE_CJS", "/Applications/ZCode.app/Contents/Resources/glm/zcode.cjs"))


class InstallTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(prefix="dabi-dou-install-test-")
        self.base = Path(self.tmpdir.name)
        self.fake_home = self.base / "home"
        self.fake_home.mkdir()
        self.skills_root = self.base / "skills"

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def run_install(self, args, expect=0):
        env = os.environ.copy()
        env["HOME"] = str(self.fake_home)
        env["DABI_DOU_HOME"] = str(self.base / "dabi-home")
        proc = subprocess.run(
            [sys.executable, str(INSTALLER)] + list(args) + ["--json"],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        self.assertEqual(proc.returncode, expect, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        return json.loads(proc.stdout)

    def test_dry_run_writes_nothing(self):
        out = self.run_install(["--root", str(self.skills_root), "--dry-run"])
        self.assertTrue(out["ok"])
        self.assertFalse(self.skills_root.exists())

    def test_install_layout_and_standalone_self_containment(self):
        out = self.run_install(["--root", str(self.skills_root)])
        self.assertTrue(out["ok"])
        for name in SKILLS:
            d = self.skills_root / name
            self.assertTrue((d / "SKILL.md").is_file())
            self.assertTrue((d / "scripts" / "ledger.py").is_file())
            self.assertTrue(os.access(d / "scripts" / "ledger.py", os.X_OK))
            self.assertTrue((d / "references" / "rubric.md").is_file())
            self.assertTrue((d / ".dabi-dou-install.json").is_file())

            # Each skill dir works standalone from a foreign cwd (no repo needed).
            foreign = self.base / "foreign" / name
            foreign.mkdir(parents=True)
            env = os.environ.copy()
            env["DABI_DOU_HOME"] = str(self.base / "install-test-dabi-home")
            proc = subprocess.run(
                [sys.executable, str(d / "scripts" / "ledger.py"), "status", "--json"],
                cwd=str(foreign),
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["slaps_total"], 0)

    def test_reinstall_managed_updates_cleanly(self):
        self.run_install(["--root", str(self.skills_root)])
        victim = self.skills_root / "big-slap" / "SKILL.md"
        victim.write_text("corrupted local edit", encoding="utf-8")
        self.run_install(["--root", str(self.skills_root)])
        self.assertIn("name: big-slap", victim.read_text(encoding="utf-8"))

    def test_unmanaged_conflict_blocks_all_three_atomically(self):
        (self.skills_root / "little-red-flower").mkdir(parents=True)
        sentinel = self.skills_root / "little-red-flower" / "SKILL.md"
        sentinel.write_text("someone else's skill", encoding="utf-8")

        out = self.run_install(["--root", str(self.skills_root)], expect=2)
        self.assertFalse(out["ok"])
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "someone else's skill")
        self.assertFalse((self.skills_root / "dabi-dou").exists())
        self.assertFalse((self.skills_root / "big-slap").exists())

    def test_force_backs_up_outside_skills_root(self):
        conflict_dir = self.skills_root / "big-slap"
        conflict_dir.mkdir(parents=True)
        (conflict_dir / "custom.txt").write_text("keep me", encoding="utf-8")

        self.run_install(["--root", str(self.skills_root), "--force"])
        self.assertTrue((self.skills_root / "big-slap" / "SKILL.md").is_file())
        # No SKILL.md leftovers directly inside skills root backups.
        for child in self.skills_root.iterdir():
            self.assertFalse(child.name.endswith(".bak") and child.is_dir())
        backups = list((self.base / "dabi-home" / "install-backups").rglob("custom.txt"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "keep me")

    def test_uninstall_skips_unmanaged_without_force_and_dry_run(self):
        self.run_install(["--root", str(self.skills_root)])
        # Replace big-slap with an unmanaged folder to ensure uninstall spares it.
        shutil.rmtree(self.skills_root / "big-slap")
        (self.skills_root / "big-slap").mkdir()
        (self.skills_root / "big-slap" / "user.txt").write_text("mine", encoding="utf-8")

        self.run_install(["--root", str(self.skills_root), "--uninstall", "--dry-run"])
        self.assertTrue((self.skills_root / "dabi-dou").exists())

        out = self.run_install(["--root", str(self.skills_root), "--uninstall"])
        self.assertTrue(out["ok"])
        self.assertFalse((self.skills_root / "dabi-dou").exists())
        self.assertFalse((self.skills_root / "little-red-flower").exists())
        self.assertTrue((self.skills_root / "big-slap" / "user.txt").exists())

    def test_platform_and_scope_paths(self):
        expectations = {
            "zcode": Path(".zcode/skills"),
            "claude": Path(".claude/skills"),
            "opencode": Path(".config/opencode/skills"),
            "agents": Path(".agents/skills"),
        }
        for plat, rel in expectations.items():
            out = self.run_install(["--platform", plat, "--scope", "user"])
            self.assertEqual(Path(out["skills_root"]), (self.fake_home / rel).resolve())

            proj = self.base / f"proj-{plat}"
            out2 = self.run_install(["--platform", plat, "--scope", "project", "--project-dir", str(proj)])
            expected_proj = proj.resolve() / rel if plat != "opencode" else proj.resolve() / ".opencode/skills"
            self.assertEqual(Path(out2["skills_root"]), expected_proj)

    @unittest.skipUnless(ZCODE_CJS.is_file() and shutil.which("node"), "bundled zcode CLI or node not available")
    def test_real_zcode_discovery_of_flat_installed_skills(self):
        proj = self.base / "zcode-proj"
        root = proj / ".zcode" / "skills"
        self.run_install(["--root", str(root)])
        proc = subprocess.run(
            ["node", str(ZCODE_CJS), "skills", "list", "--cwd", str(proj), "--json"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        found = {s["name"]: s for s in data["skills"] if s["name"] in SKILLS}
        self.assertEqual(set(found), set(SKILLS))
        for name in SKILLS:
            self.assertEqual(Path(found[name]["directory"]).resolve(), (root / name).resolve())


if __name__ == "__main__":
    unittest.main()
