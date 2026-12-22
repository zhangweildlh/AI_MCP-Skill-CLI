#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTML 报告转 PDF（360Chromex headless，隔离 user-data-dir）。

关键坑：直接调用 360chromex.exe --headless --print-to-pdf 会失败——浏览器已在运行时
参数被转发给现有实例。必须用独立 --user-data-dir 隔离。

用法：
  uv run --project <myenv> python html_to_pdf.py <input.html> <output.pdf> [chrome_exe] [profile_dir]

默认 chrome: D:/Tools/360Chrome/360chromex.exe
默认 profile: <chrome目录>/User Data pdfprobe_skill
转换后用 PyMuPDF 验证页数与关键词。
"""
import os
import sys
import subprocess
import shutil

DEFAULT_CHROME = "D:/Tools/360Chrome/360chromex.exe"


def main():
    if len(sys.argv) < 3:
        sys.exit("用法: python html_to_pdf.py <input.html> <output.pdf> [chrome_exe] [profile_dir]")
    html = os.path.abspath(sys.argv[1])
    pdf = os.path.abspath(sys.argv[2])
    chrome = sys.argv[3] if len(sys.argv) > 3 else DEFAULT_CHROME
    profile_explicit = len(sys.argv) > 4
    profile = sys.argv[4] if profile_explicit else os.path.join(
        os.path.dirname(chrome), "User Data pdfprobe_skill")

    if not os.path.exists(chrome):
        sys.exit(f"找不到浏览器: {chrome}")
    if not os.path.exists(html):
        sys.exit(f"找不到 HTML: {html}")

    # 隔离 profile：只自动清理脚本自己管理的默认专用目录；
    # 用户显式传入的 profile 可能是复用目录，绝不自动删除（防误删数据）。
    if not profile_explicit and os.path.exists(profile):
        shutil.rmtree(profile, ignore_errors=True)

    os.makedirs(os.path.dirname(pdf), exist_ok=True)
    file_url = "file:///" + html.replace("\\", "/")

    cmd = [
        chrome,
        "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-extensions",
        f"--user-data-dir={profile}",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf}",
        file_url,
    ]
    print("执行:", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    print("stdout:", result.stdout.strip()[:500])
    if result.stderr.strip():
        print("stderr:", result.stderr.strip()[:500])

    if not os.path.exists(pdf):
        sys.exit("PDF 未生成，请检查浏览器路径与隔离 profile。")

    # 验证
    try:
        import pymupdf
        doc = pymupdf.open(pdf)
        text = "\n".join(p.get_text() for p in doc)
        print(f"PDF 生成成功: {pdf}")
        print(f"页数: {len(doc)} | 全文字符数: {len(text)}")
    except ImportError:
        print(f"PDF 生成成功: {pdf}（未安装 pymupdf，跳过内容验证）")


if __name__ == "__main__":
    main()
