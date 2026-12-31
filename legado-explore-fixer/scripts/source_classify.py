# -*- coding: utf-8 -*-
"""书源离线准入分类筛查（规则完整性 + 发现链路可用性 + 指纹判重 + 类别过滤）。

两种画像：
- explore（默认，本技能口径）：围绕发现链路筛查——enabledExplore 是否启用、exploreUrl 是否为空、
  格式是否可解析、ruleExplore 是否具备 bookList；规则完整性只看 exploreUrl/ruleExplore；
- search（兼容旧口径）：按 searchUrl/ruleSearch/ruleBookInfo/ruleContent/ruleToc 的字段填充数判断。

共同判据：NON_TEXT_TYPE / NEED_LOGIN / COMIC / AUDIO / REVIEW / INVALID_MARK；
指纹判重（DUPLICATE_APP / DUPLICATE_SELF）仅针对规则完整源，按关键规则字段 MD5。
只输出技术计数与 URL，不输出任何书名或正文。

用法：
  python source_classify.py --imported "<待筛查.json>" --app "<APP现有.json>" \
      --out _work/classify_result.json [--profile explore|search]
"""
import argparse
import hashlib
import json
import re
from collections import Counter

from common import dump_json, load_json, note

RE_COMIC = re.compile(r"漫画|动漫|图源|comic|manga|manhua|插画", re.I)
RE_AUDIO = re.compile(r"音乐|音频|有声|听书|朗读|评书|语音|tts|audio|music", re.I)
RE_REVIEW = re.compile(r"书评|段评|评论|书单|读后感|短评", re.I)
RE_LOGIN = re.compile(r"(?<!无)需登录|需要登录|登录后|登录才能|必须登录|会员专享|vip专享|鉴权|授权访问", re.I)
RE_INVALID_GROUP = re.compile(r"失效|超时", re.I)
SEARCH_KEY_FIELDS = ("searchUrl", "ruleSearch", "ruleBookInfo", "ruleContent", "ruleToc")
EXPLORE_KEY_FIELDS = ("exploreUrl", "ruleExplore")
COMMON_HARD = {"NON_TEXT_TYPE", "NEED_LOGIN", "COMIC", "AUDIO", "REVIEW",
               "INVALID_MARK", "DUPLICATE_APP", "DUPLICATE_SELF"}
HARD_BY_PROFILE = {
    "explore": COMMON_HARD | {"EXPLORE_DISABLED", "EXPLORE_EMPTY", "EXPLORE_FORMAT_FAIL",
                              "RULE_INVALID"},
    "search": COMMON_HARD | {"INCOMPLETE_RULE"},
}
# 兼容旧名：旧口径 HARD 集合
HARD = HARD_BY_PROFILE["search"]


def txt(v):
    if isinstance(v, str):
        return v
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v or "")


def fingerprint(s, key_fields):
    parts = [re.sub(r"\s+", "", txt(s.get(k))) for k in key_fields]
    return hashlib.md5("||".join(parts).encode("utf-8")).hexdigest()


def effective_rule(s, key_fields, min_fields=3):
    return sum(1 for k in key_fields
               if re.sub(r"\s+", "", txt(s.get(k))) not in ("", "None", "{}", "[]")) >= min_fields


def explore_rules_usable(s):
    """发现链路最小可用结构：exploreUrl 可解析出至少一个分类 + ruleExplore 有 bookList。"""
    eu = str(s.get("exploreUrl") or "").strip()
    if not eu:
        return False
    if eu.startswith("@js:") or eu.startswith("<js>"):
        return True
    try:
        arr = json.loads(eu)
        if isinstance(arr, list) and arr:
            return any(isinstance(k, dict) and str(k.get("url") or "").strip() for k in arr)
    except Exception:
        if "::" in eu:
            return True
    return False


def classify_source(s, profile="explore", key_fields=None, min_fields=None):
    """返回该源命中的原因列表（空列表=无硬性缺陷）。"""
    r = []
    if int(s.get("bookSourceType") or 0) != 0:
        r.append("NON_TEXT_TYPE")
    if profile == "explore":
        if s.get("enabledExplore") is False:
            r.append("EXPLORE_DISABLED")
        eu = str(s.get("exploreUrl") or "").strip()
        if not eu:
            r.append("EXPLORE_EMPTY")
        elif not explore_rules_usable(s):
            r.append("EXPLORE_FORMAT_FAIL")
        rule = s.get("ruleExplore")
        if rule is not None:
            has_list = (bool(str(rule.get("bookList") or "").strip()) if isinstance(rule, dict)
                        else ("bookList" in str(rule)))
            if not has_list:
                r.append("RULE_INVALID")
        if not str(s.get("bookSourceUrl") or "").strip().startswith(("http://", "https://")):
            r.append("PK_NON_HTTP")
    else:
        kf = key_fields or SEARCH_KEY_FIELDS
        mf = 3 if min_fields is None else min_fields
        if not effective_rule(s, kf, mf):
            r.append("INCOMPLETE_RULE")
    if s.get("loginUrl") or RE_LOGIN.search(txt(s.get("bookSourceName")) + " " +
                                            txt(s.get("bookSourceComment"))):
        r.append("NEED_LOGIN")
    if RE_COMIC.search(txt(s.get("bookSourceName"))):
        r.append("COMIC")
    if RE_AUDIO.search(txt(s.get("bookSourceName"))):
        r.append("AUDIO")
    if RE_REVIEW.search(txt(s.get("bookSourceName"))):
        r.append("REVIEW")
    if RE_INVALID_GROUP.search(txt(s.get("bookSourceGroup"))):
        r.append("INVALID_MARK")
    return r


def screen(imported, app, profile="explore", key_fields=None, min_fields=None):
    """重复筛查：返回 {reasons, remove, remain, reason_dist, hard}。"""
    if profile == "explore":
        kf = key_fields or EXPLORE_KEY_FIELDS
        mf = 1 if min_fields is None else min_fields
        hard = HARD_BY_PROFILE["explore"]
    else:
        kf = key_fields or SEARCH_KEY_FIELDS
        mf = 3 if min_fields is None else min_fields
        hard = HARD_BY_PROFILE["search"]
    reasons = {}
    for s in imported:
        u = str(s.get("bookSourceUrl") or "").strip()
        if not u:
            continue
        reasons[u] = classify_source(s, profile, kf, mf)

    imported_urls = set(reasons)
    fps = {}
    for s in app:
        u = str(s.get("bookSourceUrl") or "").strip()
        if u in imported_urls or not effective_rule(s, kf, mf):
            continue
        fps.setdefault(fingerprint(s, kf), []).append(u)
    seen_self = set()
    for s in imported:
        u = str(s.get("bookSourceUrl") or "").strip()
        if u not in reasons or not effective_rule(s, kf, mf):
            continue
        fp = fingerprint(s, kf)
        if fp in fps:
            reasons[u].append("DUPLICATE_APP")
        elif fp in seen_self:
            reasons[u].append("DUPLICATE_SELF")
        else:
            seen_self.add(fp)

    remove = sorted(u for u, r in reasons.items() if set(r) & hard)
    keep = set(remove)
    remain = [s for s in imported if str(s.get("bookSourceUrl") or "").strip() not in keep]
    return {
        "profile": profile,
        "reasons": reasons,
        "remove": remove,
        "remain": remain,
        "hard": sorted(hard),
        "reason_dist": dict(Counter(x for r in reasons.values() for x in r)),
    }


def main():
    p = argparse.ArgumentParser(description="书源离线准入分类筛查")
    p.add_argument("--imported", required=True, help="待筛查书源 JSON")
    p.add_argument("--app", required=True, help="APP 现有书源 JSON（参照集）")
    p.add_argument("--out", required=True, help="筛查结果输出路径")
    p.add_argument("--profile", choices=["explore", "search"], default="explore",
                   help="筛查画像：explore=发现链路（默认）；search=搜索链路旧口径")
    p.add_argument("--key-fields", nargs="+", default=None, help="判重与完整性使用的字段集")
    p.add_argument("--min-fields", type=int, default=None, help="判重指纹的最小填充字段数")
    args = p.parse_args()

    src = load_json(args.imported)
    app = load_json(args.app)
    if isinstance(src, dict):
        src = src.get("data") or src.get("bookSources") or src.get("sources") or []
    if isinstance(app, dict):
        app = app.get("data") or app.get("bookSources") or app.get("sources") or []

    rep = screen(src, app, args.profile, args.key_fields, args.min_fields)
    app_urls = {str(s.get("bookSourceUrl") or "").strip() for s in app if isinstance(s, dict)}
    imported_urls = set(rep["reasons"])
    note("PROFILE:", rep["profile"], "TOTAL:", len(rep["reasons"]),
         "APP_ORIGINAL:", len(app_urls - imported_urls))
    for k, v in sorted(rep["reason_dist"].items(), key=lambda x: -x[1]):
        note(" ", k, v)
    note("OFFLINE_REMOVE:", len(rep["remove"]), "REMAIN:", len(rep["remain"]))
    dump_json(rep, args.out)
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
