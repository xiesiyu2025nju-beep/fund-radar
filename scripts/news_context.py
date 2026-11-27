# -*- coding: utf-8 -*-
"""基金资讯的检索计划、候选发现与证据校验。

搜索摘要只用于发现链接。只有打开原文核实并把 status 改为 verified 的条目，
才会进入简报或支撑条件式持仓提示。
"""
import argparse
import hashlib
import os
import re
import sys
from urllib.parse import urlparse

import common


BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"


def _domain(url):
    try:
        host = (urlparse(url).hostname or "").lower().strip(".")
        return host[4:] if host.startswith("www.") else host
    except Exception:  # noqa: BLE001
        return ""


def _domain_matches(host, allowed):
    allowed = str(allowed or "").lower().strip().lstrip(".")
    return bool(host and allowed and (host == allowed or host.endswith("." + allowed)))


def load_policy(path=None):
    """读取来源政策；local 文件用于追加或覆盖个人来源配置。"""
    base = common.load_json(os.path.join(common.CONFIG_DIR, "sources.example.json")) or {}
    local = common.load_json(path or os.path.join(common.CONFIG_DIR, "sources.local.json")) or {}
    groups = list(base.get("source_groups") or []) + list(local.get("source_groups") or [])
    managers = dict(base.get("fund_manager_domains") or {})
    managers.update(local.get("fund_manager_domains") or {})
    return {
        "source_groups": groups,
        "fund_manager_domains": managers,
        "rules": {**(base.get("rules") or {}), **(local.get("rules") or {})},
    }


def source_for_url(url, policy):
    host = _domain(url)
    matches = []
    for group in policy.get("source_groups") or []:
        for allowed in group.get("domains") or []:
            if _domain_matches(host, allowed):
                matches.append({"tier": group.get("tier"), "kind": group.get("kind"),
                                "label": group.get("label"), "domain": allowed})
    for label, domains in (policy.get("fund_manager_domains") or {}).items():
        for allowed in domains or []:
            if _domain_matches(host, allowed):
                matches.append({"tier": "S0", "kind": "fund_manager", "label": label,
                                "domain": allowed})
    if not matches:
        return None
    order = {"S0": 0, "S1": 1, "S2": 2}
    matches.sort(key=lambda x: order.get(x.get("tier"), 9))
    return matches[0]


def _parts(value, limit=3):
    return [x.strip() for x in re.split(r"[、，,；;/]", str(value or "")) if x.strip()][:limit]


def _holding_domains(holding, policy):
    domains = list(holding.get("official_domains") or [])
    company = holding.get("fund_company") or ""
    domains.extend((policy.get("fund_manager_domains") or {}).get(company) or [])
    return sorted(set(domains))


def build_query_plan(rep, watchlist, policy=None):
    """按基金本体、短期事件、长期结构生成通用检索计划。"""
    del watchlist  # 基金详情已保存在 report rows 的 holding 中
    policy = policy or load_policy()
    plan = []
    for row in rep.get("rows") or []:
        h = row.get("holding") or {}
        metrics = row.get("metrics") or {}
        code = str(h.get("code") or "")
        name = h.get("name") or metrics.get("name") or code
        domains = _holding_domains(h, policy)
        site_filter = " OR ".join(f"site:{d}" for d in domains)
        official_suffix = f" ({site_filter})" if site_filter else ""
        plan.append({
            "id": f"{code}-disclosure", "fund_codes": [code], "horizon": "both",
            "purpose": "基金公告与定期披露",
            "query": f'"{name}" {code} 公告 季报 基金经理{official_suffix}',
            "preferred_domains": domains,
        })
        factors = _parts(h.get("drivers"))
        benchmark = h.get("benchmark") or h.get("proxy_name") or ""
        asset = h.get("asset_class") or ""
        factor_text = " ".join(factors) or asset or benchmark
        plan.append({
            "id": f"{code}-drivers", "fund_codes": [code], "horizon": "short",
            "purpose": "短期事件与底层风险因子",
            "query": f'"{name}" {benchmark} {factor_text} 最新',
            "preferred_domains": ["cls.cn", "yicai.com"],
        })
        plan.append({
            "id": f"{code}-structure", "fund_codes": [code], "horizon": "long",
            "purpose": "长期结构与底层资产",
            "query": f'{asset} {benchmark} {factor_text} 政策 盈利 供需',
            "preferred_domains": [],
        })
    return plan


def _candidate_id(url):
    return "ev-" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]


def discover_brave(context, api_key, policy=None, freshness="pw", max_queries=12):
    """发现白名单候选；候选永远标为 candidate。"""
    try:
        import requests
    except ImportError:
        context.setdefault("warnings", []).append(
            "未安装 requests：不能调用 Brave Search API；检索计划仍可供浏览器执行")
        return context
    policy = policy or load_policy()
    if not api_key:
        context.setdefault("warnings", []).append(
            "未配置 BRAVE_SEARCH_API_KEY：已生成检索计划，但未自动发现候选资讯")
        return context
    existing = {it.get("url"): it for it in context.get("items") or [] if it.get("url")}
    headers = {"Accept": "application/json", "X-Subscription-Token": api_key}
    for query in (context.get("query_plan") or [])[:max_queries]:
        params = {"q": query["query"], "count": 10, "search_lang": "zh-hans",
                  "freshness": freshness, "safesearch": "moderate"}
        try:
            res = requests.get(BRAVE_ENDPOINT, headers=headers, params=params, timeout=20)
            res.raise_for_status()
            results = ((res.json().get("web") or {}).get("results") or [])
        except Exception as exc:  # noqa: BLE001
            context.setdefault("warnings", []).append(
                f"检索失败 {query['id']}：{type(exc).__name__}")
            continue
        for hit in results:
            url = hit.get("url") or ""
            source = source_for_url(url, policy)
            if not source or url in existing:
                continue
            existing[url] = {
                "id": _candidate_id(url), "status": "candidate",
                "fund_codes": query.get("fund_codes") or [],
                "horizon": query.get("horizon") or "both",
                "title": hit.get("title") or "", "url": url,
                "publisher": source.get("label") or _domain(url),
                "published_at": "", "retrieved_at": common.now_str(),
                "source_tier": source.get("tier"), "source_kind": source.get("kind"),
                "snippet": hit.get("description") or "", "claim": "",
                "corroborated_by": [], "query_id": query.get("id"),
                "note": "搜索候选；打开原文核实标题、时间和事实后才能改为 verified",
            }
    context["items"] = list(existing.values())
    context["retrieved_at"] = common.now_str()
    return context


def validate_evidence(context, policy=None):
    """校验证据，并计算是否可支撑条件式持仓提示。"""
    policy = policy or load_policy()
    errors, warnings = [], []
    items = context.get("items") or []
    ids = {it.get("id") for it in items if it.get("id")}
    by_id = {it.get("id"): it for it in items if it.get("id")}
    for i, item in enumerate(items):
        label = item.get("id") or f"第{i + 1}条"
        source = source_for_url(item.get("url") or "", policy)
        if not source:
            message = f"{label} 的域名不在来源白名单"
            (errors if item.get("status") == "verified" else warnings).append(message)
            item["recommendation_eligible"] = False
            item["display_eligible"] = False
            continue
        item["source_tier"] = source.get("tier")
        item["source_kind"] = source.get("kind")
        if item.get("status") != "verified":
            item["recommendation_eligible"] = False
            item["display_eligible"] = False
            continue
        item_errors = []
        for field in ("title", "url", "publisher", "published_at", "retrieved_at", "claim"):
            if not item.get(field):
                item_errors.append(f"{label} 已标为 verified，但缺少 {field}")
        if item.get("published_at") and not re.match(r"^\d{4}-\d{2}-\d{2}", str(item["published_at"])):
            item_errors.append(f"{label} 的 published_at 必须以 YYYY-MM-DD 开头")
        if not item.get("fund_codes"):
            item_errors.append(f"{label} 未关联 fund_codes；组合公共证据请填 ['*']")
        refs = item.get("corroborated_by") or []
        missing = [ref for ref in refs if ref not in ids]
        if missing:
            item_errors.append(f"{label} 的 corroborated_by 引用了不存在的 ID：{', '.join(missing)}")
        errors.extend(item_errors)
        item["display_eligible"] = not item_errors
        item["recommendation_eligible"] = False
    # 第二遍计算提示资格，确保交叉来源本身也已经通过字段与白名单校验。
    for item in items:
        if not item.get("display_eligible"):
            continue
        if item.get("source_tier") == "S0":
            item["recommendation_eligible"] = True
            continue
        if item.get("source_tier") == "S1":
            item["recommendation_eligible"] = any(
                ref != item.get("id")
                and (by_id.get(ref) or {}).get("display_eligible")
                and _domain((by_id.get(ref) or {}).get("url") or "") != _domain(item.get("url") or "")
                for ref in (item.get("corroborated_by") or [])
            )
    return errors, warnings


def update_coverage(context, rep):
    coverage = []
    for row in rep.get("rows") or []:
        code = str((row.get("holding") or {}).get("code") or "")
        count = sum(1 for it in context.get("items") or []
                    if it.get("display_eligible")
                    and code in (it.get("fund_codes") or []))
        coverage.append({"fund_code": code, "verified_count": count,
                         "status": "covered" if count else "no_verified_evidence"})
    context["coverage"] = coverage
    return context


def build_context(rep, watchlist, existing=None, policy=None):
    policy = policy or load_policy()
    context = dict(existing or {})
    context.update({
        "schema_version": 1, "date": rep.get("date") or common.today_str(),
        "generated_at": common.now_str(),
        "query_plan": build_query_plan(rep, watchlist, policy),
    })
    context.setdefault("items", [])
    context.setdefault("warnings", [])
    return update_coverage(context, rep)


def _latest_portfolio():
    if not os.path.isdir(common.CACHE_DIR):
        return None
    files = sorted(f for f in os.listdir(common.CACHE_DIR)
                   if f.startswith("portfolio_") and f.endswith(".json"))
    return os.path.join(common.CACHE_DIR, files[-1]) if files else None


def main():
    ap = argparse.ArgumentParser(description="基金资讯检索计划与证据候选")
    ap.add_argument("--data", help="portfolio JSON，默认取 cache 最新一份")
    ap.add_argument("--config", help="自选清单")
    ap.add_argument("--sources", help="自定义来源政策 JSON")
    ap.add_argument("--out", help="输出 evidence JSON")
    ap.add_argument("--discover", action="store_true", help="使用 Brave Search API 发现白名单候选")
    ap.add_argument("--freshness", default="pw", choices=["pd", "pw", "pm", "py"])
    args = ap.parse_args()
    data_path = args.data or _latest_portfolio()
    rep = common.load_json(data_path) if data_path else None
    if not rep:
        print("[FAIL] 没有数据档案，请先运行 report.py")
        return 2
    wl = common.load_watchlist(args.config)
    if not wl:
        print("[FAIL] 没有自选清单")
        return 2
    policy = load_policy(args.sources)
    out = args.out or os.path.join(common.CACHE_DIR, f"evidence_{rep['date']}.json")
    context = build_context(rep, wl, common.load_json(out) or {}, policy)
    if args.discover:
        discover_brave(context, os.getenv("BRAVE_SEARCH_API_KEY"), policy, args.freshness)
    errors, warnings = validate_evidence(context, policy)
    update_coverage(context, rep)
    context["validation"] = {"errors": errors, "warnings": warnings}
    common.save_json(out, context)
    print(f"[OK] 证据文件：{out}")
    print(f"[INFO] 检索式 {len(context['query_plan'])} 条；候选/证据 {len(context['items'])} 条")
    for msg in warnings:
        print(f"[WARN] {msg}")
    for msg in errors:
        print(f"[FAIL] {msg}")
    return 4 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
