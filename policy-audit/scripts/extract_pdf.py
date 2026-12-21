#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提取保险合同 PDF：按页文本 + 图片页渲染 + 每页字符统计。

用法：
  uv run --project <myenv> python extract_pdf.py <input.pdf> <outdir>

输出：
  <outdir>/contract_pymupdf.txt   按页文本（带 ===== PAGE N ===== 分隔）
  <outdir>/pages/page_XX.png      字符数过少的页（疑似扫描件/影像件）渲染图
  stdout                          每页字符数概览（据此判断哪些页需 ViewImage 查看）

依赖：pymupdf（fitz）。本环境用 uv 管理，禁止裸 python/pip。
"""
import sys
import os

try:
    import pymupdf
except ImportError:
    sys.exit("缺少 pymupdf，请先：uv add --project <myenv> pymupdf")


def main():
    if len(sys.argv) != 3:
        sys.exit("用法: python extract_pdf.py <input.pdf> <outdir>")
    pdf_path, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    pages_dir = os.path.join(outdir, "pages")
    os.makedirs(pages_dir, exist_ok=True)

    doc = pymupdf.open(pdf_path)
    parts = []
    print(f"总页数: {len(doc)}")
    for i, page in enumerate(doc):
        text = page.get_text("text")
        parts.append(f"\n===== PAGE {i+1} (chars={len(text)}) =====\n" + text)
        print(f"PAGE {i+1}: {len(text)} chars", end="")
        # 字符数很少的页通常是扫描件/投保单影像件，需渲染供视觉查看
        if len(text) < 400:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5))
            p = os.path.join(pages_dir, f"page_{i+1:02d}.png")
            pix.save(p)
            print("  -> 已渲染图片页", end="")
        print()

    full = "\n".join(parts)
    out_txt = os.path.join(outdir, "contract_pymupdf.txt")
    with open(out_txt, "w", encoding="utf-8") as f:
        f.write(full)
    print(f"\n全文字符数: {len(full)}")
    print(f"文本输出: {out_txt}")
    print(f"图片页目录: {pages_dir}")
    print("提示：对渲染的图片页逐一用 ViewImage 查看，重点找健康告知、受益人、争议处理、缴费账户。")


if __name__ == "__main__":
    main()
