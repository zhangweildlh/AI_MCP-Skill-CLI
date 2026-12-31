# -*- coding: utf-8 -*-
"""发现链路一键编排（纯函数计划 + 逐步执行，fail-fast）。

把「阶段 0 至阶段 6 + 维护段」串成可一键执行的流水线：每步调用既有权威脚本，
不改动任何脚本内部逻辑；计划由 build_plan 纯函数生成并落 plan.json，可 --dry-run 预览。

步骤顺序（固定）：
  collect → lint → consistency → detect → retry → probe → refine → apply
  → sync → connectivity → coverage → append → verify → report

写操作默认全部预览：
  - apply   : 写回权威文件（--backup，默认执行，属本机文件写，可 --out 重定向）
  - sync    : 默认 --dry-run 只出预览；加 --apply-sync 才经 Web 保态写回手机端
  - append  : 默认 --dry-run 只出预览；加 --apply-append 才真正追加容器
  - verify  : 只读核验（内部会读 Web 与 MCP）

用法：
  python explore_pipeline.py --file "<权威书源.json>" --group "<目标容器分组名>" \
      --run-dir _work --dry-run
  python explore_pipeline.py --file "<权威书源.json>" --group "<目标容器分组名>" \
      --run-dir _work --steps collect,lint,detect,retry,probe,refine,apply
"""
import argparse
import json
import os
import subprocess
import sys

from common import dump_json, note

ALL_STEPS = ("collect", "lint", "consistency", "detect", "retry", "probe", "refine",
             "apply", "sync", "connectivity", "coverage", "append", "verify", "report")
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))


def _p(run_dir, name):
    return os.path.join(run_dir, name)


def build_plan(run_dir, steps=None, source_file="", sources=None, group="", opts=None):
    """纯函数：返回 [{step, script, args, out}]，按 ALL_STEPS 顺序排列。"""
    o = dict(opts or {})
    run_dir = run_dir or "_work"
    want = list(ALL_STEPS) if not steps else [s for s in ALL_STEPS if s in set(steps)]
    unknown = [s for s in (steps or []) if s not in ALL_STEPS]
    if unknown:
        raise ValueError("未知步骤: " + ",".join(unknown))
    src_json = sources or _p(run_dir, "sources.json")
    detect = _p(run_dir, "detect_result.json")
    retry = _p(run_dir, "retry_focused.json")
    candidates = _p(run_dir, "candidates.json")
    refine = _p(run_dir, "refine_result.json")
    conn = _p(run_dir, "connectivity_result.json")
    ckpt = ["--checkpoint-every", str(o.get("checkpoint_every", 20)),
            "--max-seconds", str(o.get("max_seconds", 3600))]
    plan = []
    if "collect" in want:
        a = ["--source", "json", "--file", source_file, "--out", src_json]
        if group:
            a += ["--group", group]
        plan.append({"step": "collect", "script": "collect_sources.py", "args": a, "out": src_json})
    if "lint" in want:
        out = _p(run_dir, "lint.json")
        plan.append({"step": "lint", "script": "explore_lint.py",
                     "args": ["--file", source_file or src_json, "--out", out], "out": out})
    if "consistency" in want:
        out = _p(run_dir, "web_sources.json")
        plan.append({"step": "consistency", "script": "web_consistency.py",
                     "args": ["--file", source_file, "--out", out,
                              "--json-out", _p(run_dir, "consistency.json")], "out": out})
    if "detect" in want:
        plan.append({"step": "detect", "script": "detect.py",
                     "args": ["--in", src_json, "--out", detect,
                              "--timeout", str(o.get("detect_timeout", 40))] + ckpt,
                     "out": detect})
    if "retry" in want:
        plan.append({"step": "retry", "script": "retry_focused.py",
                     "args": ["--in", detect, "--sources", src_json, "--out", retry,
                              "--max-entries", str(o.get("max_entries", 4)),
                              "--timeout", str(o.get("retry_timeout", 25)),
                              "--eval-timeout", str(o.get("eval_timeout", 45))] + ckpt,
                     "out": retry})
    if "probe" in want:
        plan.append({"step": "probe", "script": "probe_dom.py",
                     "args": ["--in", retry, "--sources", src_json, "--out", candidates,
                              "--eval-timeout", str(o.get("eval_timeout", 60))] + ckpt,
                     "out": candidates})
    if "refine" in want:
        plan.append({"step": "refine", "script": "refine.py",
                     "args": ["--in", candidates, "--sources", src_json, "--out", refine,
                              "--timeout", str(o.get("refine_timeout", 35)),
                              "--min-books", str(o.get("min_books", 1))] + ckpt,
                     "out": refine})
    if "apply" in want:
        plan.append({"step": "apply", "script": "apply_to_file.py",
                     "args": ["--file", source_file, "--retry", retry, "--refine", refine,
                              "--backup", "--out", source_file,
                              "--ledger", _p(run_dir, "apply_ledger.json")],
                     "out": _p(run_dir, "apply_ledger.json")})
    if "sync" in want:
        out = _p(run_dir, "sync_result.json" if o.get("apply_sync") else "sync_preview.json")
        a = ["--file", source_file, "--retry", retry, "--refine", refine, "--out", out]
        a += ["--only-changed"] if o.get("apply_sync") else ["--dry-run"]
        plan.append({"step": "sync", "script": "sync_via_web.py", "args": a, "out": out})
    if "connectivity" in want:
        plan.append({"step": "connectivity", "script": "url_connectivity.py",
                     "args": ["--in", src_json, "--out", conn,
                              "--workers", str(o.get("workers", 16)),
                              "--timeout", str(o.get("conn_timeout", 10))], "out": conn})
    if "coverage" in want:
        out = _p(run_dir, "container_coverage.json")
        plan.append({"step": "coverage", "script": "analyze_coverage.py",
                     "args": ["--file", source_file, "--sources", src_json,
                              "--detect", detect, "--retry", retry,
                              "--group", group, "--out", out], "out": out})
    if "append" in want:
        out = _p(run_dir, "append_result.json" if o.get("apply_append") else "append_preview.json")
        a = ["--detect", detect, "--retry", retry, "--connectivity", conn,
             "--group", group, "--batch-size", str(o.get("batch_size", 50)), "--out", out]
        a += [] if o.get("apply_append") else ["--dry-run"]
        plan.append({"step": "append", "script": "append_verified.py", "args": a, "out": out})
    if "verify" in want:
        out = _p(run_dir, "verify_dual_result.json")
        plan.append({"step": "verify", "script": "verify_dual.py",
                     "args": ["--file", source_file, "--detect", detect, "--retry", retry,
                              "--append-result", _p(run_dir, "append_result.json"),
                              "--container-group", group, "--content-check", "--out", out],
                     "out": out})
    if "report" in want:
        out = _p(run_dir, "report.json")
        a = ["--out", out, "--md", _p(run_dir, "report.md")]
        for flag, path in (("--sources", src_json), ("--detect", detect), ("--retry", retry),
                           ("--refine", refine), ("--verify", _p(run_dir, "verify_dual_result.json")),
                           ("--append", _p(run_dir, "append_result.json")),
                           ("--diagnosis", _p(run_dir, "container_diagnosis.json"))):
            if os.path.exists(path) or path in (src_json, detect, retry, refine):
                a += [flag, path]
        plan.append({"step": "report", "script": "explore_report.py", "args": a, "out": out})
    return plan


def main():
    p = argparse.ArgumentParser(description="发现链路一键编排（fail-fast）")
    p.add_argument("--file", required=True, help="权威书源 JSON")
    p.add_argument("--sources", help="已收集的 sources.json（缺省由 collect 步骤产出）")
    p.add_argument("--group", default="", help="目标容器分组名")
    p.add_argument("--run-dir", default="_work", help="中间产物目录")
    p.add_argument("--steps", default="", help="逗号分隔步骤子集；缺省全部")
    p.add_argument("--dry-run", action="store_true", help="只打印并落 plan.json，不执行")
    p.add_argument("--detect-timeout", type=int, default=40)
    p.add_argument("--retry-timeout", type=int, default=25)
    p.add_argument("--refine-timeout", type=int, default=35)
    p.add_argument("--max-entries", type=int, default=4)
    p.add_argument("--min-books", type=int, default=1)
    p.add_argument("--checkpoint-every", type=int, default=20)
    p.add_argument("--max-seconds", type=int, default=3600)
    p.add_argument("--apply-sync", action="store_true", help="sync 步骤真正写手机端（缺省 dry-run）")
    p.add_argument("--apply-append", action="store_true", help="append 步骤真正追加容器（缺省 dry-run）")
    args = p.parse_args()

    steps = [s.strip() for s in args.steps.split(",") if s.strip()] or None
    opts = {"detect_timeout": args.detect_timeout, "retry_timeout": args.retry_timeout,
            "refine_timeout": args.refine_timeout, "max_entries": args.max_entries,
            "min_books": args.min_books, "checkpoint_every": args.checkpoint_every,
            "max_seconds": args.max_seconds, "apply_sync": args.apply_sync,
            "apply_append": args.apply_append}
    plan = build_plan(args.run_dir, steps, args.file, args.sources, args.group, opts)
    if not os.path.isdir(args.run_dir):
        os.makedirs(args.run_dir, exist_ok=True)
    dump_json({"run_dir": args.run_dir, "steps": [x["step"] for x in plan], "plan": plan},
              _p(args.run_dir, "plan.json"))
    for i, entry in enumerate(plan, 1):
        note("[%02d] %-12s %s %s" % (i, entry["step"], entry["script"], " ".join(entry["args"])))
    if args.dry_run:
        note("DRY_RUN: 未执行任何步骤；计划已落 plan.json")
        return

    for i, entry in enumerate(plan, 1):
        cmd = [sys.executable, os.path.join(SCRIPTS_DIR, entry["script"])] + entry["args"]
        note("RUN[%d/%d] %s" % (i, len(plan), entry["step"]))
        code = subprocess.call(cmd, cwd=SCRIPTS_DIR)
        if code != 0:
            note("PIPELINE_STOP: %s exit=%d" % (entry["step"], code))
            sys.exit(code)
    note("PIPELINE_DONE:", ",".join(x["step"] for x in plan))


if __name__ == "__main__":
    main()
