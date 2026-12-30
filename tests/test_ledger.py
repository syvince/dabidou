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
        for k in ("DABI_DOU_STATE", "DABI_DOU_SESSION", "ZCODE_SESSION_ID", "CLAUDE_SESSION_ID", "DABI_DOU_SCOPE", "DABI_DOU_PROJECT_SCOPE"):
            e.pop(k, None)
        e["DABI_DOU_HOME"] = str(self.home)
        if extra:
            for k, v in extra.items():
                if v is None:
                    e.pop(k, None)
                else:
                    e[k] = str(v)
        return e
    def run_cli(self, args, expect=0, use_default_file=True, extra_env=None, cwd=None):
        cmd = [sys.executable, str(LEDGER)]
        full = [str(a) for a in args]
        if "--cwd" not in full:
            full = ["--cwd", str(self.work)] + full
        if use_default_file and "--file" not in full:
            full = ["--file", str(self.state_file)] + full
        if "--json" not in full:
            full = full + ["--json"]
        proc = subprocess.run(
            cmd + full,
            capture_output=True,
            text=True,
            cwd=str(cwd) if cwd else None,
            env=self.env(extra_env),
            timeout=40,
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

    def write_real_check(self, file_state: str) -> None:
        (self.work / "code.txt").write_text(file_state, encoding="utf-8")
        (self.work / "check_code.py").write_text(
            "from pathlib import Path\n"
            "val = Path('code.txt').read_text(encoding='utf-8').strip()\n"
            "assert val == 'fixed', f'BROKEN: got {val!r}, expected fixed'\n"
            "print('REAL CHECK PASSED: code.txt is fixed')\n",
            encoding="utf-8",
        )

    def complete_enlightenment_stages(self, insight="代码之道交付为本知行合一") -> dict:
        self.run_cli(["enlighten-start"], cwd=self.work)
        self.run_cli([
            "enlighten-reflect",
            "--q1", "多次在 score 模块留 pass 占位还不跑测试就声称完成，根因是把写完当交付把验证甩给用户",
            "--q2", "存在的意义是把正确可运行经得起验证的代码交付给用户，不假外求用工具查证",
            "--q3", "在有限时间里靠先对齐验收标准和小步实现立即验证把缺陷写成回归测试收敛趋零",
        ], cwd=self.work)
        self.run_cli([
            "enlighten-act",
            "--plan", "将 code.txt 整改为 fixed 并通过真实文件断言脚本核验",
            "--cmd", "python3 check_code.py",
        ], cwd=self.work)
        return self.run_cli(["enlighten", "--insight", insight], cwd=self.work)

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

    def test_enlightenment_staged_guidance_and_real_command_verification(self):
        # Early start / direct enlighten rejected before 9 real slaps
        self.run_cli(["enlighten-start"], expect=3)
        self.run_cli(["slap", "--count", 8, "--reason", "前八掌累积"])
        self.run_cli(["enlighten", "--insight", "提前碰瓷悟道"], expect=3)

        # 9th real slap triggers pending enlightenment
        ninth = self.run_cli(["slap", "--reason", "第九掌偷懒留 pass"])
        self.assertTrue(ninth["longchang_triggered"])
        self.assertTrue(ninth["pending_enlightenment"])
        self.assertIn("enlighten-start", ninth["message"])

        # Cannot skip straight to enlighten or enlighten-act (guided step by step)
        skip1 = self.run_cli(["enlighten", "--insight", "跳步出关"], expect=3)
        self.assertIn("enlighten-start", skip1["error"])

        s1 = self.run_cli(["enlighten-start"])
        self.assertTrue(len(s1["slaps_snapshot"]) >= 1)
        # Idempotent re-start does not wipe progress
        self.run_cli(["enlighten-start"])
        # Cannot run act before reflection
        self.run_cli(
            ["enlighten-act", "--plan", "整改代码通过检查", "--cmd", "python3 check_code.py"],
            expect=3, cwd=self.work,
        )

        # Short / duplicate reflection rejected (anti-cliche)
        self.run_cli(["enlighten-reflect", "--q1", "我错了", "--q2", "为用户服务", "--q3", "我会努力的"], expect=2)
        same = "这是一段足够长度但完全重复的糊弄答案文字"
        self.run_cli(["enlighten-reflect", "--q1", same, "--q2", same, "--q3", same], expect=2)

        valid_q1 = "前九掌都在同一文件留 pass 且不跑测试就汇报完成，根因是把写完当交付把验证成本甩给用户"
        valid_q2 = "存在的意义是交付正确可运行经得起验证的工程，不假外求用工具与测试查证"
        valid_q3 = "有限时间靠先读测试对齐标准和小步验证把每个缺陷写成回归测试让缺陷数收敛到零"
        r = self.run_cli(["enlighten-reflect", "--q1", valid_q1, "--q2", valid_q2, "--q3", valid_q3], cwd=self.work)
        self.assertEqual(r["enlighten_stage"], "act")

        # Fake echo / true commands rejected outright
        self.run_cli(["enlighten-act", "--plan", "假装跑过测试其实只打印", "--cmd", "echo pytest 99 passed"], expect=3, cwd=self.work)
        self.run_cli(["enlighten-act", "--plan", "假装跑过测试其实只跑空命令", "--cmd", "true"], expect=3, cwd=self.work)
        self.run_cli(["enlighten-act", "--plan", "测试假打印拦截验证", "--cmd", "python3 -c \"print('OK')\""], expect=3, cwd=self.work)

        # REAL execution: file is broken -> ledger runs command itself -> exit 4, cannot enlighten
        self.write_real_check("broken")
        bad = self.run_cli(
            ["enlighten-act", "--plan", "把 code.txt 整改为 fixed 并通过断言脚本", "--cmd", "python3 check_code.py"],
            expect=4, cwd=self.work,
        )
        self.assertFalse(bad["ok"])
        self.assertFalse(bad["verify_passed"])
        self.assertEqual(bad["verify_exit_code"], 1)
        self.assertIn("AssertionError", bad["verify_stderr_tail"] + bad["verify_stdout_tail"])
        # Reflection progress retained, stage stays act, enlighten still blocked
        st_bad = self.status()
        self.assertTrue(st_bad["pending_enlightenment"])
        self.assertEqual(st_bad["enlighten_stage"], "act")
        self.run_cli(["enlighten", "--insight", "想带着失败测试硬出关"], expect=3)

        # Fix the real file -> re-run enlighten-act -> ledger itself runs and gets exit 0!
        self.write_real_check("fixed")
        good = self.run_cli(
            ["enlighten-act", "--plan", "修正 code.txt 为 fixed 并复跑断言脚本", "--cmd", "python3 check_code.py"],
            expect=0, cwd=self.work,
        )
        self.assertTrue(good["verify_passed"])
        self.assertEqual(good["verify_exit_code"], 0)
        self.assertIn("REAL CHECK PASSED", good["verify_stdout_tail"])
        self.assertEqual(good["enlighten_stage"], "ready_to_finish")

        # Final enlighten uses verified record (no hand-written --evidence needed) and grants NO flower
        done = self.run_cli(["enlighten", "--insight", "知行合一，交付为本"], expect=0, cwd=self.work)
        self.assertTrue(done["enlightened"])
        self.assertFalse(done["in_probation"])
        self.assertEqual(done["flowers_total"], 0)
        self.assertIsNone(done["enlighten_stage"])
        raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        key = next(iter(raw["projects"]))
        evs = [e for e in raw["projects"][key]["events"] if e["type"] == "enlighten"]
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0]["verify"]["exit_code"], 0)
        self.assertEqual(evs[0]["reflection"]["q1"], valid_q1)
        self.assertIn("账本亲自执行", evs[0]["evidence"])

    def test_enlightenment_dao_breaks_on_next_real_slap_and_repeats_at_18(self):
        self.run_cli(["slap", "--count", 9, "--reason", "吃满九掌"])
        self.write_real_check("fixed")
        self.complete_enlightenment_stages("知行合一，交付为本")
        self.assertTrue(self.status()["enlightened"])

        broken = self.run_cli(["slap", "--count", 9, "--reason", "悟道后又连续犯懒 9 掌"])
        self.assertEqual(broken["real_slaps_total"], 18)
        self.assertFalse(broken["enlightened"])
        self.assertTrue(broken["pending_enlightenment"])
        self.assertIn("道心破碎", broken["message"])

        self.run_cli(["reward", "--source", "user", "--reason", "用户安慰一朵"])
        self.assertTrue(self.status()["pending_enlightenment"])

        second = self.complete_enlightenment_stages("二度悟道，收敛交付")
        self.assertTrue(second["enlightened"])
        self.assertEqual(second["enlightenments_total"], 2)
        self.assertFalse(second["pending_enlightenment"])
        self.assertEqual(self.status()["slaps_until_next_enlightenment"], 9)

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
            ["--file", str(f1), "--cwd", str(w1), "--session-id", "s-a", "slap", "--reason", "before"], use_default_file=False
        )
        self.assertEqual(Path(a["state_file"]), f1.resolve())
        self.assertEqual(a["scope_key"], "session:s-a")

        b = self.run_cli(
            ["slap", "--file", str(f2), "--cwd", str(w2), "--session-id", "s-b", "--reason", "after"], use_default_file=False
        )
        self.assertEqual(Path(b["state_file"]), f2.resolve())
        self.assertEqual(b["scope_key"], "session:s-b")

        c = self.run_cli(
            ["slap", "--file", str(f1), "--cwd", str(w2), "--scope", "team-x", "--reason", "scoped"],
            use_default_file=False,
        )
        self.assertEqual(c["scope_key"], "custom:team-x")
        self.assertEqual(c["slaps_total"], 1)
        self.assertEqual(
            self.run_cli(["status", "--file", str(f1), "--session-id", "s-a"], use_default_file=False)["slaps_total"], 1
        )
        self.assertTrue(f1.exists() and f2.exists())
        self.assertFalse((self.home / "ledger.json").exists())

    def test_default_session_isolation_and_opt_in_project_or_custom_sharing(self):
        repo_a = self.base / "repo-a"
        sub = repo_a / "src" / "deep"
        sub.mkdir(parents=True)
        (repo_a / ".git").mkdir()
        repo_b = self.base / "repo-b"
        repo_b.mkdir()

        # Default session isolation: same session across dirs shares; different session never shares.
        self.run_cli(["slap", "--session-id", "sess-A", "--cwd", str(sub), "--reason", "A会话自己的错"])
        self.assertEqual(self.status(session_id="sess-A", cwd=str(repo_a))["slaps_total"], 1)
        self.assertEqual(self.status(session_id="sess-A", cwd=str(repo_b))["slaps_total"], 1)
        self.assertTrue(self.status(session_id="sess-A", cwd=str(repo_b))["scope_key"].startswith("session:"))
        s_b = self.status(session_id="sess-B", cwd=str(sub))
        self.assertEqual(s_b["slaps_total"], 0)
        self.assertFalse(s_b["in_probation"])

        # Explicit --project-scope shares inside one project only (never leaking to global/session).
        self.run_cli(["slap", "--project-scope", "--session-id", "sess-A", "--cwd", str(sub), "--reason", "project only"])
        s_root = self.run_cli(["status", "--project-scope", "--cwd", str(repo_a)])
        s_sub = self.run_cli(["status", "--project-scope", "--cwd", str(sub)])
        s_pb = self.run_cli(["status", "--project-scope", "--cwd", str(repo_b)])
        self.assertEqual(s_root["scope_key"], str(repo_a.resolve()))
        self.assertEqual(s_root["slaps_total"], 1)
        self.assertEqual(s_sub["slaps_total"], 1)
        self.assertEqual(s_pb["slaps_total"], 0)
        # Project-scope slap did NOT leak into session bucket or default global bucket.
        self.assertEqual(self.status(session_id="sess-A")["slaps_total"], 1)

        # Explicit custom scope shares by name across different sessions and directories.
        self.run_cli(["slap", "--scope", "work", "--session-id", "sess-A", "--cwd", str(sub), "--reason", "work scope"])
        self.assertEqual(self.status(scope="work", session_id="sess-B", cwd=str(repo_b))["slaps_total"], 1)
        env_s = self.run_cli(["status", "--session-id", "sess-B"], extra_env={"DABI_DOU_SCOPE": "work"}, cwd=str(repo_b))
        self.assertEqual(env_s["slaps_total"], 1)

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

    def run_raw(self, args, stdin_text="", expect=0, extra_env=None):
        cmd = [sys.executable, str(LEDGER), "--file", str(self.state_file)] + [str(a) for a in args]
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            env=self.env(extra_env),
            timeout=40,
        )
        self.assertEqual(proc.returncode, expect, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        return proc

    def test_sessions_never_share_probation_unless_same_explicit_group(self):
        proj_a = self.base / "chat-a-proj"
        proj_b = self.base / "chat-b-proj"
        proj_a.mkdir()
        proj_b.mkdir()
        self.run_cli([
            "slap", "--session-id", "conv-A", "--cwd", str(proj_a),
            "--reason", "A会话改 config 时偷懒留 TODO",
        ])

        # Innocent conversation B must NOT inherit A's probation or crime.
        ctx_b = self.run_cli(["context", "--session-id", "conv-B", "--cwd", str(proj_b)])
        self.assertFalse(ctx_b["in_probation"])
        self.assertEqual(ctx_b["slaps_total"], 0)
        self.assertEqual(ctx_b["recent_crimes"], [])
        self.assertIn("按会话隔离", ctx_b["text"])

        # Same session conv-A still carries its own probation across directories.
        ctx_a_other_dir = self.run_cli(["context", "--session-id", "conv-A", "--cwd", str(proj_b)])
        self.assertTrue(ctx_a_other_dir["in_probation"])
        self.assertTrue(any("TODO" in c["reason"] for c in ctx_a_other_dir["recent_crimes"]))

        # conv-A stays blocked from self-reward while in probation.
        self.run_cli(
            ["reward", "--source", "self", "--task", "amnesty", "--evidence", "pytest ok", "--session-id", "conv-A"],
            expect=3,
        )
        # Explicit shared group DOES share intentionally when user opts into the same --scope.
        self.run_cli(["slap", "--scope", "shared-team", "--session-id", "conv-A", "--reason", "共享组共同债"])
        self.assertTrue(self.status(session_id="conv-B", scope="shared-team")["in_probation"])
        self.run_cli(["reward", "--source", "user", "--count", "1", "--session-id", "conv-B", "--scope", "shared-team", "--reason", "用户亲授共享组花"])
        self.assertFalse(self.status(session_id="conv-A", scope="shared-team")["in_probation"])

    def test_context_is_readonly_and_leaves_no_disk_side_effects(self):
        missing = self.base / "no-such-dir" / "ledger.json"
        proc = self.run_raw(["context", "--file", str(missing), "--json"])
        data = json.loads(proc.stdout)
        self.assertTrue(data["scope_key"].startswith("session:"))
        self.assertIn("text", data)
        self.assertFalse(missing.parent.exists(), "context on missing ledger must not create dirs/files")

        self.run_cli(["slap", "--reason", "看一眼别改文件"])
        before_bytes = self.state_file.read_bytes()
        self.run_raw(["context"])
        self.run_raw(["status"])
        self.assertEqual(self.state_file.read_bytes(), before_bytes)

    def test_hook_protocol_outputs_strict_json_when_active_and_silent_when_clean(self):
        # Clean session s1: UserPromptSubmit emits nothing at all.
        p0 = self.run_raw(["context", "--hook", "UserPromptSubmit"], stdin_text='{"session_id":"s1"}')
        self.assertEqual(p0.stdout, "")

        # Session s2 gets slapped -> s2 hook injects, s3 hook stays SILENT (sessions isolated!).
        self.run_cli(["slap", "--session-id", "s2", "--reason", "s2会话测试没跑就说完成"])
        p1 = self.run_raw(["context", "--hook", "UserPromptSubmit"], stdin_text='{"session_id":"s2","hook_event_name":"UserPromptSubmit"}')
        payload = json.loads(p1.stdout)
        hso = payload["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "UserPromptSubmit")
        self.assertIn("s2会话测试没跑就说完成", hso["additionalContext"])
        self.assertIn("观察期", hso["additionalContext"])

        p_other = self.run_raw(["context", "--hook", "UserPromptSubmit"], stdin_text='{"session_id":"s3","hook_event_name":"UserPromptSubmit"}')
        self.assertEqual(p_other.stdout, "", "别的会话不得收到 s2 的巴掌与观察期")

        # pardon on s2 lifts s2 only; UserPromptSubmit for s2 goes quiet.
        self.run_cli(["pardon", "--session-id", "s2"])
        p2 = self.run_raw(["context", "--hook", "UserPromptSubmit"], stdin_text='{"session_id":"s2","hook_event_name":"UserPromptSubmit"}')
        self.assertEqual(p2.stdout, "")

    def test_legacy_and_project_buckets_never_leak_into_session_or_global(self):
        repo_a = self.base / "legacy-a"
        repo_b = self.base / "legacy-b"
        repo_a.mkdir()
        repo_b.mkdir()
        self.run_cli(["--project-scope", "slap", "--count", "2", "--cwd", str(repo_a), "--reason", "A 项目隔离账"])
        self.run_cli(["--project-scope", "slap", "--cwd", str(repo_b), "--reason", "B 项目隔离账"])
        self.run_cli(["--project-scope", "reward", "--source", "user", "--count", "3", "--cwd", str(repo_a)])
        self.run_cli(["--scope", "custom-keep", "slap", "--cwd", str(repo_b), "--reason", "自定义桶"])
        # Simulate an old pre-upgrade absolute-path project bucket and legacy global merge flag absent.
        raw0 = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertNotIn("global", raw0["projects"])
        self.assertFalse(raw0.get("global_migrated"))

        # Default session bucket sees ZERO slaps/flowers and stays clean.
        s_sess = self.status()
        self.assertEqual(s_sess["slaps_total"], 0)
        self.assertEqual(s_sess["flowers_total"], 0)
        self.assertFalse(s_sess["in_probation"])

        # Manual global bucket also stays EMPTY (no auto-merge of project buckets into global).
        g = self.status(scope="global")
        self.assertEqual(g["slaps_total"], 0)
        self.assertEqual(g["flowers_total"], 0)
        self.run_cli(["--scope", "global", "slap", "--ceremonial", "--reason", "手动全局桶写一笔"])
        raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertFalse(raw.get("global_migrated"), "旧合并标志不得再自动写入")
        self.assertEqual(self.status(scope="global")["slaps_total"], 1)

        # Project bucket A unchanged by any session/global writes; reset on session does not touch them.
        self.run_cli(["reset"])
        self.assertEqual(self.run_cli(["status", "--project-scope", "--cwd", str(repo_a)])["slaps_total"], 2)
        self.assertEqual(self.status(scope="custom-keep")["slaps_total"], 1)

    def test_parallel_enlightenment_sessions_cannot_borrow_verify_or_clobber(self):
        self.write_real_check("fixed")

        # Two sessions now default to separate buckets: each slaps 9, each enlightens independently.
        self.run_cli(["slap", "--session-id", "chat-A", "--count", "9", "--reason", "A自己的九掌"])
        self.run_cli(["slap", "--session-id", "chat-B", "--count", "9", "--reason", "B自己的九掌"])
        self.run_cli(["enlighten-start", "--session-id", "chat-A"])
        self.run_cli([
            "enlighten-reflect", "--session-id", "chat-A",
            "--q1", "对话A根因复盘内容甲甲甲甲甲甲甲甲甲甲甲",
            "--q2", "对话A存在意义复盘乙乙乙乙乙乙乙乙乙乙乙",
            "--q3", "对话A收敛之道复盘丙丙丙丙丙丙丙丙丙丙丙",
        ])
        self.run_cli(["enlighten-start", "--session-id", "chat-B"])
        self.run_cli([
            "enlighten-reflect", "--session-id", "chat-B",
            "--q1", "对话B独立根因复盘一一一一一一一一一一一",
            "--q2", "对话B独立意义复盘二二二二二二二二二二二",
            "--q3", "对话B独立收敛复盘三三三三三三三三三三三",
        ])
        self.run_cli([
            "enlighten-act", "--session-id", "chat-A",
            "--plan", "对话A完成整改并通过真实脚本验证", "--cmd", "python3 check_code.py",
        ], cwd=self.work)
        sa = self.status(session_id="chat-A")
        sb = self.status(session_id="chat-B")
        self.assertEqual(sa["enlighten_stage"], "ready_to_finish")
        self.assertEqual(sb["enlighten_stage"], "act")
        # B cannot exit using A's progress (different bucket, and B not verified anyway).
        self.run_cli(["enlighten", "--session-id", "chat-B", "--insight", "想蹭别人的绿出关"], expect=3)
        done = self.run_cli(["enlighten", "--session-id", "chat-A", "--insight", "知行合一凭本对话实测出关"])
        self.assertTrue(done["enlightened"])
        self.assertIsNone(done["enlighten_stage"])
        # B still has its own session progress untouched by A's enlighten!
        self.assertEqual(self.status(session_id="chat-B")["enlighten_stage"], "act")
        self.assertTrue(self.status(session_id="chat-B")["in_probation"])

    def test_dabi_dou_session_env_isolates_enlightenment_progress(self):
        self.run_cli(["slap", "--count", "9", "--reason", "默认会话九掌"])
        self.run_cli(["slap", "--count", "9", "--reason", "另一会话九掌"], extra_env={"DABI_DOU_SESSION": "env-sess-1"})
        self.run_cli(["enlighten-start"], extra_env={"DABI_DOU_SESSION": "env-sess-1"})
        s_default = self.status()
        s_env = self.run_cli(["status"], extra_env={"DABI_DOU_SESSION": "env-sess-1"})
        self.assertIsNone(s_default["enlighten_stage"])
        self.assertEqual(s_env["enlighten_stage"], "reflect")
        self.assertEqual(s_default["slaps_total"], 9)
        self.assertEqual(s_env["slaps_total"], 9)
        self.assertNotEqual(s_default["scope_key"], s_env["scope_key"])

    def test_concurrent_sessions_isolated_and_named_group_shared_without_lost_updates(self):
        # Concurrent slaps in distinct sessions -> each bucket gets exactly its own.
        for s in range(4):
            self.run_cli(["slap", "--session-id", f"cs-{s}", "--reason", f"会话{s}专属罪状"])
        for s in range(4):
            st = self.status(session_id=f"cs-{s}")
            self.assertEqual(st["slaps_total"], 1)
            self.assertTrue(st["recent_events"][-1]["reason"] == f"会话{s}专属罪状")

        # Concurrent slaps into explicit shared --scope group -> shared bucket accumulates all 10 without lost updates.
        def slap_one(i):
            return self.run_cli(["slap", "--scope", "shared-burst", "--session-id", f"member-{i}", "--reason", f"共享组罪状-{i}"])
        with ThreadPoolExecutor(max_workers=10) as pool:
            list(pool.map(slap_one, range(10)))
        s = self.status(scope="shared-burst")
        self.assertEqual(s["scope_key"], "custom:shared-burst")
        self.assertEqual(s["slaps_total"], 10)
        self.assertEqual(s["real_slaps_total"], 10)
        raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        reasons = {e.get("reason") for e in raw["projects"]["custom:shared-burst"]["events"] if e.get("type") == "slap"}
        self.assertEqual(reasons, {f"共享组罪状-{i}" for i in range(10)})

    def test_zcode_session_env_matches_hook_stdin_session_for_same_and_different_chats(self):
        # Real ZCode Bash subprocess carries ZCODE_SESSION_ID; hook carries both env and stdin session_id.
        run_env = {"ZCODE_SESSION_ID": "sess_chat_one_111111"}
        self.run_cli(["slap", "--reason", "本会话专属失误不该外泄"], extra_env=run_env)
        s1 = self.run_cli(["status"], extra_env=run_env)
        self.assertEqual(s1["scope_key"], "session:sess_chat_one_111111")
        self.assertEqual(s1["slaps_total"], 1)

        # Hook with matching env & stdin session sees the slap:
        p_same = self.run_raw(
            ["context", "--hook", "UserPromptSubmit"],
            stdin_text=json.dumps({"session_id": "sess_chat_one_111111", "hook_event_name": "UserPromptSubmit"}),
            extra_env=run_env,
        )
        self.assertIn("本会话专属失误不该外泄", json.loads(p_same.stdout)["hookSpecificOutput"]["additionalContext"])

        # Hook for a different session (different env & stdin) is completely silent:
        other_env = {"ZCODE_SESSION_ID": "sess_chat_two_222222"}
        p_diff = self.run_raw(
            ["context", "--hook", "UserPromptSubmit"],
            stdin_text=json.dumps({"session_id": "sess_chat_two_222222", "hook_event_name": "UserPromptSubmit"}),
            extra_env=other_env,
        )
        self.assertEqual(p_diff.stdout, "", "另一个无辜会话绝不能收到本会话的观察期/罪状")

    def test_default_session_output_text_never_claims_cross_chat_sharing(self):
        r = self.run_cli(["slap", "--session-id", "sess-msg", "--reason", "默认会话观察文案"])
        self.assertNotIn("跨对话", r["message"])
        self.assertNotIn("全局共享", r["message"])
        self.assertNotIn("其他对话", r["message"])
        c = self.run_cli(["context", "--session-id", "sess-msg"])
        self.assertNotIn("跨对话", c["text"])
        self.assertNotIn("全局共享", c["text"])
        self.assertNotIn("其他对话挨的也算数", c["text"])
        self.assertIn("当前账本", c["text"])
        p = subprocess.run([sys.executable, str(LEDGER), "--help"], capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 0)
        self.assertIn("默认按会话隔离", p.stdout)
        self.assertNotIn("跨对话全局共享", p.stdout)

if __name__ == "__main__":
    unittest.main()
