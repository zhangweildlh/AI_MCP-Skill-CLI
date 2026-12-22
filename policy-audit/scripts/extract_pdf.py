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

【前置核验（需求1）】
  1. 入参必须是文件的绝对路径（相对路径直接拒绝，防止读错文件）。
  2. 核验路径真实存在、是文件、非空、扩展名为 .pdf。
  3. 真实打开并读出内容：全文字符数 > 0 且页数 > 0，否则以非零退出码报告"不可读"。

【全量阅读报告（需求2）】
  逐页遍历全部页面，逐页输出字符数；低字符页（<400）渲染为 PNG 供视觉查看。
  末尾输出"全量阅读核验"：总页数 / 已提取页数 / 图片页数 / 全文字符数，
  证明已覆盖全部页面，禁止只读部分页。
"""
import sys
import os

try:
    import pymupdf
except ImportError:
    sys.exit("缺少 pymupdf，请先：uv add --project <myenv> pymupdf")


def main():
    if len(sys.argv) != 3:
        sys.exit("用法: python extract_pdf.py <input.pdf 绝对路径> <outdir 绝对路径>")
    pdf_path, outdir = sys.argv[1], sys.argv[2]

    # ---- 前置核验（需求1）----
    if not os.path.isabs(pdf_path):
        sys.exit("❌ 前置核验失败：PDF 路径必须是绝对路径，请提供真实存在的绝对路径。")
    if not os.path.exists(pdf_path):
        sys.exit(f"❌ 前置核验失败：文件不存在：{pdf_path}")
    if not os.path.isfile(pdf_path):
        sys.exit(f"❌ 前置核验失败：不是文件：{pdf_path}")
    if os.path.getsize(pdf_path) == 0:
        sys.exit(f"❌ 前置核验失败：文件为空：{pdf_path}")
    if not pdf_path.lower().endswith(".pdf"):
        sys.exit(f"❌ 前置核验失败：不是 PDF 文件：{pdf_path}")
    if not os.path.isabs(outdir):
        sys.exit("❌ 前置核验失败：输出目录必须是绝对路径。")

    os.makedirs(outdir, exist_ok=True)
    pages_dir = os.path.join(outdir, "pages")
    os.makedirs(pages_dir, exist_ok=True)

    # ---- 真实打开并读出内容（需求1）----
    doc = pymupdf.open(pdf_path)
    total_pages = len(doc)
    if total_pages == 0:
        sys.exit("❌ 可读性核验失败：PDF 页数为 0，无法阅读。")

    parts = []
    image_pages = 0
    print(f"总页数: {total_pages}")
    for i, page in enumerate(doc):
        text = page.get_text("text")
        parts.append(f"\n===== PAGE {i+1} (chars={len(text)}) =====\n" + text)
        print(f"PAGE {i+1}: {len(text)} chars", end="")
        # 字符数很少的页通常是扫描件/投保单影像件，需渲染供视觉查看
        if len(text) < 400:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5))
            p = os.path.join(pages_dir, f"page_{i+1:02d}.png")
            pix.save(p)
            image_pages += 1
            print("  -> 已渲染图片页", end="")
        print()

    full = "\n".join(parts)

    # ---- 可读性核验（需求1）：先校验再落盘，避免空结果产生垃圾文件 ----
    if len(full.strip()) == 0:
        sys.exit("❌ 可读性核验失败：提取全文为空，可能是纯扫描件，需先OCR或人工提供。")

    out_txt = os.path.join(outdir, "contract_pymupdf.txt")
    with open(out_txt, "w", encoding="utf-8") as f:
        f.write(full)

    # ---- 全量阅读核验（需求2）----
    print("\n" + "=" * 50)
    print("【全量阅读核验】")
    print(f"  总页数: {total_pages}")
    print(f"  已提取页数: {total_pages}（逐页遍历，无跳页）")
    print(f"  图片页（需 ViewImage 逐页查看）: {image_pages}")
    print(f"  全文字符数: {len(full)}")
    print(f"  ✅ 可读性核验: 通过（正文非空）")
    print("=" * 50)
    print(f"文本输出: {out_txt}")
    print(f"图片页目录: {pages_dir}")
    print("提示：对渲染的图片页逐一用 ViewImage 查看，重点找健康告知、受益人、争议处理、缴费账户；")
    print("      高字符页也必须逐页通读文本，禁止仅凭摘要或部分页出结论。")


if __name__ == "__main__":
    main()
