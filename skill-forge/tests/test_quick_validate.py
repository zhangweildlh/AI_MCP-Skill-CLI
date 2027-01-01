#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""快速门禁回归与反向注入测试（纯标准库，零第三方依赖）。

反向测试纪律：每个判据须注入其要抓的单一缺陷，确认如期报错；
正常样本须确认零报错，防止判据过宽导致假阳性。
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from quick_validate import validate_skill  # noqa: E402

VALID_MD = """---
name: demo-skill
description: 执行示例任务。关键词：示例、任务。当用户需要执行示例任务时触发。适用于演示场景。不适用于生产环境。
license: MIT
metadata:
  version: "1.0.0"
compatibility: 面向支持 Agent Skills 标准的客户端
allowed-tools: Read Write
---

# 示例技能

## 执行指令

1. 读取输入
2. 输出结果
"""


class QuickValidateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def make_dir_skill(self, text=VALID_MD, dir_name="demo-skill"):
        skill_dir = self.root / dir_name
        skill_dir.mkdir(exist_ok=True)
        (skill_dir / "SKILL.md").write_bytes(text.encode("utf-8"))
        return skill_dir

    def assert_rejects(self, text, keyword, dir_name="demo-skill"):
        ok, issues, _ = validate_skill(self.make_dir_skill(text, dir_name))
        self.assertFalse(ok, "注入缺陷未被拦截")
        self.assertTrue(any(keyword in item for item in issues), f"缺少预期判据 {keyword}：{issues}")

    def test_valid_directory_skill(self):
        ok, issues, meta = validate_skill(self.make_dir_skill())
        self.assertTrue(ok, issues)
        self.assertEqual(meta["name"], "demo-skill")

    def test_valid_single_file_skill(self):
        single = self.root / "Skill-自定义文件名.md"
        single.write_bytes(VALID_MD.encode("utf-8"))
        ok, issues, _ = validate_skill(single)
        self.assertTrue(ok, issues)

    def test_injection_illegal_name(self):
        self.assert_rejects(VALID_MD.replace("name: demo-skill", "name: Demo_Skill"), "name 仅允许")

    def test_injection_missing_description(self):
        self.assert_rejects(VALID_MD.replace("description: ", "# description: "), "缺少必填字段 description")

    def test_injection_unknown_top_key(self):
        self.assert_rejects(VALID_MD.replace("license: MIT", "unknown_key: value\nlicense: MIT"), "未允许的顶层键")

    def test_injection_angle_brackets_in_description(self):
        self.assert_rejects(VALID_MD.replace("执行示例任务", "<执行示例任务>"), "尖括号")

    def test_injection_description_multiline_indicator(self):
        self.assert_rejects(VALID_MD.replace("description: 执行", "description: |\n  description: 执行"), "多行指示符")

    def test_injection_missing_negative_scene(self):
        self.assert_rejects(VALID_MD.replace("不适用于生产环境。", ""), "不适用场景")

    def test_injection_directory_name_mismatch(self):
        ok, issues, _ = validate_skill(self.make_dir_skill(dir_name="another-name"))
        self.assertFalse(ok)
        self.assertTrue(any("父目录名" in item for item in issues), issues)

    def test_injection_crlf(self):
        text = VALID_MD.replace("\n", "\r\n")
        ok, issues, _ = validate_skill(self.make_dir_skill(text))
        self.assertFalse(ok)
        self.assertTrue(any("CRLF" in item for item in issues), issues)

    def test_injection_bom(self):
        single = self.root / "Skill-bom.md"
        single.write_bytes(b"\xef\xbb\xbf" + VALID_MD.encode("utf-8"))
        ok, issues, _ = validate_skill(single)
        self.assertFalse(ok)
        self.assertTrue(any("BOM" in item for item in issues), issues)

    def test_injection_empty_allowed_tools(self):
        self.assert_rejects(VALID_MD.replace("allowed-tools: Read Write", "allowed-tools: ''"), "allowed-tools 不得为空")

    def test_injection_metadata_not_mapping(self):
        self.assert_rejects(VALID_MD.replace('  version: "1.0.0"', "  - version"), "metadata 须为缩进的键值对映射")

    def test_inline_comment_preserved_in_quotes(self):
        text = VALID_MD.replace("license: MIT", 'license: "MIT # 注释"')
        ok, issues, meta = validate_skill(self.make_dir_skill(text))
        self.assertTrue(ok, issues)
        self.assertEqual(meta["license"], "MIT # 注释")


if __name__ == "__main__":
    unittest.main(verbosity=2)
