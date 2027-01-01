# -*- coding: utf-8 -*-
"""附属脚本：本地产出可导入的 Legado 书源 JSON（不经 MCP/Web 回写手机端）。

依据口径：最终交付物改为本地标准 JSON（由用户在手机端手动导入/覆盖），
把 fix_result.json 中「真机复验通过」的补丁应用到 baseline 副本上导出：
  legado_fixed_sources.json              仅含修补源（增量覆盖用）
  legado_sources_hit_<tag>_patched.json  命中集合完整副本（含修补，给 --hit 时产出）
  legado_sources_full_patched.json       全量书源副本（含修补，主键去重）
  fix_manifest.json / fix_manifest.md    补丁明细与原值→新值证据
  export_validate.json                   导出校验（必填字段/重复主键）

用法：
  python ops_export_local.py --baseline baseline.json --fix fix_result.json --out-dir run/ \
      [--hit hit_sources.json --tag 1635]
"""
import argparse
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import set_path  # noqa: E402

REQUIRED_TOP = ("bookSourceUrl", "bookSourceName", "bookSourceType")


def get_path(obj, path):
    node = obj
    for k in str(path).split("."):
        if isinstance(node, dict) and k in node:
            node = node[k]
        else:
            return None
    return node


def validate_sources(arr, label):
    """校验导出的书源数组：必填字段与主键唯一。返回 {count, errors, error_count}。"""
    errs = []
    urls = Counter()
    for s in arr or []:
        if not isinstance(s, dict):
            errs.append("非对象条目")
            continue
        u = str(s.get("bookSourceUrl") or "").strip()
        urls[u] += 1
        if not u:
            errs.append("缺 bookSourceUrl: %s" % str(s.get("bookSourceName"))[:40])
        for k in REQUIRED_TOP:
            if k not in s or s.get(k) in (None, ""):
                errs.append("缺字段 %s: %s" % (k, u or s.get("bookSourceName")))
    dup = [u for u, c in urls.items() if c > 1]
    if dup:
        errs.append("重复 bookSourceUrl %d 个" % len(dup))
    return {"label": label, "count": len(arr or []), "error_count": len(errs),
            "errors": errs[:50]}


def _rank(src):
    """去重排序键（与 doctor_prefilter 一致）：启用 > 注释全 > 分组多 > 更新新。"""
    t = src.get("lastUpdateTime")
    tk = (1, float(t), "") if isinstance(t, (int, float)) and not isinstance(t, bool) else (0, 0.0, str(t or ""))
    return (bool(src.get("enabled")), len(str(src.get("bookSourceComment") or "")),
            len(str(src.get("bookSourceGroup") or "").split(",")), tk)


def build_export(base_list, fixed, hit_urls=None):
    """纯函数：在基线副本上应用补丁，返回 {fixed_list, hit_list, full_list, manifest}。"""
    base_map = {}
    for s in base_list:
        u = str(s.get("bookSourceUrl") or "").strip()
        if u:
            base_map[u] = s
    patched, manifest = {}, []
    for u, rec in (fixed or {}).items():
        src = base_map.get(u)
        if src is None:
            continue
        new_src = json.loads(json.dumps(src))
        applied = []
        for path, value in (rec.get("patches") or {}).items():
            applied.append({"path": path, "old": get_path(new_src, path),
                            "new": value, "applied": bool(set_path(new_src, path, value))})
        patched[u] = new_src
        manifest.append({"bookSourceName": src.get("bookSourceName"), "bookSourceUrl": u,
                         "rule": rec.get("rule"), "patches": applied,
                         "verify": rec.get("verify"),
                         "evidence": "真机 debug_source 四链路复验通过（verify_strict）"})

    def _build(include=None, dedup=False):
        out, seen = [], {}
        for s in base_list:
            u = str(s.get("bookSourceUrl") or "").strip()
            if include is not None and u not in include:
                continue
            cur = patched.get(u, s)
            if dedup:
                if u in seen:
                    if _rank(cur) > _rank(out[seen[u]]):
                        out[seen[u]] = cur
                    continue
                seen[u] = len(out)
            out.append(cur)
        return out

    fixed_list = [patched[u] for u in patched if u in base_map]
    hit_list = _build(set(hit_urls)) if hit_urls is not None else None
    full_list = _build(None, dedup=True)
    return {"fixed_list": fixed_list, "hit_list": hit_list, "full_list": full_list,
            "manifest": manifest}


def _manifest_md(manifest, fixed, fixed_count, hit_count, full_count, tag):
    L = ["# 本地补丁清单（真机复验通过）", "",
         "| # | 书源 | URL | 规则 | 变更字段 | 原值→新值 | 复验证据 |",
         "|---:|---|---|---|---|---|---|"]
    for i, m in enumerate(manifest, 1):
        for p in m["patches"]:
            L.append("| %d | %s | %s | %s | %s | %s → %s | 书籍数 %s / 章节数 %s |" % (
                i, m.get("bookSourceName"), m.get("bookSourceUrl"), m.get("rule"), p["path"],
                str(p["old"])[:80], str(p["new"])[:80],
                (m.get("verify") or {}).get("book_count"), (m.get("verify") or {}).get("chapter_count")))
    L += ["", "## 未修复失效源（真机复验未通过或无候选）", ""]
    for k, v in (fixed.get("failed_dist") or {}).items():
        L.append("- %s: %d" % (k, v))
    L += ["", "## 文件说明", "",
          "- `legado_fixed_sources.json`：仅含修补源（%d 个），适合增量覆盖导入" % fixed_count]
    if tag:
        L.append("- `legado_sources_hit_%s_patched.json`：命中集合 %d 源完整副本（含修补）" % (tag, hit_count or 0))
    L.append("- `legado_sources_full_patched.json`：全量 %d 源完整副本（含修补）" % full_count)
    return "\n".join(L) + "\n"


def main():
    p = argparse.ArgumentParser(description="本地产出可导入的 Legado 书源 JSON")
    p.add_argument("--baseline", required=True, help="全量书源基线 JSON")
    p.add_argument("--fix", required=True, help="doctor_fix.py 输出 fix_result.json")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--hit", default="", help="命中集合 JSON（hit_sources.json，可选）")
    p.add_argument("--tag", default="", help="命中集合标签（用于输出文件名，可选）")
    args = p.parse_args()

    raw = json.load(open(args.baseline, encoding="utf-8-sig"))
    base_list = raw.get("data") if isinstance(raw, dict) else raw
    base_list = [s for s in (base_list or []) if isinstance(s, dict)]
    fix = json.load(open(args.fix, encoding="utf-8-sig"))
    hit_urls = None
    if args.hit:
        hit_raw = json.load(open(args.hit, encoding="utf-8-sig"))
        if isinstance(hit_raw, dict):
            hit_raw = hit_raw.get("data") or hit_raw.get("items") or hit_raw.get("hits") or []
        if isinstance(hit_raw, dict):
            hit_raw = [hit_raw]
        hit_urls = {str(s.get("bookSourceUrl") or "").strip()
                    for s in hit_raw if isinstance(s, dict) and s.get("bookSourceUrl")}

    res = build_export(base_list, fix.get("fixed") or {}, hit_urls)
    os.makedirs(args.out_dir, exist_ok=True)
    outputs = {"legado_fixed_sources.json": (res["fixed_list"], "仅含修补源"),
               "legado_sources_full_patched.json": (res["full_list"], "全量书源")}
    if res["hit_list"] is not None:
        name = "legado_sources_hit_%s_patched.json" % (args.tag or "set")
        outputs[name] = (res["hit_list"], "命中集合")
    checks = {}
    for fn, (arr, label) in outputs.items():
        with open(os.path.join(args.out_dir, fn), "w", encoding="utf-8") as f:
            json.dump(arr, f, ensure_ascii=False)
        checks[fn] = validate_sources(arr, label)

    with open(os.path.join(args.out_dir, "fix_manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"total_fixed": len(res["manifest"]), "patches": res["manifest"],
                   "unfixed_invalid": fix.get("failed_dist") or {}}, f,
                  ensure_ascii=False, indent=1)
    with open(os.path.join(args.out_dir, "fix_manifest.md"), "w", encoding="utf-8") as f:
        f.write(_manifest_md(res["manifest"], fix, len(res["fixed_list"]),
                             len(res["hit_list"] or []), len(res["full_list"]), args.tag))
    with open(os.path.join(args.out_dir, "export_validate.json"), "w", encoding="utf-8") as f:
        json.dump(checks, f, ensure_ascii=False, indent=1)

    for fn, ck in checks.items():
        print("VALIDATE %s: n=%d errors=%d" % (fn, ck["count"], ck["error_count"]))
        for e in ck["errors"][:5]:
            print("   ", e)
    print("EXPORTED fixed=%d full=%d hit=%s" % (
        len(res["fixed_list"]), len(res["full_list"]),
        len(res["hit_list"]) if res["hit_list"] is not None else "-"))


if __name__ == "__main__":
    sys.exit(main())
