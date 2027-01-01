# -*- coding: utf-8 -*-
"""六步闭环编排器：一条命令按序调度 probe → prefilter → check → diagnose → fix → writeback → report。

设计：
- 纯编排，不复制任何业务逻辑；每步仍调用对应 doctor_*.py，产物落同一 run 目录；
- build_plan() 为纯函数，可被 selftest.py 回归（不执行任何子进程）；
- 参数按各脚本 argparse 真实支持的开关逐项透传，不广播未知参数；
- 任一步非零退出即停止并回显该步命令（默认 fail-fast）。

用法：
  python doctor_pipeline.py --run-dir run/20261231 --from-web
  python doctor_pipeline.py --run-dir run/20261231 --sources sources.json --steps prefilter,check,diagnose,fix,report
  python doctor_pipeline.py --run-dir run/x --from-web --dry-run
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ALL_STEPS = ("probe", "prefilter", "check", "diagnose", "fix", "writeback", "report")
SECRET_FLAGS = ("--mcp-token",)  # 不得在 stdout 或 plan.json 中落明文
REDACTED = "<redacted>"


def redact_args(args):
    """脱敏命令行参数中的凭据值，供日志与 plan.json 使用（不改动执行用参数）。"""
    out, hide = [], False
    for a in args or []:
        if hide:
            out.append(REDACTED)
            hide = False
            continue
        out.append(a)
        if a in SECRET_FLAGS:
            hide = True
    return out


def build_plan(run_dir, steps, sources="", from_web=False, opts=None):
    """返回 [{"step","script","args","out"}] 的执行计划（纯函数，不触盘不触网）。

    参数透传边界（与各脚本 argparse 对齐）：
      probe:     --config --mcp-url --mcp-token --web-url
      prefilter: --config --web-url
      check:     --config --mcp-url --mcp-token --keyword --batch-size
      diagnose:  --config --mcp-url --mcp-token --keyword --limit
      fix:       --config --mcp-url --mcp-token --web-url --keyword --max-rounds ...
      writeback: --config --web-url --baseline --delete-failed --apply
      report:    （无外部参数）
    """
    o = dict(opts or {})

    def _abs(path):
        return os.path.abspath(path) if path and not os.path.isabs(path) else path

    sources = _abs(sources)
    for _k in ("config", "baseline", "browser_evidence", "audit_dir", "golden"):
        if o.get(_k):
            o[_k] = _abs(o[_k])
    rd = os.path.abspath(run_dir)

    def p(name):
        return os.path.join(rd, name)

    def pick(mapping):
        out = []
        for key, flag in mapping:
            v = o.get(key)
            if v not in (None, "", False):
                out += [flag, str(v)]
        return out

    cfg = pick([("config", "--config")])
    mcp = pick([("mcp_url", "--mcp-url"), ("mcp_token", "--mcp-token")])
    web = pick([("web_url", "--web-url")])
    kw = pick([("keyword", "--keyword")])
    be = pick([("backend", "--backend"), ("audit_dir", "--audit-dir")])
    plan = []
    for st in steps:
        if st == "probe":
            args, out = cfg + mcp + web, ""
        elif st == "prefilter":
            args = (["--from-web"] if from_web and not sources else ["--in", sources]) \
                + ["--out", p("prefilter.json"), "--lint-out", p("lint.json")] + cfg + web
            out = p("prefilter.json")
        elif st == "check":
            args = ["--in", p("prefilter.json"), "--lint-in", p("lint.json"),
                    "--out", p("check_result.json")] + cfg + mcp + kw + be
            if sources:
                args += ["--sources", sources]
            if o.get("batch_size"):
                args += ["--batch-size", str(o["batch_size"])]
            if o.get("workers"):
                args += ["--workers", str(o["workers"])]
            out = p("check_result.json")
        elif st == "diagnose":
            args = ["--in", p("check_result.json"), "--out", p("diagnose.json")] + cfg + mcp + kw + be
            if o.get("diagnose_limit"):
                args += ["--limit", str(o["diagnose_limit"])]
            if o.get("include_discover_failed") and sources and not from_web:
                args += ["--include-discover-failed", "--sources", sources]
            elif sources:
                args += ["--sources", sources]
            if o.get("golden"):
                args += ["--golden", o["golden"]]
            out = p("diagnose.json")
        elif st == "fix":
            src_args = ["--from-web"] if from_web else ["--sources", sources]
            args = ["--in", p("diagnose.json")] + src_args + ["--out", p("fix_result.json")] + cfg + mcp + web + kw
            if o.get("max_rounds"):
                args += ["--max-rounds", str(o["max_rounds"])]
            if o.get("fix_explore"):
                args += ["--fix-explore"]
            if o.get("only_rules"):
                args += ["--only-rules", o["only_rules"]]
            if o.get("browser_evidence"):
                args += ["--browser-evidence", o["browser_evidence"]]
            if o.get("fix_dry_run"):
                args += ["--dry-run"]
            out = p("fix_result.json")
        elif st == "writeback":
            args = ["--fix", p("fix_result.json"), "--check", p("check_result.json"),
                    "--out", p("writeback.json")] + cfg + web
            if o.get("baseline"):
                args += ["--baseline", o["baseline"]]
            if o.get("delete_failed"):
                args += ["--delete-failed"]
                if o.get("apply"):
                    args += ["--apply"]
            out = p("writeback.json")
        elif st == "report":
            args = ["--prefilter", p("prefilter.json"), "--check", p("check_result.json"),
                    "--diagnose", p("diagnose.json"), "--fix", p("fix_result.json"),
                    "--out", p("report.json"), "--md", p("report.md")]
            if o.get("browser_evidence"):
                args += ["--browser-evidence", o["browser_evidence"]]
            out = p("report.json")
        else:
            raise ValueError("未知步骤: %s" % st)
        plan.append({"step": st, "script": "doctor_%s.py" % st, "args": args, "out": out})
    return plan


def main():
    p = argparse.ArgumentParser(description="六步闭环一键编排")
    p.add_argument("--run-dir", required=True, help="本次运行的产物目录（自动创建）")
    p.add_argument("--steps", default="all", help="逗号分隔的步骤；all 表示全部七步")
    p.add_argument("--sources", default="", help="本地书源集合 JSON 路径（与 --from-web 二选一）")
    p.add_argument("--from-web", action="store_true", help="书源集合从手机端 Web 全量读取")
    p.add_argument("--config", default=None)
    p.add_argument("--keyword", default=None)
    p.add_argument("--mcp-url", default=None)
    p.add_argument("--mcp-token", default=None)
    p.add_argument("--web-url", default=None)
    p.add_argument("--batch-size", type=int, default=None)
    p.add_argument("--max-rounds", type=int, default=None)
    p.add_argument("--diagnose-limit", type=int, default=None)
    p.add_argument("--baseline", default="", help="批检前书源快照 JSON（回写时恢复用户态并对照）")
    p.add_argument("--fix-explore", action="store_true")
    p.add_argument("--only-rules", default="")
    p.add_argument("--include-discover-failed", action="store_true",
                   help="诊断阶段显式附加「仅发现失效但四链路正常」的有效源（需 --sources）")
    p.add_argument("--browser-evidence", default="",
                   help="浏览器取证产物 JSON（browser_evidence.json；透传 fix 与 report）")
    p.add_argument("--fix-dry-run", action="store_true")
    p.add_argument("--backend", default="", choices=("", "auto", "local", "mcp"),
                   help="check/diagnose 后端（透传 --backend；默认不传由脚本取 auto）")
    p.add_argument("--audit-dir", default="", help="方案 A 审计产物目录（透传 check/diagnose）")
    p.add_argument("--workers", type=int, default=None, help="本地逐源并发数（透传 check）")
    p.add_argument("--golden", default="", help="一致率黄金样本 JSON（透传 diagnose）")
    p.add_argument("--delete-failed", action="store_true", help="写回阶段允许产出/执行删除失效源（仍受 --apply 门控）")
    p.add_argument("--apply", action="store_true", help="与 --delete-failed 同时给出才真正执行删除")
    p.add_argument("--dry-run", action="store_true", help="只打印执行计划，不实际运行")
    args = p.parse_args()

    steps = ALL_STEPS if args.steps.strip() == "all" else tuple(
        s.strip() for s in args.steps.split(",") if s.strip())
    if not args.sources and not args.from_web and any(s in steps for s in ("prefilter", "fix")):
        raise SystemExit("需指定 --sources <书源.json> 或 --from-web")
    opts = {k: getattr(args, k) for k in (
        "config", "keyword", "mcp_url", "mcp_token", "web_url", "batch_size", "max_rounds",
        "diagnose_limit", "baseline", "only_rules", "browser_evidence",
        "backend", "audit_dir", "workers", "golden") if getattr(args, k)}
    opts.update({"fix_explore": args.fix_explore, "fix_dry_run": args.fix_dry_run,
                 "delete_failed": args.delete_failed, "apply": args.apply,
                 "include_discover_failed": args.include_discover_failed})
    plan = build_plan(args.run_dir, steps, args.sources, args.from_web, opts)
    os.makedirs(args.run_dir, exist_ok=True)
    safe_plan = [dict(x, args=redact_args(x["args"])) for x in plan]
    with open(os.path.join(args.run_dir, "plan.json"), "w", encoding="utf-8") as f:
        json.dump({"run_dir": os.path.abspath(args.run_dir), "steps": list(steps),
                   "from_web": bool(args.from_web), "plan": safe_plan}, f, ensure_ascii=False, indent=1)
    if args.dry_run:
        print(json.dumps(safe_plan, ensure_ascii=False, indent=1))
        return 0
    for i, item in enumerate(plan, 1):
        script = os.path.join(HERE, item["script"])
        cmd = [sys.executable, script] + item["args"]
        safe_cmd = [sys.executable, script] + redact_args(item["args"])
        print("\n>>> [%d/%d] %s: %s" % (i, len(plan), item["step"], " ".join(safe_cmd)), flush=True)
        rc = subprocess.call(cmd, cwd=HERE)
        if rc != 0:
            print("PIPELINE_STOP step=%s exit=%d" % (item["step"], rc), flush=True)
            return rc
    print("PIPELINE_DONE steps=%d run_dir=%s" % (len(plan), os.path.abspath(args.run_dir)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
