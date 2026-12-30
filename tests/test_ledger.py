#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "scripts" / "ledger.py"


class LedgerTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(prefix="dabi-dou-ledger-test-")
        self.base = Path(self.tmpdir.name)
        self.state_file = self.base / "state" / "ledger.json"
        self.home = self.base / "fake-home"
        self.work = self.base / "work"
        self.work.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def env(self, extra=None):
        e = os.environ.copy()
        e.pop("DABI_DOU_STATE", None)
        e["DABI_DOU_HOME"] = str(self.home)
        if extra:
            e.update(extra)
        return e

    def run_cli(self, args, expect=0, use_default_file=True, extra_env=None):
        cmd = [sys.executable, str(LEDGER)]
        full = [str(a) for a in args]
        if use_default_file and "--file" not in full:
            full = ["--file", str(self.state_file)] + full
        if "--json" not in full:
            full = full + ["--json"]
        proc = subprocess.run(
            cmd + full,
            capture_output=True,
            text=True,
            env=self.env(extra_env),
            timeout=30,
        )
        self.assertEqual(
            proc.returncode,
            expect,
            msg=f"cmd={cmd + full}\nstdout={proc.stdout}\nstderr={proc.stderr}",
        )
        out = proc.stdout.strip()
        if out:
            return json.loads(out)
        return {}

    def status(self, **kwargs):
        extra = []
        for k, v in kwargs.items():
            extra.extend([f"--{k.replace('_', '-')}", str(v)])
        return self.run_cli(["status"] + extra)

    def test_initial_status_defaults(self):
        s = self.status()
        self.assertTrue(s["ok"])
        self.assertEqual(s["slaps_total"], 0)
        self.assertEqual(s["flowers_total"], 0)
        self.assertFalse(s["in_probation"])
        self.assertTrue(s["auto_slap"])
        self.assertTrue(s["self_reward"])

    def test_readonly_status_on_missing_file_leaves_no_disk_side_effects(self):
        missing_dir = self.base / "never-created"
        self.assertFalse(missing_dir.exists())
        env = self.env({"DABI_DOU_HOME": str(missing_dir), "DABI_DOU_STATE": ""})
        # Remove DABI_DOU_STATE completely so only DABI_DOU_HOME applies
        env.pop("DABI_DOU_STATE", None)
        proc = subprocess.run(
            [sys.executable, str(LEDGER), "status", "--json"],
            capture_output=True,
            text=True,
            env=env,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["slaps_total"], 0)
        self.assertFalse(missing_dir.exists(), "read-only status must not create state dir or lockfile")

    def test_slap_enters_probation_and_reward_redeems(self):
        s = self.run_cli(["slap", "--reason", "留 pass 偷懒"])
        self.assertEqual(s["slaps_total"], 1)
        self.assertEqual(s["unresolved_slaps"], 1)
        self.assertTrue(s["in_probation"])

        s2 = self.run_cli(["reward", "--source", "user", "--reason", "补全并 pytest 全绿"])
        self.assertEqual(s2["flowers_total"], 1)
        self.assertEqual(s2["flowers_user"], 1)
        self.assertEqual(s2["flowers_self"], 0)
        self.assertFalse(s2["in_probation"])
        self.assertEqual(s2["unresolved_slaps"], 0)

    def test_pardon_clears_probation_without_adding_flowers(self):
        self.run_cli(["slap", "--count", 2, "--severity", 2, "--reason", "屡教不改"])
        p = self.run_cli(["pardon", "--reason", "用户饶恕"])
        self.assertFalse(p["in_probation"])
        self.assertEqual(p["unresolved_slaps"], 0)
        self.assertEqual(p["slaps_total"], 2)
        self.assertEqual(p["flowers_total"], 0)

    def test_manual_probation(self):
        p = self.run_cli(["probation", "--reason", "用户要求观察"])
        self.assertTrue(p["in_probation"])

    def test_ceremonial_slap_never_triggers_or_extends_probation(self):
        c = self.run_cli(["slap", "--ceremonial", "--reason", "形式掌：用户纯整活，无已查证过错"])
        self.assertEqual(c["slaps_total"], 1)
        self.assertFalse(c["in_probation"])
        self.assertEqual(c["unresolved_slaps"], 0)
        self.assertTrue(c["recent_events"][-1]["ceremonial"])

        # Real slap enters probation; subsequent ceremonial slap must not increase unresolved_slaps.
        self.run_cli(["slap", "--reason", "真实偷懒"])
        c2 = self.run_cli(["slap", "--ceremonial", "--reason", "再敲一下响的"])
        self.assertEqual(c2["slaps_total"], 3)
        self.assertTrue(c2["in_probation"])
        self.assertEqual(c2["unresolved_slaps"], 1)

    def test_combo_auto_escalates_3_5_7_and_resets_on_reward(self):
        # First lazy combo: 3 hits, streak 1
        c1 = self.run_cli(["combo", "--reason", "第一次偷懒留 TODO"])
        self.assertEqual(c1["combo_count"], 3)
        self.assertEqual(c1["combo_lines"], 3)
        self.assertEqual(c1["slaps_total"], 3)
        self.assertEqual(c1["laziness_streak"], 1)
        self.assertTrue(c1["in_probation"])
        self.assertTrue(c1["recent_events"][-1]["combo"] == 3)

        # Second consecutive lazy combo without redemption: escalates to 5
        c2 = self.run_cli(["combo", "--reason", "还没改干净又糊弄"])
        self.assertEqual(c2["combo_count"], 5)
        self.assertEqual(c2["slaps_total"], 8)
        self.assertEqual(c2["laziness_streak"], 2)

        # Third: 7; fourth: still capped at 7 auto
        c3 = self.run_cli(["combo", "--reason", "惯犯第三次"])
        self.assertEqual(c3["combo_count"], 7)
        c4 = self.run_cli(["combo", "--reason", "惯犯第四次"])
        self.assertEqual(c4["combo_count"], 7)
        self.assertEqual(c4["slaps_total"], 3 + 5 + 7 + 7)
        self.assertEqual(c4["next_auto_combo"], 7)

        # Reward redeems probation and resets lazy streak -> next auto combo back to 3
        self.run_cli(["reward", "--source", "user", "--reason", "狠干到位，测试全绿"])
        s = self.status()
        self.assertEqual(s["laziness_streak"], 0)
        self.assertEqual(s["next_auto_combo"], 3)
        self.assertFalse(s["in_probation"])

    def test_combo_explicit_count_caps_output_lines_and_pardon_resets_streak(self):
        c = self.run_cli(["combo", "--combo", 20, "--reason", "铁子下令抽 20 连"])
        self.assertEqual(c["combo_count"], 20)
        self.assertEqual(c["combo_lines"], 10)
        self.assertEqual(c["slaps_total"], 20)
        self.assertTrue(c["in_probation"])

        p = self.run_cli(["pardon"])
        self.assertFalse(p["in_probation"])
        self.assertEqual(p["laziness_streak"], 0)
        self.assertEqual(p["next_auto_combo"], 3)

    def test_combo_ceremonial_no_probation_no_streak(self):
        c = self.run_cli(["combo", "--ceremonial", "--reason", "纯玩梗十连形式掌", "--count", 6])
        self.assertEqual(c["slaps_total"], 6)
        self.assertFalse(c["in_probation"])
        self.assertEqual(c["laziness_streak"], 0)
        self.assertEqual(c["unresolved_slaps"], 0)
        self.assertTrue(c["recent_events"][-1]["ceremonial"])

    def test_combo_self_requires_reason_and_respects_auto_slap(self):
        self.run_cli(["combo", "--source", "self"], expect=2)
        self.run_cli(["config", "--auto-slap", "off"])
        self.run_cli(["combo", "--source", "self", "--reason", "偷懒被抓"], expect=3)
        self.assertEqual(self.status()["slaps_total"], 0)
        # User-forced combo still works when auto_slap off
        u = self.run_cli(["combo", "--source", "user", "--reason", "用户手动下令连抽"])
        self.assertEqual(u["slaps_total"], 3)

    def test_slap_also_counts_toward_lazy_streak(self):
        self.run_cli(["slap", "--reason", "先挨一记单掌"])
        c = self.run_cli(["combo", "--reason", "紧接着又偷懒，上连击"])
        # streak_before was 1 from prior slap, so auto combo is 5
        self.assertEqual(c["combo_count"], 5)
        self.assertEqual(c["laziness_streak"], 2)

    def test_enlightenment_requires_nine_real_slaps_and_evidence(self):
        # Early enlighten attempt must fail without touching state
        early = self.run_cli(["enlighten", "--insight", "圣人之道吾性自足", "--evidence", "pytest 10 passed"], expect=3)
        self.assertFalse(early["ok"])

        # Ceremonial slaps do NOT count toward 9 real slaps (anti-farming)
        self.run_cli(["combo", "--ceremonial", "--count", 20, "--reason", "形式掌刷坐化"])
        s = self.status()
        self.assertEqual(s["real_slaps_total"], 0)
        self.assertFalse(s["pending_enlightenment"])

        # 8 real slaps -> not yet, still needs 1
        self.run_cli(["slap", "--count", 8, "--reason", "前八掌累积"])
        s8 = self.status()
        self.assertEqual(s8["real_slaps_total"], 8)
        self.assertFalse(s8["pending_enlightenment"])
        self.assertEqual(s8["slaps_until_next_enlightenment"], 1)
        self.run_cli(["enlighten", "--insight", "假悟道", "--evidence", "fake evidence"], expect=3)

        # 9th real slap triggers pending enlightenment
        ninth = self.run_cli(["slap", "--reason", "第九掌偷懒留 pass"])
        self.assertTrue(ninth.get("longchang_triggered"))
        self.assertTrue(ninth["pending_enlightenment"])
        self.assertEqual(ninth["real_slaps_total"], 9)

        # Missing evidence or insight is refused (知行合一)
        self.run_cli(["enlighten", "--insight", "知行合一"], expect=2)
        self.run_cli(["enlighten", "--evidence", "pytest 10 passed"], expect=2)
        self.assertTrue(self.status()["pending_enlightenment"])

        # Valid enlightenment with evidence succeeds
        flowers_before = self.status()["flowers_total"]
        done = self.run_cli(
            ["enlighten", "--insight", "代码之道，交付为本，知行合一", "--evidence", "补齐实现并跑 pytest: 12 passed"]
        )
        self.assertTrue(done["enlightened"])
        self.assertFalse(done["pending_enlightenment"])
        self.assertEqual(done["enlightenments_total"], 1)
        self.assertFalse(done["in_probation"])
        self.assertEqual(done["unresolved_slaps"], 0)
        self.assertEqual(done["laziness_streak"], 0)
        self.assertEqual(done["flowers_total"], flowers_before, "悟道不应赠送小红花")
        # History of real slaps is preserved
        self.assertEqual(done["real_slaps_total"], 9)

    def test_enlightenment_dao_breaks_on_next_real_slap_and_repeats_at_18(self):
        self.run_cli(["slap", "--count", 9, "--reason", "吃满九掌"])
        self.run_cli(["enlighten", "--insight", "知行合一，交付为本", "--evidence", "unittest OK"])
        self.assertTrue(self.status()["enlightened"])

        # Even reward/pardon does not clear a NEW pending enlightenment after 18 real slaps
        broken = self.run_cli(["slap", "--count", 9, "--reason", "悟道后又连续犯懒 9 掌"])
        self.assertEqual(broken["real_slaps_total"], 18)
        self.assertFalse(broken["enlightened"])
        self.assertTrue(broken["pending_enlightenment"])
        self.assertIn("道心破碎", broken["message"])

        # Reward while pending does not cancel pending enlightenment (only enlighten or reset clears it)
        self.run_cli(["reward", "--source", "user", "--reason", "用户安慰一朵"])
        self.assertTrue(self.status()["pending_enlightenment"])

        second = self.run_cli(["enlighten", "--insight", "二度悟道，收敛交付", "--evidence", "tests green 20 passed"])
        self.assertTrue(second["enlightened"])
        self.assertEqual(second["enlightenments_total"], 2)
        self.assertFalse(second["pending_enlightenment"])
        self.assertEqual(self.status()["slaps_until_next_enlightenment"], 9)  # next at 27

    def test_reset_all_resets_enlightenment_stats(self):
        self.run_cli(["slap", "--count", 10, "--reason", "十掌"])
        self.run_cli(["reset"])
        s = self.status()
        self.assertEqual(s["real_slaps_total"], 0)
        self.assertEqual(s["enlightenments_total"], 0)
        self.assertFalse(s["enlightened"])
        self.assertFalse(s["pending_enlightenment"])

    def test_self_slap_requires_reason_and_respects_auto_slap_switch(self):
        self.run_cli(["slap", "--source", "self"], expect=2)
        self.assertEqual(self.status()["slaps_total"], 0)

        self.run_cli(["config", "--auto-slap", "off"])
        self.run_cli(["slap", "--source", "self", "--reason", "偷懒"], expect=3)
        self.assertEqual(self.status()["slaps_total"], 0)

        # User-invoked slap still allowed when auto_slap is off.
        u = self.run_cli(["slap", "--source", "user", "--reason", "用户手动下令"])
        self.assertEqual(u["slaps_total"], 1)

    def test_self_reward_strict_requirements_and_anti_farming(self):
        # Missing task / evidence
        self.run_cli(["reward", "--source", "self", "--evidence", "pytest: 10 passed"], expect=2)
        self.run_cli(["reward", "--source", "self", "--task", "t1"], expect=2)
        # Batch self-reward forbidden
        self.run_cli(
            ["reward", "--source", "self", "--count", 2, "--task", "t1", "--evidence", "pytest 10 passed"],
            expect=3,
        )
        # Short evidence rejected
        self.run_cli(["reward", "--source", "self", "--task", "t1", "--evidence", "ok"], expect=2)
        self.assertEqual(self.status()["flowers_total"], 0)

        # Valid self reward
        ok = self.run_cli(
            ["reward", "--source", "self", "--task", "t1", "--evidence", "pytest tests/: 12 passed", "--reason", "补了边界测试"]
        )
        self.assertEqual(ok["flowers_total"], 1)
        self.assertEqual(ok["flowers_self"], 1)
        self.assertEqual(ok["flowers_user"], 0)

        # Duplicate task self reward blocked; state unchanged
        dup = self.run_cli(
            ["reward", "--source", "self", "--task", "t1", "--evidence", "pytest 12 passed again"],
            expect=3,
        )
        self.assertFalse(dup["ok"])
        self.assertEqual(self.status()["flowers_total"], 1)

        # self_reward switch off blocks self rewards
        self.run_cli(["config", "--self-reward", "off"])
        self.run_cli(
            ["reward", "--source", "self", "--task", "t2", "--evidence", "pytest 20 passed"],
            expect=3,
        )
        self.assertEqual(self.status()["flowers_total"], 1)

        # User praise still works even when self_reward off
        u = self.run_cli(["reward", "--source", "user", "--count", 5, "--reason", "用户一口气赏五朵"])
        self.assertEqual(u["flowers_total"], 6)
        self.assertEqual(u["flowers_user"], 5)

    def test_no_self_reward_during_probation_but_user_reward_or_pardon_works(self):
        # Enter probation via real slap
        self.run_cli(["slap", "--reason", "偷懒挨巴掌进观察期"])
        blocked = self.run_cli(
            ["reward", "--source", "self", "--task", "fix-after-slap", "--evidence", "pytest 5 passed"],
            expect=3,
        )
        self.assertFalse(blocked["ok"])
        s = self.status()
        self.assertEqual(s["flowers_total"], 0)
        self.assertTrue(s["in_probation"])

        # User-given flower DOES lift probation
        u = self.run_cli(["reward", "--source", "user", "--reason", "用户亲眼看到改好赏一朵"])
        self.assertEqual(u["flowers_user"], 1)
        self.assertFalse(u["in_probation"])

        # Pardon lifts probation too; after that self-reward is allowed for non-probation merit
        self.run_cli(["slap", "--reason", "再犯进观察期"])
        self.run_cli(["pardon"])
        ok = self.run_cli(
            ["reward", "--source", "self", "--task", "clean-task", "--evidence", "pytest 20 passed + regression added"],
            expect=0,
        )
        self.assertEqual(ok["flowers_self"], 1)
        self.assertFalse(ok["in_probation"])

    def test_confiscate_prefers_self_and_never_below_zero(self):
        self.run_cli(["reward", "--source", "user", "--count", 2])
        self.run_cli(["reward", "--source", "self", "--task", "t", "--evidence", "pytest 9 passed"])
        c = self.run_cli(["confiscate", "--count", 2])
        self.assertEqual(c["flowers_self"], 0)
        self.assertEqual(c["flowers_user"], 1)
        self.assertEqual(c["flowers_total"], 1)

        c2 = self.run_cli(["confiscate", "--count", 50])
        self.assertEqual(c2["flowers_total"], 0)
        self.assertEqual(c2["flowers_user"], 0)
        self.assertEqual(c2["flowers_self"], 0)

    def test_global_flags_before_and_after_subcommand(self):
        f1 = self.base / "before.json"
        f2 = self.base / "after.json"
        w1 = self.base / "proj-one"
        w2 = self.base / "proj-two"
        w1.mkdir()
        w2.mkdir()

        a = self.run_cli(
            ["--file", str(f1), "--cwd", str(w1), "slap", "--reason", "before"], use_default_file=False
        )
        self.assertEqual(Path(a["state_file"]), f1.resolve())
        self.assertEqual(Path(a["scope_key"]), w1.resolve())

        b = self.run_cli(
            ["slap", "--file", str(f2), "--cwd", str(w2), "--reason", "after"], use_default_file=False
        )
        self.assertEqual(Path(b["state_file"]), f2.resolve())
        self.assertEqual(Path(b["scope_key"]), w2.resolve())

        self.assertTrue(f1.exists() and f2.exists())
        # Neither leaked into DABI_DOU_HOME default ledger.
        self.assertFalse((self.home / "ledger.json").exists())

    def test_scope_isolation_and_git_root_resolution(self):
        repo_a = self.base / "repo-a"
        sub = repo_a / "src" / "deep"
        sub.mkdir(parents=True)
        (repo_a / ".git").mkdir()
        repo_b = self.base / "repo-b"
        repo_b.mkdir()

        self.run_cli(["slap", "--cwd", str(sub), "--reason", "in repo A"])
        s_root = self.status(cwd=str(repo_a))
        s_sub = self.status(cwd=str(sub))
        s_b = self.status(cwd=str(repo_b))
        self.assertEqual(s_root["slaps_total"], 1)
        self.assertEqual(s_sub["slaps_total"], 1)
        self.assertEqual(s_b["slaps_total"], 0)

    def test_env_home_and_env_state_file(self):
        custom = self.base / "env-ledger.json"
        out = subprocess.run(
            [sys.executable, str(LEDGER), "reward", "--json"],
            capture_output=True,
            text=True,
            env=self.env({"DABI_DOU_STATE": str(custom)}),
            cwd=str(self.work),
            timeout=30,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(custom.exists())
        self.assertFalse((self.home / "ledger.json").exists())

    def test_invalid_count_rejected_without_state_change(self):
        for bad in ("0", "-3", "abc", "101"):
            self.run_cli(["slap", "--count", bad], expect=2)
            self.run_cli(["reward", "--count", bad], expect=2)
        self.assertFalse(self.state_file.exists())

    def test_corrupt_json_recovers_with_backup(self):
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text("{not valid json!!!", encoding="utf-8")
        s = self.status()
        self.assertEqual(s["flowers_total"], 0)
        s2 = self.run_cli(["reward", "--source", "user", "--reason", "恢复后奖励"])
        self.assertEqual(s2["flowers_total"], 1)
        backups = list(self.state_file.parent.glob("ledger.json.corrupt-*.bak"))
        self.assertTrue(backups, "corrupt file should be backed up")
        json.loads(self.state_file.read_text(encoding="utf-8"))

    def test_reset_modes(self):
        self.run_cli(["config", "--auto-slap", "off", "--self-reward", "off"])
        self.run_cli(["slap", "--reason", "x"])
        self.run_cli(["reset"])
        s = self.status()
        self.assertEqual(s["slaps_total"], 0)
        self.assertFalse(s["auto_slap"])
        self.assertFalse(s["self_reward"])

        self.run_cli(["reset", "--all"])
        s2 = self.status()
        self.assertTrue(s2["auto_slap"])
        self.assertTrue(s2["self_reward"])

    def test_event_log_bounded(self):
        for i in range(105):
            self.run_cli(["reward", "--source", "user", "--count", 1, "--reason", f"r{i}"])
        raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        key = next(iter(raw["projects"]))
        events = raw["projects"][key]["events"]
        self.assertLessEqual(len(events), 100)
        self.assertEqual(self.status()["flowers_total"], 105)

    def test_concurrent_slaps_do_not_lose_updates(self):
        def one(_):
            return self.run_cli(["slap", "--reason", "并发测试"], extra_env=None)["slaps_total"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(one, range(12)))
        s = self.status()
        self.assertEqual(s["slaps_total"], 12)
        # Every mutating command went through state file cleanly.
        json.loads(self.state_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
