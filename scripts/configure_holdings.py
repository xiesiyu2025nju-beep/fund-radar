# -*- coding: utf-8 -*-
"""把用户口述的基金名称/代码转换为本机 watchlist.local.json。

典型用法：
  python scripts/configure_holdings.py "国泰黄金ETF联接A" "某某混合C"
  python scripts/configure_holdings.py 000218 016452 --dry-run

只在名称能够唯一匹配时写入；有歧义就列候选并退出，不猜代码。
代理标的仅对常见指数/赛道做保守映射，无法可靠识别时留空，后续仍可做净值与资讯分析。
"""
import argparse
import json
import os
import re
import sys

import common


FUND_LIST_URL = "https://fund.eastmoney.com/js/fundcode_search.js"


def normalize(text):
    value = re.sub(r"发起式|发起|证券投资基金|基金", "", str(text or ""))
    return re.sub(r"[\s·（）()\-_/]", "", value).lower()


def load_fund_list():
    text = common.http_text(FUND_LIST_URL, referer="https://fund.eastmoney.com/", encoding="utf-8")
    if not text:
        return []
    m = re.search(r"=\s*(\[.*\])\s*;?\s*$", text, flags=re.S)
    if not m:
        return []
    try:
        rows = json.loads(m.group(1))
    except json.JSONDecodeError:
        return []
    out = []
    for row in rows:
        if isinstance(row, list) and len(row) >= 4 and re.fullmatch(r"\d{6}", str(row[0])):
            out.append({"code": str(row[0]), "name": str(row[2]), "type": str(row[3])})
    return out


def choose_match(query, funds):
    q = str(query).strip()
    if re.fullmatch(r"\d{6}", q):
        return [f for f in funds if f["code"] == q]
    nq = normalize(q)
    exact = [f for f in funds if normalize(f["name"]) == nq]
    if exact:
        return exact
    return [f for f in funds if nq and nq in normalize(f["name"])]


def infer_profile(name, fund_type=""):
    """基于名称做保守分类；返回值都是可降级的辅助信息，不冒充基金正式基准。"""
    text = f"{name} {fund_type}"
    short = re.sub(r"发起式?|证券投资基金|\(?QDII\)?|（QDII）|(ETF)?联接|指数", "", name,
                   flags=re.I).strip(" -_()（）")
    profile = {
        "short": short[:12],
        "asset_class": fund_type or "未分类基金",
        "proxy": "",
        "proxy_name": "",
        "proxy_confidence": "none",
        "qdii": ("QDII" in text.upper() or "纳斯达克" in text or "纳指" in text
                 or "标普500" in text or "标普 500" in text),
        "drivers": "基金正式持仓与业绩基准、市场风险偏好、流动性与基金经理策略",
        "note": "未识别到可靠代理时跳过盘中预估，以正式净值和定期报告为准",
    }

    rules = [
        (("黄金",), "商品·黄金", "sh518880", "黄金ETF华安",
         "美债实际利率、美元、央行购金、ETF资金流与地缘风险"),
        (("纳斯达克", "纳指"), "海外科技", "sh513100", "纳指ETF国泰",
         "美债利率、美国科技盈利与AI资本开支、美元与人民币汇率"),
        (("标普500", "标普 500"), "海外宽基", "sh513500", "标普500ETF博时",
         "美国企业盈利、美债利率、美元与人民币汇率"),
        (("香港银行", "港股银行"), "港股金融", "sh501025", "香港银行LOF",
         "港元利率、内地信贷需求、资产质量、分红与南向资金"),
        (("红利低波",), "A股红利", "sh515450", "红利低波50ETF南方",
         "国内无风险利率、分红能力、险资配置与A股风格轮动"),
        (("红利", "高股息"), "A股红利", "sh515080", "中证红利ETF",
         "国内无风险利率、分红能力、险资配置与A股风格轮动"),
        (("半导体", "芯片"), "A股科技·半导体", "sh512480", "半导体ETF(全指)",
         "全球AI资本开支、国产替代、库存周期、设备材料订单与A股风格"),
        (("沪深300",), "A股宽基", "sh510300", "沪深300ETF",
         "国内盈利预期、政策、无风险利率、外资与风险偏好"),
        (("中证500",), "A股中盘", "sh510500", "中证500ETF",
         "中小盘盈利、流动性、政策与A股风险偏好"),
        (("中证1000",), "A股小盘", "sh512100", "中证1000ETF",
         "小盘盈利、流动性、政策与A股风险偏好"),
        (("创业板",), "A股成长", "sz159915", "创业板ETF",
         "成长股盈利、无风险利率、科技与新能源景气、A股风险偏好"),
    ]
    for keywords, asset_class, proxy, proxy_name, drivers in rules:
        if any(k in text for k in keywords):
            profile.update({
                "asset_class": asset_class,
                "proxy": proxy,
                "proxy_name": proxy_name,
                "proxy_confidence": "keyword",
                "drivers": drivers,
            })
            active = not any(k in text for k in ("指数", "ETF联接", "联接", "被动"))
            if active:
                profile["note"] = "主动管理基金；代理仅代表赛道，不等于实际持仓或基金净值"
            else:
                profile["note"] = "代理由基金名称与常见基准保守匹配；生成简报时仍需核对正式业绩基准"
            break
    return profile


def build_watchlist(queries, funds, existing=None):
    holdings, problems = [], []
    for query in queries:
        matches = choose_match(query, funds)
        if len(matches) != 1:
            problems.append({"query": query, "matches": matches[:8]})
            continue
        fund = matches[0]
        profile = infer_profile(fund["name"], fund.get("type"))
        holdings.append({"code": fund["code"], "name": fund["name"], **profile})

    settings = {
        "title": "持仓简报",
        "session_label": "",
        "mail_to": "",
    }
    if isinstance(existing, dict):
        settings.update(existing.get("settings") or {})
    return {"_readme": "由 configure_holdings.py 根据用户提供的基金名称自动生成", "settings": settings,
            "holdings": holdings}, problems


def main():
    ap = argparse.ArgumentParser(description="根据基金名称/代码自动生成本机持仓清单")
    ap.add_argument("funds", nargs="+", help="一个或多个基金全名或6位代码")
    ap.add_argument("--out", default=os.path.join(common.CONFIG_DIR, "watchlist.local.json"))
    ap.add_argument("--dry-run", action="store_true", help="只打印，不写文件")
    args = ap.parse_args()

    fund_list = load_fund_list()
    if not fund_list:
        print(f"[FAIL] 基金列表获取失败：{common.last_http_error() or '页面格式变化'}")
        return 2
    existing = common.load_json(args.out, {})
    watchlist, problems = build_watchlist(args.funds, fund_list, existing)
    if problems:
        for p in problems:
            print(f"[NEED_INPUT] 无法唯一匹配：{p['query']}")
            for m in p["matches"]:
                print(f"  - {m['code']} {m['name']}（{m['type']}）")
        print("请让用户从候选中确认基金，不要自动猜测。")
        return 3
    errors, warnings = common.validate_watchlist(watchlist)
    if errors:
        for e in errors:
            print(f"[FAIL] {e}")
        return 2
    if args.dry_run:
        print(json.dumps(watchlist, ensure_ascii=False, indent=2))
    else:
        common.save_json(args.out, watchlist)
        print(f"[OK] 已识别 {len(watchlist['holdings'])} 只基金并写入：{args.out}")
    for w in warnings:
        print(f"[WARN] {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
