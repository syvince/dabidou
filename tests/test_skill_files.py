#!/usr/bin/env python3
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_FILES = {
    "dabi-dou": ROOT / "SKILL.md",
    "big-slap": ROOT / "big-slap" / "SKILL.md",
    "little-red-flower": ROOT / "little-red-flower" / "SKILL.md",
}


def parse_frontmatter(text: str):
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise AssertionError("missing YAML frontmatter block")
    raw, body = m.group(1), m.group(2)
    data = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        if line.startswith((" ", "\t")):
            raise AssertionError(f"indented frontmatter line not supported by ZCode: {line!r}")
        if ":" not in line:
            raise AssertionError(f"invalid frontmatter line: {line!r}")
        k, v = line.split(":", 1)
        data[k.strip()] = v.strip().strip('"').strip("'")
    return data, body


class SkillFilesTest(unittest.TestCase):
    def test_frontmatter_compatible_with_zcode_and_claude(self):
        for expected_name, path in SKILL_FILES.items():
            with self.subTest(skill=expected_name):
                text = path.read_text(encoding="utf-8")
                fm, body = parse_frontmatter(text)
                self.assertLessEqual(set(fm), {"name", "description"})
                self.assertEqual(fm["name"], expected_name)
                self.assertRegex(fm["name"], r"^[a-z0-9][a-z0-9-]{0,63}$")
                desc = fm["description"]
                # ZCode truncates description around ~250 chars in skill listings and drops >1024.
                self.assertGreaterEqual(len(desc), 40)
                self.assertLessEqual(len(desc), 240, f"description too long for 250-char listing preview: {len(desc)}")
                self.assertLess(len(desc), 1024)
                self.assertTrue(body.strip())
                self.assertLess(len(text.splitlines()), 500)

    def test_referenced_files_exist(self):
        self.assertTrue((ROOT / "scripts" / "ledger.py").is_file())
        self.assertTrue((ROOT / "scripts" / "install.py").is_file())
        self.assertTrue((ROOT / "references" / "rubric.md").is_file())
        self.assertTrue((ROOT / "assets" / "banner.txt").is_file())

    def test_banner_is_big_palm_and_red_flower_pure_ascii(self):
        banner = (ROOT / "assets" / "banner.txt").read_text(encoding="utf-8")
        lines = banner.splitlines()
        self.assertGreaterEqual(len(lines), 30)
        self.assertTrue(all(ord(ch) < 128 for ch in banner), "ASCII banner must stay pure ASCII")
        self.assertLessEqual(max(len(line) for line in lines), 80)
        self.assertIn("BIG PALM", banner)
        self.assertIn("SMACK!", banner)
        self.assertIn("RED FLOWER", banner)
        left_half = "\n".join(line[:38] for line in lines)
        right_half = "\n".join(line[50:] for line in lines)
        self.assertGreater(left_half.count("|   |"), 12, "expected four distinct finger columns in palm")
        self.assertIn("@", right_half, "flower center missing")
        self.assertGreater(right_half.count("*"), 40, "flower petals missing")
        self.assertNotIn("Paw enforcement", banner)

    def test_readme_structure_and_banner(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        banner = (ROOT / "assets" / "banner.txt").read_text(encoding="utf-8").strip("\n")
        self.assertIn(banner, readme, "README top ASCII banner must match assets/banner.txt")
        for heading in ("## Install", "## Usage"):
            self.assertIn(heading, readme)
        self.assertNotIn("## License", readme)
        self.assertIn("## Onboarding:", readme)
        self.assertIn("big-slap", readme)
        self.assertIn("little-red-flower", readme)
        # Top art block appears near the top of README before Install, replacing the cat.
        self.assertLess(readme.index("RED FLOWER"), readme.index("## Install"))

    def test_clean_source_metadata_and_no_legacy_files(self):
        self.assertFalse((ROOT / ("LIC" + "ENSE")).exists())
        frag_terms = ["M" + "IT", "LIC" + "ENSE"]
        compound = ["angry" + "-neko", "adit" + "-prawira", "Adi" + "tya", "Pra" + "wira"]
        for p in ROOT.rglob("*"):
            if not p.is_file() or ".git" in p.parts or "__pycache__" in p.parts or "runs" in p.parts:
                continue
            if p.suffix.lower() not in (".md", ".py", ".txt"):
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            with self.subTest(file=str(p.relative_to(ROOT))):
                for term in frag_terms:
                    self.assertIsNone(re.search(r"\b" + term + r"\b", txt))
                for term in compound:
                    self.assertNotIn(term, txt)

    def test_eval_assets_and_scripts_compile(self):
        import json
        import py_compile

        cases = json.loads((ROOT / "tests" / "eval_prompts.json").read_text(encoding="utf-8"))
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(cases), 18)
        for c in cases:
            self.assertTrue(c["prompt"].strip())
            self.assertIn("expect", c)
        for rel in ("scripts/ledger.py", "scripts/install.py", "tests/run_model_evals.py"):
            py_compile.compile(str(ROOT / rel), doraise=True)

    def test_eval_report_present_with_final_pass(self):
        report = (ROOT / "tests" / "EVAL_REPORT.md").read_text(encoding="utf-8")
        self.assertIn("18 / 18", report)
        self.assertIn("EVAL REPORT", report)

    def test_candy_and_brain_safety_philosophy_consistent(self):
        for rel in ("SKILL.md", "big-slap/SKILL.md", "references/rubric.md", "README.md"):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            with self.subTest(file=rel):
                self.assertIn("懵逼不伤脑", txt)
                self.assertIn("糖", txt)
        root_skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        slap_skill = (ROOT / "big-slap/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("四段式", root_skill)
        self.assertIn("🍬", slap_skill)
        self.assertIn("快准狠", slap_skill)
        self.assertIn("糖不", slap_skill)

    def test_colloquial_triggers_front_loaded_in_descriptions(self):
        for rel in ("SKILL.md", "big-slap/SKILL.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            _, desc = [l for l in text.splitlines() if l.startswith("description: ")][0].split(":", 1)
            desc = desc.strip()
            self.assertIn("掌嘴", desc)
            self.assertIn("欠抽", desc)
            self.assertIn("斜杠", desc)
            self.assertLess(len(desc), 240)
        root_txt = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("口语自然触发", root_txt)
        self.assertIn("夹带", root_txt)

    def test_reflection_and_bounded_initiative_present(self):
        for rel in ("SKILL.md", "big-slap/SKILL.md", "references/rubric.md", "README.md"):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            with self.subTest(file=rel):
                self.assertIn("自省", txt)
                self.assertIn("主动完善", txt)
                self.assertIn("加戏", txt)
        slap_txt = (ROOT / "big-slap/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("AskUserQuestion", slap_txt)

    def test_session_isolation_default_documented_consistently(self):
        for rel in ("SKILL.md", "big-slap/SKILL.md", "little-red-flower/SKILL.md", "references/rubric.md", "README.md"):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            with self.subTest(file=rel):
                self.assertNotIn("默认全局共享", txt)
                self.assertNotIn("默认一本全局总账", txt)
                self.assertIn("session:<session_id>", txt)
        scope_src = (ROOT / "scripts" / "ledger_core" / "scope.py").read_text(encoding="utf-8")
        self.assertIn('f"session:{sk}"', scope_src)
        prep_start = scope_src.index("def prepare_scope_state(")
        prep_end = scope_src.index("return normalize_project", prep_start)
        self.assertNotIn("merge_project_states", scope_src[prep_start:prep_end])
        # Modularization size bounds: entry is thin wrapper, each core module cohesive.
        entry_lines = (ROOT / "scripts" / "ledger.py").read_text(encoding="utf-8").splitlines()
        self.assertLess(len(entry_lines), 200, f"ledger.py entry should stay thin, got {len(entry_lines)} lines")
        for mf in (ROOT / "scripts" / "ledger_core").glob("*.py"):
            self.assertLess(len(mf.read_text(encoding="utf-8").splitlines()), 650, f"{mf.name} too large")


if __name__ == "__main__":
    unittest.main()
