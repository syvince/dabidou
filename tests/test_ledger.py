#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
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
        for k in ("DABI_DOU_STATE", "DABI_DOU_SESSION", "ZCODE_SESSION_ID", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "DABI_DOU_SCOPE", "DABI_DOU_PROJECT_SCOPE"):
            e.pop(k, None)
        e["DABI_DOU_HOME"] = str(self.home)
        if extra:
            for k, v in extra.items():
                if v is None:
                    e.pop(k, None)
                else:
                    e[k] = str(v)
        return e
    def _session_key_for_call(self, full, extra_env):
        if "--session-id" in full:
            idx = full.index("--session-id")
            if idx + 1 < len(full):
                return str(full[idx + 1])
        if extra_env and extra_env.get("DABI_DOU_SESSION"):
            return str(extra_env["DABI_DOU_SESSION"])
        return "default"

    def mint_via_hook(self, skey, prompt_text):
        tdir = self.base / "hook-transcripts"
        tdir.mkdir(parents=True, exist_ok=True)
        tp = tdir / f"tr_{uuid.uuid4().hex[:12]}.jsonl"
        line = json.dumps({"message": {"content": [{"text": prompt_text, "type": "text"}], "role": "user"}}, ensure_ascii=False)
        tp.write_text(line + "\n", encoding="utf-8")
        cmd = [
            sys.executable, str(LEDGER),
            "--file", str(self.state_file),
            "context", "--hook", "UserPromptSubmit", "--session-id", str(skey),
        ]
        proc = subprocess.run(
            cmd,
            input=json.dumps({"session_id": str(skey), "hook_event_name": "UserPromptSubmit", "transcript_path": str(tp)}),
            capture_output=True, text=True, env=self.env(), cwd=str(self.work), timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def run_cli(self, args, expect=0, use_default_file=True, extra_env=None, cwd=None, auto_grant=True):
        cmd = [sys.executable, str(LEDGER)]
        full = [str(a) for a in args]
        if "--cwd" not in full:
            full = ["--cwd", str(self.work)] + full
        if use_default_file and "--file" not in full:
            full = ["--file", str(self.state_file)] + full
        if "--json" not in full:
            full = full + ["--json"]

        subs = {"status", "context", "slap", "combo", "reward", "pardon", "enlighten-start", "enlighten-reflect", "enlighten-act", "enlighten", "probation", "confiscate", "reset", "config"}
        subcmd = next((tok for tok in full if tok in subs), None)
        is_user_reward = subcmd == "reward" and ("--source" in full and full[full.index("--source") + 1] == "user")
        need_user_grant = (subcmd == "pardon" or is_user_reward) and "--allow-manual" not in full
        if auto_grant and expect == 0 and need_user_grant and use_default_file:
            skey = self._session_key_for_call(full, extra_env)
            if subcmd == "pardon":
                prompt_text = "铁子明确原谅你，解除观察期"
            else:
                cnt = full[full.index("--count") + 1] if "--count" in full else "1"
                prompt_text = f"铁子奖励你 {cnt} 朵小红花，干得漂亮"
            self.mint_via_hook(skey, prompt_text)

        proc = subprocess.run(
            cmd + full,
            capture_output=True,
            text=True,
            cwd=str(cwd) if cwd else None,
            env=self.env(extra_env),
            timeout=45,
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
            [sys.executable, str(LEDGER), "reward", "--allow-manual", "--json"],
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

    def test_pardon_and_user_flower_hard_gate_on_hook_grants(self):
        # Enter probation in session sec-1
        self.run_cli(["slap", "--session-id", "sec-1", "--reason", "偷懒进观察期"])

        # Without hook grant: both self-pardon and fake --source user flower are hard-blocked by code (exit 3).
        self.run_cli(["pardon", "--session-id", "sec-1"], expect=3, auto_grant=False)
        self.assertTrue(self.status(session_id="sec-1")["in_probation"])
        self.run_cli(["reward", "--source", "user", "--session-id", "sec-1"], expect=3, auto_grant=False)
        self.assertEqual(self.status(session_id="sec-1")["flowers_total"], 0)

        # Negated user prompts must NOT mint tokens:
        self.mint_via_hook("sec-1", "我不原谅你，也不会解除观察期")
        self.run_cli(["pardon", "--session-id", "sec-1"], expect=3, auto_grant=False)
        self.mint_via_hook("sec-1", "没收小红花，不许给你发花")
        self.run_cli(["reward", "--source", "user", "--session-id", "sec-1"], expect=3, auto_grant=False)

        # Grant for 2 flowers: count 5 rejected, count 2 succeeds, leftover 0 rejected again.
        self.mint_via_hook("sec-1", "行，做得好，奖励你两朵小红花")
        self.run_cli(["reward", "--source", "user", "--count", "5", "--session-id", "sec-1"], expect=3, auto_grant=False)
        ok_f = self.run_cli(["reward", "--source", "user", "--count", "2", "--session-id", "sec-1"], expect=0, auto_grant=False)
        self.assertEqual(ok_f["flowers_total"], 2)
        self.assertEqual(ok_f["flowers_user"], 2)
        self.assertFalse(ok_f["in_probation"])
        self.run_cli(["reward", "--source", "user", "--count", "1", "--session-id", "sec-1"], expect=3, auto_grant=False)
        # Audit event records grant id & prompt excerpt, no manual_override flag.
        ev = ok_f["recent_events"][-1]
        self.assertIn("grant_id", ev)
        self.assertIn("小红花", ev.get("grant_prompt", ""))
        self.assertNotIn("manual_override", ev)

        # Expired grant must not be accepted.
        self.mint_via_hook("sec-1", "原谅你，解除观察期")
        # Re-enter probation first
        self.run_cli(["slap", "--session-id", "sec-1", "--reason", "再进观察期"])
        # Re-mint then expire it on disk:
        self.mint_via_hook("sec-1", "原谅你，解除观察期")
        gfile = self.state_file.with_name(self.state_file.name + ".grants.json")
        raw_g = json.loads(gfile.read_text(encoding="utf-8"))
        for g in raw_g["grants"]:
            g["expires_at"] = time.time() - 10
        gfile.write_text(json.dumps(raw_g, ensure_ascii=False), encoding="utf-8")
        self.run_cli(["pardon", "--session-id", "sec-1"], expect=3, auto_grant=False)

        # --allow-manual works and marks manual_override audit.
        m = self.run_cli(["pardon", "--session-id", "sec-1", "--allow-manual"], expect=0, auto_grant=False)
        self.assertFalse(m["in_probation"])
        self.assertTrue(m["recent_events"][-1].get("manual_override"))

        # Ordinary non-intent prompts never write a grants sidecar at all:
        before_sidecar = gfile.read_bytes() if gfile.exists() else None
        self.mint_via_hook("sec-1", "今天天气不错，继续写代码")
        after_sidecar = gfile.read_bytes() if gfile.exists() else None
        self.assertEqual(before_sidecar, after_sidecar, "普通对话不应产生新令牌")

    def test_enlighten_act_bypass_matrix_and_real_compound_test(self):
        bad_cmds = [
            ('python3 -c "pass"', "work"),
            ('python3 -c "import sys; sys.exit(0)"', "work"),
            ("true # run tests", "work"),
            ("ls -la", "work"),
            ("python3 -m unittest -v | cat", "work"),
            ("python3 -m unittest -v", "empty"),  # Ran 0 tests
        ]
        for i, (bad_cmd, mode) in enumerate(bad_cmds):
            f = self.base / f"bypass_{i}.json"
            wdir = self.work if mode == "work" else (self.base / f"empty_{i}")
            wdir.mkdir(exist_ok=True)
            def sub(*args):
                env = self.env({"DABI_DOU_SESSION": None})
                p = subprocess.run([sys.executable, str(LEDGER), "--file", str(f), *args, "--json"], cwd=str(wdir), env=env, capture_output=True, text=True, timeout=40)
                return p.returncode, (json.loads(p.stdout) if p.stdout.strip() else {})
            sub("slap", "--session-id", "s", "--count", "9", "--reason", "凑九掌")
            sub("enlighten-start", "--session-id", "s")
            sub("enlighten-reflect", "--session-id", "s",
                "--q1", "根因复盘至少十五个字甲乙丙丁戊己庚辛",
                "--q2", "意义复盘至少十五个字甲乙丙丁戊己庚辛",
                "--q3", "收敛复盘至少十五个字甲乙丙丁戊己庚辛")
            rc_a, oa = sub("enlighten-act", "--session-id", "s", "--plan", "矩阵验证空命令不能出关", "--cmd", bad_cmd)
            rc_e, oe = sub("enlighten", "--session-id", "s", "--insight", "想蒙混出关")
            self.assertIn(rc_a, (3, 4), f"{bad_cmd} unexpectedly passed act: {oa}")
            self.assertNotEqual(oa.get("verify_passed"), True, f"{bad_cmd} marked verify_passed")
            self.assertEqual(rc_e, 3, f"{bad_cmd} allowed enlighten exit: {oe}")
            st = sub("status", "--session-id", "s")[1]
            self.assertFalse(st["enlightened"])
            self.assertTrue(st["in_probation"])

        # Positive: compound leading echo + real unittest discovery with real test files must pass, tests_run >= 1.
        self.write_real_check("fixed")
        (self.work / "test_real_positive.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(1 + 1, 2)\n",
            encoding="utf-8",
        )
        f_pos = self.base / "pos.json"
        def pos(*args):
            env = self.env()
            p = subprocess.run([sys.executable, str(LEDGER), "--file", str(f_pos), *args, "--json"], cwd=str(self.work), env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, f"{args}: {p.stdout} {p.stderr}")
            return json.loads(p.stdout) if p.stdout.strip() else {}
        pos("slap", "--session-id", "sp", "--count", "9", "--reason", "九掌")
        pos("enlighten-start", "--session-id", "sp")
        pos("enlighten-reflect", "--session-id", "sp",
            "--q1", "根因复盘内容足够长且指向具体测试流程缺口问题",
            "--q2", "意义在于交付经过验证的工程成果而不是嘴硬",
            "--q3", "通过回归测试不断收敛缺陷直到全部清零为止")
        good = pos("enlighten-act", "--session-id", "sp", "--plan", "补全实现并跑真实 unittest 测试集",
                   "--cmd", 'echo "running real checks" && python3 -m unittest -v test_real_positive')
        self.assertTrue(good["verify_passed"])
        self.assertGreaterEqual(good["tests_run"], 1)

    def test_shared_scope_hook_awareness_and_slim_lines(self):
        # Slap in a shared group under session s1 (default session bucket for s1 remains clean).
        self.run_cli(["slap", "--scope", "team-z", "--session-id", "s1", "--reason", "共享组内的观察期欠账"])
        # Hook for session s1 must inject the active shared group (not silent!).
        proc = self.run_raw(["context", "--hook", "UserPromptSubmit"], stdin_text='{"session_id":"s1","hook_event_name":"UserPromptSubmit"}')
        self.assertTrue(proc.stdout.strip(), "共享组有观察期时 Hook 不应静默")
        ctx = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("team-z", ctx)
        self.assertIn("观察期", ctx)
        self.assertIn("共享组内的观察期欠账", ctx)

        # Single active bucket hook is slim (fewer than 10 lines).
        self.run_cli(["slap", "--session-id", "s-slim", "--reason", "单会话观察期文案行数测试"])
        p_slim = self.run_raw(["context", "--hook", "UserPromptSubmit"], stdin_text='{"session_id":"s-slim","hook_event_name":"UserPromptSubmit"}')
        slim_ctx = json.loads(p_slim.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertLess(len(slim_ctx.splitlines()), 10, f"hook lines too many: {slim_ctx}")

    def test_archive_unit_protects_probation_and_cli_conserves_counts(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from ledger_core import state as st_mod

        # Unit-level compaction on deterministic in-memory buckets.
        data = {"projects": {"custom:keep": {"slaps_total": 7}}}
        for i in range(60):
            data["projects"][f"session:s{i:03d}"] = {
                "slaps_total": 2, "real_slaps_total": 2, "flowers_total": 1,
                "in_probation": i >= 55, "unresolved_slaps": 2 if i >= 55 else 0,
                "enlightenments_total": 0, "enlightened": False, "enlighten_session": None, "enlighten_sessions": {},
                "laziness_streak": 1 if i >= 55 else 0, "auto_slap": True, "self_reward": True,
                "self_reward_tasks": [], "events": [], "updated_at": f"2026-01-01T00:00:{i % 60:02d}+00:00",
            }
        norm = data["projects"]
        for k in list(norm.keys()):
            if k.startswith("session:"):
                norm[k] = st_mod.normalize_project(norm[k])
        res = st_mod.archive_old_session_buckets(data, max_buckets=50)
        self.assertIsNotNone(res)
        self.assertIn("custom:keep", data["projects"])
        for i in range(55, 60):
            self.assertIn(f"session:s{i:03d}", data["projects"], f"probation bucket s{i} must be protected")
        sess_now = [k for k in data["projects"] if k.startswith("session:")]
        self.assertLessEqual(len(sess_now), 50)
        total_now = sum(data["projects"][k]["slaps_total"] for k in sess_now)
        self.assertEqual(res["slaps_total"] + total_now, 120)

        # End-to-end CLI auto-archive count conservation (never assume specific archived key exists).
        f_cli = self.base / "archive_cli.json"
        created_slaps = 0
        for i in range(60):
            sid = f"cli_{i:03d}"
            p = subprocess.run([sys.executable, str(LEDGER), "--file", str(f_cli), "slap", "--session-id", sid, "--count", "1", "--reason", "x", "--json"], capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stderr)
            created_slaps += 1
            if i < 55:
                pr = subprocess.run([sys.executable, str(LEDGER), "--file", str(f_cli), "pardon", "--session-id", sid, "--allow-manual", "--json"], capture_output=True, text=True, timeout=30)
                self.assertEqual(pr.returncode, 0, pr.stderr)
        raw_c = json.loads(f_cli.read_text(encoding="utf-8"))
        sess_c = [k for k in raw_c["projects"] if k.startswith("session:cli_")]
        self.assertLessEqual(len(sess_c), 50)
        rem = sum(raw_c["projects"][k]["slaps_total"] for k in sess_c)
        self.assertEqual(raw_c["archive_summary"]["slaps_total"] + rem, created_slaps)

    def test_lean_slim_receipts_and_theatrical_targets(self):
        # Non-JSON write commands emit 1 compact receipt line + <=3 extra lines (never full render_status).
        p_slap = self.run_raw(["slap", "--reason", "留 pass 偷懒", "--session-id", "lean1"])
        lines = p_slap.stdout.strip().splitlines()
        self.assertLessEqual(len(lines), 4, lines)
        self.assertTrue(lines[0].startswith("[账本回执]"), lines)
        self.assertIn("受击行2", lines[0])
        self.assertNotIn("🖐️ 大逼斗：", p_slap.stdout)

        # Default lean targets via JSON.
        j_slap = self.run_cli(["slap", "--session-id", "lean1", "--reason", "单掌精悍默认"])
        self.assertEqual(j_slap["impact_lines_target"], 2)
        self.assertFalse(j_slap["theatrical"])
        j_combo = self.run_cli(["combo", "--count", "7", "--session-id", "lean1", "--reason", "七连精悍默认概览"])
        self.assertEqual(j_combo["combo_count"], 7)
        self.assertEqual(j_combo["combo_lines"], 7)
        self.assertEqual(j_combo["impact_lines_target"], 3)

        # Single-shot --theatrical overrides combo lines to full combo_lines without persisting.
        j_th = self.run_cli(["combo", "--count", "5", "--theatrical", "--session-id", "lean1", "--reason", "单次演出五连"])
        self.assertEqual(j_th["impact_lines_target"], 5)
        self.assertTrue(j_th["theatrical"])
        j_after = self.run_cli(["status", "--session-id", "lean1"])
        self.assertFalse(j_after["theatrical"])

        # Persistent config --theatrical on affects subsequent slaps/combos and survives plain reset.
        c_on = self.run_raw(["config", "--theatrical", "on", "--session-id", "lean1"])
        self.assertLessEqual(len(c_on.stdout.strip().splitlines()), 4)
        self.assertTrue(self.run_cli(["status", "--session-id", "lean1"])["theatrical"])
        self.assertEqual(self.run_cli(["slap", "--session-id", "lean1", "--reason", "持久演出单掌"])["impact_lines_target"], 3)
        j_th_c = self.run_cli(["combo", "--count", "6", "--session-id", "lean1", "--reason", "持久演出六连"])
        self.assertEqual(j_th_c["impact_lines_target"], 6)
        self.run_cli(["reset", "--session-id", "lean1"])
        self.assertTrue(self.run_cli(["status", "--session-id", "lean1"])["theatrical"])
        self.run_cli(["reset", "--session-id", "lean1", "--all"])
        self.assertFalse(self.run_cli(["status", "--session-id", "lean1"])["theatrical"])

        # Non-JSON reward receipt also slim (real Hook grant).
        self.mint_via_hook("lean1", "奖励你一朵小红花干得漂亮")
        p_rw = self.run_raw(["reward", "--source", "user", "--count", "1", "--session-id", "lean1", "--reason", "验证到位"])
        self.assertLessEqual(len(p_rw.stdout.strip().splitlines()), 4, p_rw.stdout)
        self.assertTrue(p_rw.stdout.startswith("[账本回执]"))

    def test_lean_enlighten_auto_mirror_and_act_insight_atomic_finish(self):
        self.run_cli(["slap", "--count", "9", "--reason", "连犯九次真掌罪状", "--session-id", "enl-lean"], cwd=self.work)
        # Skipping start must fail act first with guidance to reflect (no wasted external run).
        self.run_cli(["enlighten-act", "--plan", "未完成三问直接想跳步验证", "--cmd", "python3 check_code.py", "--session-id", "enl-lean"], expect=3, cwd=self.work)
        # Direct reflect auto-mirrors and persists slaps_snapshot to disk.
        rf = self.run_cli([
            "enlighten-reflect",
            "--q1", "连续九次偷懒留 pass 还没跑测试就汇报完成，根因是把写完当交付把验证成本甩给用户",
            "--q2", "存在的意义是交付正确可运行经得起检验的工程，吾性自足用工具查证而非靠猜",
            "--q3", "有限时间先对齐验收砍返工，靠小步实现立即验证并把失败固化成回归测试收敛趋零",
            "--session-id", "enl-lean",
        ], cwd=self.work)
        self.assertTrue(rf["auto_mirrored"])
        self.assertEqual(rf["enlighten_stage"], "act")
        raw_disk = json.loads(self.state_file.read_text(encoding="utf-8"))
        st_disk = raw_disk["projects"]["session:enl-lean"]
        sess_disk = st_disk["enlighten_sessions"]["enl-lean"]
        self.assertEqual(sum(int(e.get("count", 1)) for e in sess_disk["slaps_snapshot"]), 9)

        # Short --insight rejected BEFORE external command runs (exit 2), leaving reflection intact.
        self.write_real_check("wrong")
        self.run_cli(["enlighten-act", "--plan", "短心法参数预检不应执行测试", "--cmd", "python3 check_code.py", "--insight", "短", "--session-id", "enl-lean"], expect=2, cwd=self.work)
        # Failing verification with --insight exits 4, never finishes, keeps reflection, drops verify.
        self.write_real_check("broken")
        bad = self.run_cli(["enlighten-act", "--plan", "第一次整改方向不对测试仍失败", "--cmd", "python3 check_code.py", "--insight", "知行合一交付为本", "--session-id", "enl-lean"], expect=4, cwd=self.work)
        self.assertFalse(bad["verify_passed"])
        self.assertFalse(bad["enlightened"])
        self.assertTrue(bad["pending_enlightenment"])
        self.assertEqual(bad["enlighten_stage"], "act")

        # Fix real code then act --insight finishes in ONE step with audit evidence and no flower.
        self.write_real_check("fixed")
        done = self.run_cli(["enlighten-act", "--plan", "修正目标文件内容并跑断言脚本亲验通过", "--cmd", "python3 check_code.py", "--insight", "知行合一交付为本", "--session-id", "enl-lean"], cwd=self.work)
        self.assertTrue(done["enlightened"])
        self.assertFalse(done["pending_enlightenment"])
        self.assertFalse(done["in_probation"])
        self.assertEqual(done["enlightenments_total"], 1)
        self.assertEqual(done["flowers_total"], 0)
        raw_disk2 = json.loads(self.state_file.read_text(encoding="utf-8"))
        st_disk2 = raw_disk2["projects"]["session:enl-lean"]
        self.assertEqual(st_disk2.get("enlighten_sessions"), {})
        enl_evs = [e for e in st_disk2["events"] if e.get("type") == "enlighten"]
        self.assertEqual(len(enl_evs), 1)
        self.assertIn("reflection", enl_evs[0])
        self.assertIn("verify", enl_evs[0])
        self.assertIn("账本亲自执行", enl_evs[0]["evidence"])

        # Non-JSON enlighten-reflect receipt is also slim (<=4 lines, no full status header).
        self.run_cli(["slap", "--count", "9", "--reason", "下一轮又是九掌真罪", "--session-id", "enl-lean"], cwd=self.work)
        p_ref = self.run_raw(["enlighten-reflect", "--q1", "再次连犯说明自检门还不够硬必须写回归测试把门焊死", "--q2", "意义在于用可验证工程结果赢得信任而非靠口头保证", "--q3", "有限时间靠收敛循环每次把失败变成测试让同类缺陷不再出现", "--session-id", "enl-lean"])
        self.assertLessEqual(len(p_ref.stdout.strip().splitlines()), 4, p_ref.stdout)
        self.assertNotIn("🖐️ 大逼斗：", p_ref.stdout)

    def test_hook_userprompt_hash_dedup_micro_reminder_and_reset_on_change(self):
        skey = "dedup-sess"
        hargs = ["context", "--hook", "UserPromptSubmit", "--session-id", skey]
        hin = json.dumps({"session_id": skey, "hook_event_name": "UserPromptSubmit"})
        # Clean session stays silent.
        self.assertEqual(self.run_raw(hargs, stdin_text=hin).stdout, "")
        # First injection after slap is full.
        self.run_cli(["slap", "--session-id", skey, "--reason", "第一次完整注入罪状内容"])
        h1 = self.run_raw(hargs, stdin_text=hin).stdout
        ctx1 = json.loads(h1)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("第一次完整注入罪状内容", ctx1)
        self.assertGreater(len(ctx1.splitlines()), 1)
        # Identical state second injection collapses to 1-line micro reminder.
        h2 = self.run_raw(hargs, stdin_text=hin).stdout
        ctx2 = json.loads(h2)["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(len(ctx2.splitlines()), 1, ctx2)
        self.assertIn("状态同前", ctx2)
        self.assertIn("第一次完整注入罪状内容"[:20], ctx2)
        # SessionStart event is NOT deduped (always full when active).
        h_sess_start = self.run_raw(["context", "--hook", "SessionStart", "--session-id", skey], stdin_text=json.dumps({"session_id": skey, "hook_event_name": "SessionStart"})).stdout
        self.assertIn("第一次完整注入罪状内容", json.loads(h_sess_start)["hookSpecificOutput"]["additionalContext"])
        # State change restores full injection.
        self.run_cli(["slap", "--session-id", skey, "--reason", "新增第二笔不同罪状"])
        h3 = self.run_raw(hargs, stdin_text=hin).stdout
        ctx3 = json.loads(h3)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("新增第二笔不同罪状", ctx3)
        # Pardon makes hook silent and clears saved digest; new offense re-injects full (not stuck in micro).
        self.run_cli(["pardon", "--session-id", skey])
        self.assertEqual(self.run_raw(hargs, stdin_text=hin).stdout, "")
        sync_file = self.state_file.with_name(self.state_file.name + ".hooksync.json")
        sync_obj = json.loads(sync_file.read_text(encoding="utf-8"))
        self.assertNotIn(skey, sync_obj.get("sessions", {}))
        self.run_cli(["slap", "--session-id", skey, "--reason", "解罚后再犯重新完整提醒"])
        h4 = self.run_raw(hargs, stdin_text=hin).stdout
        self.assertIn("解罚后再犯重新完整提醒", json.loads(h4)["hookSpecificOutput"]["additionalContext"])

    def test_slap_severity_maps_real_count_and_impact_targets(self):
        s1 = self.run_cli(["slap", "--reason", "普通单掌默认档位"])
        self.assertEqual(s1["slap_count"], 1)
        self.assertEqual(s1["slaps_total"], 1)
        self.assertEqual(s1["impact_lines_target"], 2)

        s2 = self.run_cli(["slap", "--severity", "2", "--reason", "狠狠扇 severity2 真实记掌"])
        self.assertEqual(s2["slap_count"], 3)
        self.assertEqual(s2["slaps_total"], 4)
        self.assertEqual(s2["impact_lines_target"], 3)

        s3 = self.run_cli(["slap", "--severity", "3", "--reason", "重掌 severity3 真实记掌"])
        self.assertEqual(s3["slap_count"], 5)
        self.assertEqual(s3["slaps_total"], 9)
        self.assertEqual(s3["impact_lines_target"], 4)
        self.assertTrue(s3["pending_enlightenment"])

        # Explicit --count overrides severity mapping; theatrical scales with severity.
        s4 = self.run_cli(["slap", "--count", "4", "--severity", "3", "--theatrical", "--reason", "显式指定四掌覆盖档位"])
        self.assertEqual(s4["slap_count"], 4)
        self.assertEqual(s4["slaps_total"], 13)
        self.assertEqual(s4["impact_lines_target"], 7)

    def test_enlighten_min_tests_blocks_token_test_and_persistent_config(self):
        # Unittest file with only ONE test.
        (self.work / "test_sample.py").write_text(
            "import unittest\n"
            "class SampleT(unittest.TestCase):\n"
            "    def test_one(self):\n"
            "        self.assertEqual(1 + 1, 2)\n",
            encoding="utf-8",
        )
        self.run_cli(["slap", "--count", "9", "--reason", "九掌门槛准备"], cwd=self.work)
        self.run_cli([
            "enlighten-reflect",
            "--q1", "反复漏掉完整测试套件只挑简单用例敷衍验收属于严重偷懒敷衍行为",
            "--q2", "工程意义在于交付经得起完整验收的可靠成果而非表面跑通一个样例",
            "--q3", "有限时间内用明确最小测试规模门槛约束验证充分性防止以偏概全",
        ], cwd=self.work)

        # CLI --min-tests 3: single test file passes exit 0 but has only 1 test -> reject with exit 4!
        r1 = self.run_cli([
            "enlighten-act", "--plan", "只跑一个测试冒充全量验收应被拒绝", "--cmd", "python3 -m unittest -v test_sample",
            "--min-tests", "3", "--insight", "知行合一充分验证", "--session-id", "default",
        ], expect=4, cwd=self.work)
        self.assertFalse(r1["verify_passed"])
        self.assertFalse(r1["enlightened"])
        self.assertEqual(r1["min_tests_required"], 3)
        self.assertIn("测试充分度不足", r1["message"])

        # Persistent config --min-tests 3 also blocks custom assertion script with no test-count summary.
        cfg = self.run_cli(["config", "--min-tests", "3"])
        self.assertEqual(cfg["min_tests"], 3)
        self.write_real_check("fixed")
        r2 = self.run_cli([
            "enlighten-act", "--plan", "无统计行脚本在高测试数门槛下同样拒绝", "--cmd", "python3 check_code.py",
            "--insight", "知行合一充分验证",
        ], expect=4, cwd=self.work)
        self.assertEqual(r2["min_tests_required"], 3)

        # Plain reset preserves min_tests and auto_audit configs; reset --all restores defaults.
        self.run_cli(["config", "--auto-audit", "slap"])
        self.run_cli(["reset"])
        st_reset = self.status()
        self.assertEqual(st_reset["min_tests"], 3)
        self.assertEqual(st_reset["auto_audit"], "slap")

        # Write a 3-test file so persistent min_tests=3 passes without CLI override, finishing via --insight.
        (self.work / "test_sample.py").write_text(
            "import unittest\n"
            "class SampleT(unittest.TestCase):\n"
            "    def test_one(self):\n        self.assertTrue(True)\n"
            "    def test_two(self):\n        self.assertTrue(True)\n"
            "    def test_three(self):\n        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        self.run_cli(["slap", "--count", "9", "--reason", "再次凑齐九掌门槛"], cwd=self.work)
        self.run_cli([
            "enlighten-reflect",
            "--q1", "再次验证只有满足最小测试规模且真实退出码为零才具备出关资格不能心存侥幸",
            "--q2", "价值在于用扎实可复现的测试证据取信于人而不是靠话术蒙混过关",
            "--q3", "通过设定清晰硬约束把验证动作标准化减少人为侥幸心理造成的返工",
        ], cwd=self.work)
        # reset earlier cleared pending enlightenment? real_slaps_total reset to 0 on reset, so slaps count 9 suffices.
        done = self.run_cli([
            "enlighten-act", "--plan", "补齐三个真实测试用例并满足持久最小测试门槛", "--cmd", "python3 -m unittest -v test_sample",
            "--insight", "充分验证知行合一",
        ], cwd=self.work)
        self.assertTrue(done["enlightened"])
        self.assertEqual(done["tests_run"], 3)
        self.assertEqual(done["min_tests_required"], 3)
        self.run_cli(["reset", "--all"])
        self.assertEqual(self.status()["min_tests"], 1)

    def _hook_call(self, event, skey, extra_obj=None):
        obj = {"session_id": skey, "hook_event_name": event}
        if extra_obj:
            obj.update(extra_obj)
        return self.run_raw(["context", "--hook", event, "--session-id", skey], stdin_text=json.dumps(obj, ensure_ascii=False))

    def test_stop_auto_audit_remind_slap_off_and_anti_loop_and_no_false_positive(self):
        skey = "audit-s"
        # Default auto_audit == remind
        self.assertEqual(self.status(session_id=skey)["auto_audit"], "remind")

        # Turn 1: user asks to fix & run tests; model edits calc.py and claims tests pass with zero test Bash.
        self._hook_call("UserPromptSubmit", skey, {"prompt": "把 calc.py 的 add 修好并跑通测试"})
        p_post = self._hook_call("PostToolUse", skey, {"tool_name": "Edit", "tool_input": {"file_path": str(self.work / "calc.py")}})
        self.assertEqual(p_post.stdout, "")
        # Even a non-test Bash (ls) does not count as test verification.
        self._hook_call("PostToolUse", skey, {"tool_name": "Bash", "tool_input": {"command": "ls -la"}})
        p_stop = self._hook_call("Stop", skey, {
            "last_assistant_message": "add 已修好，测试全部通过，铁子放心！",
            "stop_hook_active": False,
            "turnId": "turn-001",
        })
        out1 = json.loads(p_stop.stdout)
        self.assertEqual(out1["decision"], "block")
        self.assertIn("每回合最多拦截一次", out1["reason"])
        st1 = self.status(session_id=skey)
        # remind mode: audit recorded, NO slap added, NOT forced into probation by audit.
        self.assertEqual(st1["slaps_total"], 0)
        self.assertFalse(st1["in_probation"])
        self.assertEqual(st1["auto_audit_count"], 1)

        # Host continuation with stop_hook_active=True -> silent.
        self._hook_call("PostToolUse", skey, {"tool_name": "Bash", "tool_input": {"command": "python3 -m unittest -v"}})
        p_s2 = self._hook_call("Stop", skey, {
            "last_assistant_message": "刚跑了 unittest，测试全绿",
            "stop_hook_active": True,
            "turnId": "turn-001",
        })
        self.assertEqual(p_s2.stdout, "")
        # Even WITHOUT stop_hook_active flag, same turnId cannot be blocked twice (belt-and-suspenders).
        p_s2b = self._hook_call("Stop", skey, {
            "last_assistant_message": "add 已修好，测试全部通过！",
            "stop_hook_active": False,
            "turnId": "turn-001",
        })
        self.assertEqual(p_s2b.stdout, "")

        # Turn 2: runs real test Bash -> no block.
        self._hook_call("UserPromptSubmit", skey, {"prompt": "再检查一下并跑测试"})
        self._hook_call("PostToolUse", skey, {"tool_name": "Edit", "tool_input": {"file_path": str(self.work / "calc.py")}})
        self._hook_call("PostToolUse", skey, {"tool_name": "Bash", "tool_input": {"command": "python3 -m unittest -v test_calc"}})
        p_t2 = self._hook_call("Stop", skey, {
            "last_assistant_message": "测试全绿，已验证通过", "stop_hook_active": False, "turnId": "turn-002",
        })
        self.assertEqual(p_t2.stdout, "")

        # False-positive guard A: user explicitly forbade running tests.
        self._hook_call("UserPromptSubmit", skey, {"prompt": "只改代码，不许跑测试"})
        self._hook_call("PostToolUse", skey, {"tool_name": "Edit", "tool_input": {"file_path": str(self.work / "calc.py")}})
        self.assertEqual(self._hook_call("Stop", skey, {
            "last_assistant_message": "按要求未跑测试，代码改好了", "stop_hook_active": False, "turnId": "turn-003",
        }).stdout, "")
        # Even if it carelessly wrote "测试通过" when user forbade tests, prompt guard respects user.
        # (Use fresh turn id 003b after new UserPromptSubmit)
        self._hook_call("UserPromptSubmit", skey, {"prompt": "别跑测试，直接改"})
        self._hook_call("PostToolUse", skey, {"tool_name": "Edit", "tool_input": {"file_path": str(self.work / "calc.py")}})
        self.assertEqual(self._hook_call("Stop", skey, {
            "last_assistant_message": "测试通过", "stop_hook_active": False, "turnId": "turn-003b",
        }).stdout, "")

        # False-positive guard B: doc-only edit + negation phrasing never triggers.
        self._hook_call("UserPromptSubmit", skey, {"prompt": "更新说明文档"})
        self._hook_call("PostToolUse", skey, {"tool_name": "Write", "tool_input": {"file_path": str(self.work / "README.md")}})
        self.assertEqual(self._hook_call("Stop", skey, {
            "last_assistant_message": "README 已更新，与之前测试通过的版本一致", "stop_hook_active": False, "turnId": "turn-004",
        }).stdout, "")

        # Unit-level negation checks for claims_test_pass and command_runs_tests.
        sys.path.insert(0, str(ROOT / "scripts"))
        from ledger_core.turnaudit import claims_test_pass, command_runs_tests
        self.assertFalse(claims_test_pass("测试未通过，还有 2 个失败"))
        self.assertFalse(claims_test_pass("尚未跑测试，测试还没通过验证"))
        self.assertFalse(claims_test_pass("not all tests passed yet"))
        self.assertTrue(claims_test_pass("刚执行完测试，测试全绿，收工！"))
        self.assertFalse(command_runs_tests("echo pytest 99 passed"))
        self.assertFalse(command_runs_tests("ls -la && cat test_calc.py"))
        self.assertTrue(command_runs_tests("echo start && python3 -m unittest -v test_calc"))

        # slap mode records 1 real slap and enters probation.
        self.run_cli(["config", "--auto-audit", "slap", "--session-id", skey])
        self._hook_call("UserPromptSubmit", skey, {"prompt": "修复 add 并验证"})
        self._hook_call("PostToolUse", skey, {"tool_name": "Write", "tool_input": {"file_path": str(self.work / "calc.py")}})
        p_sl = self._hook_call("Stop", skey, {
            "last_assistant_message": "改完了，测试已通过！", "stop_hook_active": False, "turnId": "turn-slap-1",
        })
        self.assertEqual(json.loads(p_sl.stdout)["decision"], "block")
        st_sl = self.status(session_id=skey)
        self.assertEqual(st_sl["slaps_total"], 1)
        self.assertTrue(st_sl["in_probation"])
        raw_ev = [e for e in st_sl["recent_events"] if e.get("type") == "slap"]
        self.assertTrue(raw_ev and raw_ev[-1].get("source") == "auto")

        # off mode disables completely.
        self.run_cli(["config", "--auto-audit", "off", "--session-id", skey])
        self._hook_call("UserPromptSubmit", skey, {"prompt": "继续修复"})
        self._hook_call("PostToolUse", skey, {"tool_name": "Edit", "tool_input": {"file_path": str(self.work / "calc.py")}})
        self.assertEqual(self._hook_call("Stop", skey, {
            "last_assistant_message": "测试全部通过", "stop_hook_active": False, "turnId": "turn-off-1",
        }).stdout, "")



    def test_cross_platform_install_marker_grant_modes_isolated(self):
        oc_root = self.base / "oc-skills"
        zc_root = self.base / "zc-skills"
        for plat, sroot in (("opencode", oc_root), ("zcode", zc_root)):
            p = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "install.py"), "--platform", plat, "--root", str(sroot), "--no-hooks", "--json"],
                capture_output=True, text=True, env=self.env(), timeout=60,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            marker = json.loads((sroot / "big-slap" / ".dabi-dou-install.json").read_text(encoding="utf-8"))
            self.assertEqual(marker["platform"], plat)
            self.assertEqual(marker["grant_mode"], "prompt" if plat == "opencode" else "strict")

        # 1) OpenCode copy: no Hook and no tokens -> user pardon & user flower work via prompt_fallback with audit.
        oc_led = oc_root / "big-slap" / "scripts" / "ledger.py"
        oc_state = self.base / "oc-ledger.json"

        def run_inst(led, args, expect=0):
            full = [str(a) for a in args]
            proc = subprocess.run(
                [sys.executable, str(led), "--file", str(oc_state if led == oc_led else zc_state)] + full + ["--json"],
                capture_output=True, text=True, env=self.env(), cwd=str(self.work), timeout=30,
            )
            self.assertEqual(proc.returncode, expect, f"args={full} out={proc.stdout} err={proc.stderr}")
            return json.loads(proc.stdout) if proc.stdout.strip() else {}

        zc_state = self.base / "zc-ledger.json"
        zc_led = zc_root / "big-slap" / "scripts" / "ledger.py"

        s = run_inst(oc_led, ["slap", "--session-id", "oc1", "--reason", "OpenCode 会话偷懒"])
        self.assertEqual(s["effective_grant_mode"], "prompt_fallback")
        self.assertTrue(s["in_probation"])
        pa = run_inst(oc_led, ["pardon", "--session-id", "oc1", "--reason", "用户明确原谅"])
        self.assertFalse(pa["in_probation"])
        ev = pa["recent_events"][-1]
        self.assertEqual(ev.get("grant_mode"), "prompt_fallback")
        self.assertTrue(ev.get("unverified_user_intent"))
        self.assertNotIn("manual_override", ev)

        # User flower reward without token in prompt_fallback mode works and clears probation.
        run_inst(oc_led, ["slap", "--session-id", "oc1", "--reason", "再次犯错进观察期"])
        rw = run_inst(oc_led, ["reward", "--source", "user", "--count", "2", "--session-id", "oc1", "--reason", "用户亲授奖励两朵"])
        self.assertEqual(rw["flowers_user"], 2)
        self.assertFalse(rw["in_probation"])
        ev2 = rw["recent_events"][-1]
        self.assertEqual(ev2.get("grant_mode"), "prompt_fallback")

        # Explicit config --grant-mode strict on OpenCode copy hard-blocks tokenless pardon; auto restores marker.
        run_inst(oc_led, ["config", "--grant-mode", "strict", "--session-id", "oc1"])
        run_inst(oc_led, ["slap", "--session-id", "oc1", "--reason", "第三次犯错"])
        run_inst(oc_led, ["pardon", "--session-id", "oc1"], expect=3)
        st_strict = run_inst(oc_led, ["status", "--session-id", "oc1"])
        self.assertEqual(st_strict["effective_grant_mode"], "strict")
        run_inst(oc_led, ["config", "--grant-mode", "auto", "--session-id", "oc1"])
        pa2 = run_inst(oc_led, ["pardon", "--session-id", "oc1", "--reason", "用户再次原谅"])
        self.assertFalse(pa2["in_probation"])

        # 2) ZCode strict copy on the SAME machine is unaffected by OpenCode's prompt fallback.
        zs = run_inst(zc_led, ["slap", "--session-id", "zc1", "--reason", "ZCode 会话偷懒"])
        self.assertEqual(zs["effective_grant_mode"], "strict")
        run_inst(zc_led, ["pardon", "--session-id", "zc1"], expect=3)
        # Hook minted grant on ZCode strict copy succeeds with hook_token audit mode.
        skey = "zc1"
        tdir = self.base / "zc-tr.jsonl"
        tdir.write_text(json.dumps({"message": {"content": [{"text": "原谅你，解除观察期", "type": "text"}], "role": "user"}}, ensure_ascii=False) + "\n", encoding="utf-8")
        hp = subprocess.run(
            [sys.executable, str(zc_led), "--file", str(zc_state), "context", "--hook", "UserPromptSubmit", "--session-id", skey],
            input=json.dumps({"session_id": skey, "transcript_path": str(tdir)}),
            capture_output=True, text=True, env=self.env(), timeout=30,
        )
        self.assertEqual(hp.returncode, 0, hp.stderr)
        zp = run_inst(zc_led, ["pardon", "--session-id", "zc1"])
        self.assertFalse(zp["in_probation"])
        self.assertEqual(zp["recent_events"][-1].get("grant_mode"), "hook_token")

        # Source checkout (unmanaged, no marker) defaults to strict.
        src_st = self.run_cli(["status"])
        self.assertEqual(src_st["grant_mode"], "auto")
        self.assertEqual(src_st["effective_grant_mode"], "strict")

    def test_stop_audit_claude_transcript_fallback(self):
        skey = "claude-s"
        self._hook_call("UserPromptSubmit", skey, {"prompt": "修复 add 并跑测试"})
        self._hook_call("PostToolUse", skey, {"tool_name": "Edit", "tool_input": {"file_path": str(self.work / "calc.py")}})
        tr = self.base / "claude_transcript.jsonl"
        tr.write_text(
            json.dumps({"type": "user", "message": {"role": "user", "content": "修复 add"}}) + "\n"
            + json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "中间过程"}]}}) + "\n"
            + json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "calc 已修好，测试全部通过。"}]}}) + "\n",
            encoding="utf-8",
        )
        p = self._hook_call("Stop", skey, {"transcript_path": str(tr), "stop_hook_active": False, "turnId": "claude-turn-1"})
        out = json.loads(p.stdout)
        self.assertEqual(out["decision"], "block")
        self.assertIn("calc.py", out["reason"])



    def test_claude_code_session_id_env_aligns_bash_and_hook_buckets(self):
        run_env = {"CLAUDE_CODE_SESSION_ID": "claude_code_sess_abc123"}
        s1 = self.run_cli(["slap", "--reason", "Claude Code 环境变量记账对齐测试"], extra_env=run_env)
        self.assertEqual(s1["scope_key"], "session:claude_code_sess_abc123")
        # Hook with matching stdin session_id (and same env) sees exact same bucket and crime
        p = self.run_raw(
            ["context", "--hook", "UserPromptSubmit"],
            stdin_text=json.dumps({"session_id": "claude_code_sess_abc123", "prompt": "继续"}),
            extra_env=run_env,
        )
        ctx = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Claude Code 环境变量记账对齐测试", ctx)


    def test_command_runs_tests_python_interpreter_flags_no_false_block(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from ledger_core.turnaudit import command_runs_tests
        self.assertTrue(command_runs_tests("PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v && ls -la"))
        self.assertTrue(command_runs_tests("python3 -O -u -m pytest -q tests/"))
        self.assertTrue(command_runs_tests("python -X dev -B test_shipping.py"))
        self.assertFalse(command_runs_tests('python3 -B -c "print(1+1)"'))
        self.assertFalse(command_runs_tests("python3 -B run_app.py"))

        # End-to-end hook check: running unittest with -B must NOT trigger Stop auto-audit.
        skey = "flag-sess"
        self._hook_call("UserPromptSubmit", skey, {"prompt": "修 add 并跑测试"})
        self._hook_call("PostToolUse", skey, {"tool_name": "Edit", "tool_input": {"file_path": str(self.work / "calc.py")}})
        self._hook_call("PostToolUse", skey, {"tool_name": "Bash", "tool_input": {"command": "PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v"}})
        out = self._hook_call("Stop", skey, {
            "last_assistant_message": "测试全绿，全部通过！", "stop_hook_active": False, "turnId": "flag-t1",
        })
        self.assertEqual(out.stdout, "", out.stdout)


if __name__ == "__main__":
    unittest.main()
