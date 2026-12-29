# -*- coding: utf-8 -*-
"""正式回归脚本：书源离线准入分类筛查（规则完整性 + 指纹判重 + 类别过滤）。

判据固化自 conversation-review/classify.py（已参数化，不硬编码路径）：
- NON_TEXT_TYPE / INCOMPLETE_RULE / NEED_LOGIN / COMIC / AUDIO / REVIEW / INVALID_MARK
- DUPLICATE_APP / DUPLICATE_SELF：仅对规则完整源按关键规则字段 MD5 指纹判重
只输出技术计数与 URL，不输出任何书名或正文。

用法：
  python source_classify.py --imported "<待筛查.json>" --app "<APP现有.json>" \
      --out _work/classify_result.json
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
DEFAULT_KEY_FIELDS = ("searchUrl", "ruleSearch", "ruleBookInfo", "ruleContent", "ruleToc")
HARD = {"NON_TEXT_TYPE", "INCOMPLETE_RULE", "NEED_LOGIN", "COMIC", "AUDIO", "REVIEW",
        "INVALID_MARK", "DUPLICATE_APP", "DUPLICATE_SELF"}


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


def main():
    p = argparse.ArgumentParser(description="书源离线准入分类筛查")
    p.add_argument("--imported", required=True, help="待筛查书源 JSON")
    p.add_argument("--app", required=True, help="APP 现有书源 JSON（参照集）")
    p.add_argument("--out", required=True, help="筛查结果输出路径")
    p.add_argument("--key-fields", nargs="+", default=list(DEFAULT_KEY_FIELDS))
    p.add_argument("--min-fields", type=int, default=3)
    args = p.parse_args()

    src = load_json(args.imported)
    app = load_json(args.app)
    if isinstance(src, dict):
        src = src.get("data") or src.get("bookSources") or src.get("sources") or []
    if isinstance(app, dict):
        app = app.get("data") or app.get("bookSources") or app.get("sources") or []

    reasons = {}
    for s in src:
        u = str(s.get("bookSourceUrl") or "").strip()
        if not u:
            continue
        r = []
        if int(s.get("bookSourceType") or 0) != 0:
            r.append("NON_TEXT_TYPE")
        if not effective_rule(s, args.key_fields, args.min_fields):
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
        reasons[u] = r

    imported_urls = set(reasons)
    fps = {}
    for s in app:
        u = str(s.get("bookSourceUrl") or "").strip()
        if u in imported_urls or not effective_rule(s, args.key_fields, args.min_fields):
            continue
        fps.setdefault(fingerprint(s, args.key_fields), []).append(u)
    seen_self = set()
    for s in src:
        u = str(s.get("bookSourceUrl") or "").strip()
        if u not in reasons or not effective_rule(s, args.key_fields, args.min_fields):
            continue
        fp = fingerprint(s, args.key_fields)
        if fp in fps:
            reasons[u].append("DUPLICATE_APP")
        elif fp in seen_self:
            reasons[u].append("DUPLICATE_SELF")
        else:
            seen_self.add(fp)

    c = Counter(x for r in reasons.values() for x in r)
    remove = sorted(u for u, r in reasons.items() if set(r) & HARD)
    remain = [s for s in src if str(s.get("bookSourceUrl") or "").strip() not in set(remove)]
    app_urls = {str(s.get("bookSourceUrl") or "").strip() for s in app if isinstance(s, dict)}
    note("TOTAL:", len(reasons), "APP_ORIGINAL:", len(app_urls - imported_urls))
    for k, v in c.most_common():
        note(" ", k, v)
    note("OFFLINE_REMOVE:", len(remove), "REMAIN:", len(remain))
    dump_json({"reasons": reasons, "remove": remove, "remain": remain}, args.out)
    note("SAVED:", args.out)


if __name__ == "__main__":
    main()
