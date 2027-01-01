#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""目录型 skill-forge 综合契约与反向注入测试（纯标准库，离线确定性）。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from diff_report import build_report  # noqa: E402
from eval_harness import analyze_discrimination, evaluate_case, selftest, split_cases  # noqa: E402
from quick_validate import validate_skill  # noqa: E402

SAMPLE_ITEMS = [
    {"id": "1.3", "dimension": 1, "status": "fail", "severity": "fatal",
     "description": "缺少必填字段 description", "suggestion": "添加 description 字段",
     "original": "name: my-skill", "revised": "name: my-skill\ndescription: [描述]"},
    {"id": "1.1", "dimension": 1, "status": "pass", "description": "首行存在 ---"},
    {"id": "2.1", "dimension": 2, "status": "na", "description": "单文件型不适用"},
]


class TestDirectoryContract(unittest.TestCase):
    def test_skill_md_passes_quick_gate(self):
        ok, issues, meta = validate_skill(SKILL_ROOT)
        self.assertTrue(ok, issues)
        self.assertEqual(meta.get("name"), "skill-forge")

    def test_references_and_skeletons_exist(self):
        for rel in (
            "references/writing-standards.md",
            "references/validation-criteria.md",
            "references/report-template.md",
            "references/examples.md",
            "references/progressive-loading.md",
            "assets/skeletons/workflow-skeleton.md",
            "assets/skeletons/task-skeleton.md",
            "assets/skeletons/reference-skeleton.md",
            "assets/skeletons/capability-skeleton.md",
        ):
            self.assertTrue((SKILL_ROOT / rel).is_file(), rel)

    def test_no_crlf_and_no_bom(self):
        for path in sorted(SKILL_ROOT.rglob("*")):
            if not path.is_file():
                continue
            raw = path.read_bytes()
            self.assertNotIn(b"\r", raw, f"CRLF 违规：{path}")
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM 违规：{path}")

    def test_plan_a_no_unconditional_full_revision(self):
        text = (SKILL_ROOT / "references" / "report-template.md").read_text(encoding="utf-8")
        self.assertIn("✅ 无需修改 Skill", text)
        self.assertIn("差异修改清单", text)
        self.assertIn("默认不写盘", text)
        self.assertIn("条件式分支", text)

    def test_all_eleven_dimensions_declared(self):
        text = (SKILL_ROOT / "references" / "validation-criteria.md").read_text(encoding="utf-8")
        for dim in range(1, 12):
            self.assertIn(f"## 维度 {dim}：", text)


class TestDiffReport(unittest.TestCase):
    def test_compliant_outputs_only_one_line(self):
        items = [{"id": "1.1", "dimension": 1, "status": "pass", "description": "合规"}]
        text, stats = build_report({"items": items})
        self.assertIn("✅ 无需修改 Skill", text)
        self.assertEqual(stats["verdict"], "✅ 校验通过")
        self.assertNotIn("以下是修正后的完整 Skill 定义", text)

    def test_failed_outputs_diff_list_without_full(self):
        text, stats = build_report({"skill_name": "my-skill", "items": SAMPLE_ITEMS})
        self.assertEqual(stats["fatal"], 1)
        self.assertEqual(stats["na"], 1)
        self.assertIn("## 差异修改清单", text)
        self.assertIn("| 1 | 1.3 | name: my-skill |", text)
        self.assertNotIn("以下是修正后的完整 Skill 定义", text)
        self.assertNotIn("⊘", text.split("## 差异修改清单")[1].split("## 问题汇总")[0])

    def test_full_revision_only_when_explicit(self):
        text, _ = build_report({"items": SAMPLE_ITEMS}, full_revision="---\nname: x\n---\n")
        self.assertIn("以下是修正后的完整 Skill 定义", text)

    def test_invalid_severity_rejected(self):
        items = [{"id": "1.3", "dimension": 1, "status": "fail", "severity": "unknown"}]
        with self.assertRaises(ValueError):
            build_report({"items": items})

    def test_cli_default_no_write_and_overwrite_guard(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "report.json"
            src.write_text(json.dumps({"items": SAMPLE_ITEMS}, ensure_ascii=False), encoding="utf-8", newline="\n")
            dest = root / "out.md"
            cmd = [sys.executable, str(SCRIPT_DIR / "diff_report.py"), str(src), "--output", str(dest)]
            first = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0)
            self.assertTrue(dest.is_file())
            second = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(second.returncode, 1)
            self.assertIn("覆盖前检测", second.stderr)
            third = subprocess.run(cmd + ["--confirm-overwrite"], capture_output=True, text=True)
            self.assertEqual(third.returncode, 0)


class TestEvalHarness(unittest.TestCase):
    def test_selftest_passes(self):
        self.assertEqual(selftest(), 0)

    def test_dual_run_and_evidence(self):
        from eval_harness import VALID_SAMPLE
        case = {"id": "c1", "split": "holdout", "content": VALID_SAMPLE, "expected": "pass"}
        with_skill = evaluate_case(case, "with_skill")
        baseline = evaluate_case(case, "baseline")
        self.assertTrue(with_skill["correct"])
        self.assertTrue(baseline["correct"])
        self.assertTrue(with_skill["evidence"])
        self.assertTrue(baseline["evidence"])

    def test_split_is_deterministic(self):
        cases = [{"id": f"c{i}", "content": "", "expected": "fail"} for i in range(10)]
        train1, hold1 = split_cases(cases, 0.7)
        train2, hold2 = split_cases(cases, 0.7)
        self.assertEqual([c["id"] for c in train1], [c["id"] for c in train2])
        self.assertEqual([c["id"] for c in hold1], [c["id"] for c in hold2])
        self.assertEqual(len(train1), 7)

    def test_discrimination_detects_constant_criterion(self):
        results = [
            {"mode": "with_skill", "evidence": ["恒真判据：永远通过"]},
            {"mode": "with_skill", "evidence": ["恒真判据：永远通过"]},
        ]
        weak = analyze_discrimination(results)
        self.assertEqual(len(weak), 1)
        self.assertEqual(weak[0]["criterion"], "恒真判据")


if __name__ == "__main__":
    unittest.main(verbosity=2)
