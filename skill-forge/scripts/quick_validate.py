#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""技能定义确定性快速门禁（纯标准库，零第三方依赖）。

定位：在创建模式「阶段四 · 自动校验」与校验模式「执行指令」之前运行，
把可机械判定的检查项前置为确定性判据，阻断明显不合规的定义进入全文报告。

用法：
    python quick_validate.py <技能目录或 SKILL.md 路径> [--json]

退出码：0=通过；1=存在不合规项；2=用法或读取错误。
"""

import argparse
import json
import re
import sys
from pathlib import Path

ALLOWED_PROPERTIES = {
    "name",
    "description",
    "license",
    "allowed-tools",
    "metadata",
    "compatibility",
    "dependencies",
}
NAME_PATTERN = re.compile(r"^[a-z0-9-]+$")
MIN_NAME_LEN = 1
MAX_NAME_LEN = 64
MAX_DESC_LEN = 1024
MAX_COMPAT_LEN = 500
FRONTMATTER_MAX_LINE = 20

# 描述五要素的中文判定词（对齐本技能维度 10.2）
DESC_MARKERS = {
    "适用场景": ("适用于", "适用场景"),
    "不适用场景": ("不适用于", "不用于"),
    "触发条件": ("当用户", "触发"),
}
VAGUE_DESC_MARKERS = ("等场景", "等需求")


def _strip_inline_comment(text):
    """剥离行内 # 注释，保留引号内的 # 字符。"""
    quote = None
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and quote == '"':
            escaped = True
            continue
        if ch in ('"', "'"):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
            continue
        if ch == "#" and quote is None and (idx == 0 or text[idx - 1].isspace()):
            return text[:idx].rstrip()
    return text.rstrip()


def _parse_scalar(value):
    """解析单行标量，支持引号包裹与去转义。"""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        inner = value[1:-1]
        if value[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return value


def parse_frontmatter_subset(text):
    """纯标准库解析 YAML 前置元数据子集。

    支持：单行标量、缩进映射、行内列表、多行 '- ' 列表、行内注释。
    不支持：多行指示符、嵌套列表、锚点；遇到不支持语法抛出 ValueError。
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("文件首行不是 ---，缺少 YAML 前置元数据起始标记")
    close_idx = None
    for idx in range(1, min(len(lines), FRONTMATTER_MAX_LINE + 2)):
        if lines[idx].strip() == "---":
            close_idx = idx
            break
    if close_idx is None:
        raise ValueError("前 20 行内未找到 YAML 前置元数据闭合标记 ---")

    result = {}
    current_key = None
    current_subkey = None
    for raw in lines[1:close_idx]:
        line = _strip_inline_comment(raw)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        if "\t" in line[:indent]:
            raise ValueError("前置元数据禁止使用制表符缩进")
        content = line.strip()
        if indent == 0:
            if ":" not in content:
                raise ValueError(f"顶层键行缺少冒号：{content}")
            key, _, value = content.partition(":")
            key = key.strip()
            value = value.strip()
            current_key = key
            current_subkey = None
            if value in ("|", ">", "|-", ">-", "|+", ">+"):
                raise ValueError(f"字段 {key} 使用不支持的多行指示符 {value}")
            if value == "":
                result[key] = None
            elif value.startswith("["):
                inner = value[1:-1].strip() if value.endswith("]") else value[1:].strip()
                result[key] = [_parse_scalar(item) for item in inner.split(",") if item.strip()]
            else:
                result[key] = _parse_scalar(value)
        elif indent == 2 and current_key is not None:
            if content.startswith("- "):
                if result[current_key] is None:
                    result[current_key] = []
                if not isinstance(result[current_key], list):
                    raise ValueError(f"字段 {current_key} 既有标量又有列表项")
                result[current_key].append(_parse_scalar(content[2:]))
                continue
            if ":" not in content:
                raise ValueError(f"子键行缺少冒号：{content}")
            subkey, _, subvalue = content.partition(":")
            subkey = subkey.strip()
            subvalue = subvalue.strip()
            if result[current_key] is None:
                result[current_key] = {}
            if not isinstance(result[current_key], dict):
                raise ValueError(f"字段 {current_key} 既有标量又有子映射")
            current_subkey = subkey
            result[current_key][subkey] = _parse_scalar(subvalue) if subvalue else None
        elif indent == 4 and current_key is not None and current_subkey is not None:
            if not content.startswith("- "):
                raise ValueError(f"不支持的四级缩进：{content}")
            existing = result[current_key][current_subkey]
            if existing is None:
                result[current_key][current_subkey] = []
            if not isinstance(result[current_key][current_subkey], list):
                raise ValueError(f"字段 {current_key}.{current_subkey} 既有标量又有列表项")
            result[current_key][current_subkey].append(_parse_scalar(content[2:]))
        else:
            raise ValueError(f"不支持的缩进层级（{indent} 空格）：{content}")
    return result


def validate_text(text, dir_name=None):
    """对已解码的 Skill 定义文本执行确定性快速门禁，返回 (是否通过, 问题列表, 元数据字典)。"""
    issues = []
    if text.startswith("\ufeff"):
        issues.append("编码违规：文件含 UTF-8 BOM，须为无 BOM")
    if "\r" in text:
        issues.append("换行符违规：文件含 CRLF，须为 LF")

    try:
        frontmatter = parse_frontmatter_subset(text)
    except ValueError as exc:
        issues.append(f"前置元数据解析失败：{exc}")
        return False, issues, {}

    unexpected = sorted(set(frontmatter) - ALLOWED_PROPERTIES)
    if unexpected:
        issues.append("存在未允许的顶层键：" + "、".join(unexpected))

    name = frontmatter.get("name")
    if not isinstance(name, str) or not name.strip():
        issues.append("缺少必填字段 name 或类型非字符串")
    else:
        name = name.strip()
        if not (MIN_NAME_LEN <= len(name) <= MAX_NAME_LEN):
            issues.append(f"name 长度 {len(name)} 不在 {MIN_NAME_LEN}–{MAX_NAME_LEN} 范围内")
        if not NAME_PATTERN.match(name):
            issues.append("name 仅允许小写字母 a-z、数字 0-9 与连字符 -")
        if name.startswith("-") or name.endswith("-") or "--" in name:
            issues.append("name 不得以连字符开头/结尾，且不得含连续连字符")
        if dir_name is not None and name != dir_name:
            issues.append(f"目录型技能 name（{name}）与父目录名（{dir_name}）不一致")

    description = frontmatter.get("description")
    if not isinstance(description, str) or not description.strip():
        issues.append("缺少必填字段 description 或类型非字符串")
    else:
        description = description.strip()
        if len(description) > MAX_DESC_LEN:
            issues.append(f"description 长度 {len(description)} 超过 {MAX_DESC_LEN} 字符")
        if "<" in description or ">" in description:
            issues.append("description 不得包含尖括号 < 或 >")
        for label, markers in DESC_MARKERS.items():
            if not any(marker in description for marker in markers):
                issues.append(f"description 缺少{label}标记（{ ' / '.join(markers) }）")
        hit_vague = [marker for marker in VAGUE_DESC_MARKERS if marker in description]
        if hit_vague:
            issues.append("description 含模糊词：" + "、".join(hit_vague))

    compatibility = frontmatter.get("compatibility")
    if compatibility is not None:
        if isinstance(compatibility, str):
            if not compatibility.strip() or len(compatibility.strip()) > MAX_COMPAT_LEN:
                issues.append(f"compatibility 字符串须非空且不超过 {MAX_COMPAT_LEN} 字符")
        elif isinstance(compatibility, list):
            if not compatibility or not all(isinstance(x, str) and x.strip() for x in compatibility):
                issues.append("compatibility 列表须非空且各项为非空字符串")
        else:
            issues.append("compatibility 类型须为字符串或非空列表")

    metadata = frontmatter.get("metadata")
    if metadata is not None and not isinstance(metadata, dict):
        issues.append("metadata 须为缩进的键值对映射")

    allowed_tools = frontmatter.get("allowed-tools")
    if allowed_tools is not None:
        if isinstance(allowed_tools, str):
            if not allowed_tools.strip():
                issues.append("allowed-tools 不得为空")
        elif isinstance(allowed_tools, list):
            if not allowed_tools or not all(isinstance(x, str) and x.strip() for x in allowed_tools):
                issues.append("allowed-tools 列表须非空且各项为非空字符串")
        else:
            issues.append("allowed-tools 须为字符串或非空列表")

    license_value = frontmatter.get("license")
    if license_value is not None and (not isinstance(license_value, str) or not license_value.strip()):
        issues.append("license 须为非空字符串")

    return (len(issues) == 0), issues, frontmatter


def validate_skill(skill_path):
    """从目录或 SKILL.md 路径读取并执行确定性快速门禁。"""
    path = Path(skill_path)
    if path.is_dir():
        skill_md = path / "SKILL.md"
        dir_name = path.name
    elif path.is_file():
        skill_md = path
        dir_name = None
    else:
        return False, [f"目标路径不存在：{path}"], {}

    if not skill_md.is_file():
        return False, [f"未找到主定义文件：{skill_md}"], {}

    raw = skill_md.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return False, [f"解码失败：{exc}"], {}
    return validate_text(text, dir_name)


def main():
    parser = argparse.ArgumentParser(description="技能定义确定性快速门禁")
    parser.add_argument("skill_path", help="技能目录或 SKILL.md 文件路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    args = parser.parse_args()

    ok, issues, frontmatter = validate_skill(args.skill_path)
    if args.json:
        print(json.dumps({"ok": ok, "issues": issues, "name": frontmatter.get("name")}, ensure_ascii=False, indent=2))
    else:
        if ok:
            print("✅ 快速门禁通过")
        else:
            print(f"❌ 快速门禁未通过（{len(issues)} 项）：")
            for idx, issue in enumerate(issues, 1):
                print(f"  {idx}. {issue}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
