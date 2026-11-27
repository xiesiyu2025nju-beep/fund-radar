# -*- coding: utf-8 -*-
"""一键备齐「基金雷达」全量数据，输出 Markdown 数据档案 + JSON。

用法：
  python report.py                    # 按 config/watchlist*.json 跑全部持仓
  python report.py 000218 016452      # 只跑指定代码
  python report.py --fresh            # 忽略净值缓存，强制重抓
  python report.py --list             # 只打印当前清单与配置来源

输出：
  屏幕打印 Markdown 档案；同时写 cache/portfolio_YYYY-MM-DD.md 与 .json
  这份档案是给「写简报的人/AI」看的事实底稿 —— 所有数字都来自这里，不许另外编。
"""
import os
import sys
import time
import argparse

import common
import funddata
import quotes
import estimate as estimate_mod
import valuation
import portfolio


# ------------------------------ 装配 ------------------------------
def build(watchlist, only=None, fresh=False, with_market=True):
    rows = []
    for h in watchlist.get("holdings") or []:
        if only and h.get("code") not in only:
            continue
        code = h.get("code")
        name = h.get("name") or code
        print(f"  抓取 {code} {name} ...", flush=True)

        m = funddata.analyze(code, fresh=fresh)
        q = quotes.quote(h["proxy"]) if h.get("proxy") else None
        k = quotes.kline(h["proxy"], 90) if h.get("proxy") else []
        est = None
        if not m.get("error") and m.get("_series") and q and k:
            est = estimate_mod.estimate(m["_series"], k, q["pct"])
            if est and h.get("qdii"):
                est["reliability"] = "低"
                est["reliability_reason"] = "QDII 净值与境内代理存在时区及披露错位"

        series = m.pop("_series", None)
        val = valuation.temperature(m) if not m.get("error") else {
            "score": None, "bucket": "未知", "trend": "未知", "hint": ""}

        row = {
            "holding": h,
            "metrics": funddata.strip_series(m),
            "quote": q,
            "estimate": est,
            "valuation": val,
        }
        rows.append(row)

        if series:
            row["_fund_ret"] = funddata.daily_returns(series)

        # 相关性要用代理标的日收益，顺手留一份
        if k:
            row["_proxy_ret"] = quotes.returns_map(k)
        time.sleep(0.6)

    market = quotes.market_snapshot() if with_market else []
    return {
        "generated_at": common.now_str(),
        "date": common.today_str(),
        "title": watchlist.get("settings", {}).get("title") or "基金雷达简报",
        "session_label": watchlist.get("settings", {}).get("session_label") or "",
        "market": market,
        "rows": rows,
        "portfolio": _portfolio_block(rows, watchlist),
        "gaps": _gaps(rows, market),
        "sources": {
            "fund_nav": "天天基金 pingzhongdata 公共页面数据",
            "realtime_quote": "腾讯行情；失败时降级新浪行情",
            "calculation": "本地确定性计算，详见 references/methodology.md",
        },
    }


def _portfolio_block(rows, watchlist):
    labels, ret_maps, fund_ret_maps, have_w = [], {}, {}, True
    for r in rows:
        h = r["holding"]
        label = h.get("short") or h.get("name") or h.get("code")
        labels.append(label)
        if r.get("_proxy_ret"):
            ret_maps[label] = r["_proxy_ret"]
        if r.get("_fund_ret"):
            recent = sorted(r["_fund_ret"].items())[-90:]
            fund_ret_maps[label] = dict(recent)
        if not h.get("weight"):
            have_w = False
    matrix = portfolio.corr_matrix(ret_maps, labels) if len(labels) > 1 else []
    nav_matrix = portfolio.corr_matrix(fund_ret_maps, labels) if len(labels) > 1 else []
    if have_w:
        weights = {r["holding"].get("short") or r["holding"].get("name"): r["holding"].get("weight")
                   for r in rows}
        weight_note = ""
    else:
        weights = {r["holding"].get("short") or r["holding"].get("name"): 1.0
                   for r in rows}
        weight_note = "清单未配置完整 weight，集中度与类别敞口均按等权估算"
    conc = portfolio.concentration(weights)
    exposure = portfolio.class_exposure(
        [{"asset_class": r["holding"].get("asset_class"),
          "weight": r["holding"].get("weight") if have_w else 1.0} for r in rows])
    high = portfolio.high_pairs(matrix, 0.8)
    warnings = []
    for a, b, c, _n in high:
        warnings.append(f"{a} 与 {b} 的代理近 90 日相关性 {c}，存在较强共同波动；这不等于持仓重合")
    if conc and conc["label"] == "高度集中":
        warnings.append(f"组合 HHI {conc['hhi']}，单只权重过于集中，注意单只波动对整体的影响")
    return {
        "matrix": [{"a": a, "b": b, "corr": c, "n": n} for a, b, c, n in matrix],
        "nav_matrix": [{"a": a, "b": b, "corr": c, "n": n} for a, b, c, n in nav_matrix],
        "concentration": conc,
        "class_exposure": exposure,
        "warnings": warnings,
        "weight_note": weight_note,
    }


def _gaps(rows, market):
    gaps = []
    for r in rows:
        h, m, q, e = r["holding"], r["metrics"], r["quote"], r["estimate"]
        if m.get("error"):
            gaps.append(f"{h.get('name')}({h.get('code')}) 净值：{m['error']}")
        if not h.get("proxy"):
            gaps.append(f"{h.get('name')}({h.get('code')}) 未配置可靠代理，跳过盘中预估；净值、持仓与资讯分析仍可用")
        elif not q:
            gaps.append(f"{h.get('name')}({h.get('code')}) 代理 {h.get('proxy')} 实时行情抓取失败，需联网搜索兜底")
        if q and not e:
            gaps.append(f"{h.get('name')}({h.get('code')}) 今日预估不可用（样本不足或代理无 K 线）")
        if e and e.get("reliability") == "低":
            gaps.append(f"{h.get('name')}({h.get('code')}) 预估可信度低（相关性 {e.get('corr')}），勿给确定数字")
        age = m.get("nav_age_days")
        if age is not None and age > 5:
            gaps.append(f"{h.get('name')}({h.get('code')}) 最新净值距今 {age} 天，数据可能陈旧")
    for it in market:
        if it.get("pct") is None:
            gaps.append(f"市场指标 {it['label']} 抓取失败")
    return gaps


# ------------------------------ 渲染 ------------------------------
def fmt(v, unit="%"):
    if v is None:
        return "—"
    return f"{v:+.2f}{unit}" if unit == "%" else f"{v}{unit}"


def render_md(rep):
    L = [f"# 基金雷达 · 数据档案 {rep['generated_at']}", ""]
    L.append(f"生成时间：{rep['generated_at']}　数据口径：净值=官方披露累计净值；"
             f"实时=代理标的盘中价；预估=回归模型（详见 references/methodology.md）")
    L.append("")
    if rep.get("market"):
        L.append("## 市场温度计")
        for it in rep["market"]:
            extra = f"　近20日 {fmt(it.get('d20'))}" if it.get("d20") is not None else ""
            L.append(f"- {it['label']}：{fmt(it.get('pct'))}{extra}")
        L.append("")

    for r in rep["rows"]:
        h, m, q, e, v = r["holding"], r["metrics"], r["quote"], r["estimate"], r["valuation"]
        L.append(f"## {h.get('name')}（{h.get('code')}）")
        if h.get("asset_class"):
            L.append(f"- 资产类别：{h['asset_class']}"
                     + (f"　参考权重 {h['weight']*100:.1f}%" if h.get("weight") else ""))
        if q:
            L.append(f"- 代理实时：{h.get('proxy_name')} {fmt(q['pct'])}"
                     f"（价 {q['price']}，昨收 {q['prev_close']}，{q['source']} {q['time']}）")
        else:
            L.append(f"- 代理实时：抓取失败（代理 {h.get('proxy_name')}({h.get('proxy')})）→ 需搜索兜底")
        if e:
            if e.get("reliability") == "低":
                L.append(f"- 今日预估：不展示确定数字（可信度低）｜beta {e['beta']}、"
                         f"相关性 {e['corr']}、R² {e['r2']}、样本 {e['n']} 日、"
                         f"原因：{e.get('reliability_reason') or '代理相关性不足'}")
            else:
                L.append(f"- 今日预估：{fmt(e['est_pct'])}（约80%预测参考带 {fmt(e['low'])} ~ {fmt(e['high'])}，"
                         f"可信度{e['reliability']}）｜beta {e['beta']}、相关性 {e['corr']}、"
                         f"R² {e['r2']}、样本 {e['n']} 日、残差波动 ±{e['resid_std']}pp")
            bt = e.get("backtest")
            if bt:
                L.append(f"  - 滚动回测：{bt['n']} 次｜MAE {bt['mae']}pp｜"
                         f"方向命中 {bt['direction_accuracy'] * 100:.1f}%｜"
                         f"参考带覆盖 {bt['band_coverage'] * 100:.1f}%")
            if e.get("lag") not in (0, None):
                L.append(f"  - 提示：最强相关出现在错位 {e['lag']} 个交易日（相关性 {e['lag_corr']}），预估需打折")
        else:
            L.append("- 今日预估：不可用（样本不足/代理无行情）")
        if m.get("error"):
            L.append(f"- 净值：{m['error']}")
        else:
            L.append(f"- 最新净值：{m.get('nav')}（{m.get('nav_date')}）")
            L.append(f"- 区间收益：近一周 {fmt(m.get('w1'))}｜近20日 {fmt(m.get('d20'))}｜"
                     f"近60日 {fmt(m.get('d60'))}｜今年以来 {fmt(m.get('ytd'))}｜"
                     f"近1年 {fmt(m.get('y1'))}｜近3年 {fmt(m.get('y3'))}｜成立以来 {fmt(m.get('since_inception'))}")
            position_bits = []
            if m.get("pctl_3y") is not None:
                position_bits.append(f"近3年分位 {m['pctl_3y']}%")
            if m.get("pctl_1y") is not None:
                position_bits.append(f"近1年分位 {m['pctl_1y']}%")
            if not position_bits and m.get("pctl_inception") is not None:
                position_bits.append(f"成立以来分位 {m['pctl_inception']}%（历史始于 {m.get('history_start')}）")
            L.append(f"- 位置：距历史最高 {fmt(m.get('from_high'))}（最高累计净值 {m.get('hist_high')}）"
                     + ("｜" + "｜".join(position_bits) if position_bits else ""))
            drawdown_bits = [f"成立以来最大回撤 {fmt(m.get('mdd'))}"]
            if m.get("mdd_3y") is not None:
                drawdown_bits.append(f"近3年最大回撤 {fmt(m.get('mdd_3y'))}")
            drawdown_bits.append(f"相对60日均线 {fmt(m.get('ma60_dev'))}")
            L.append("- 回撤：" + "｜".join(drawdown_bits))
            L.append(f"- 位置温度：{v['score']} / 100（{v['bucket']}）｜趋势：{v['trend']}｜"
                     f"机械提示：{v['hint']}")
            if m.get("scale") is not None:
                L.append(f"- 规模：{m.get('scale')} 亿元（{m.get('scale_date')}"
                         + (f"，环比 {fmt(m.get('scale_chg'))}" if m.get("scale_chg") is not None else "")
                         + "）")
            if m.get("asset_alloc"):
                L.append(f"- 资产配置（{m.get('asset_alloc_date')}）：{m['asset_alloc']}")
            if m.get("manager"):
                L.append(f"- 现任经理：{m.get('manager')}（源站显示的基金经理累计任职年限 {m.get('manager_tenure')}"
                         + (f"，任职回报 {m.get('manager_return')}（截至 {m.get('manager_return_date')}）"
                            if m.get("manager_return") else "") + "）")
            if m.get("evaluation"):
                L.append(f"- 天天基金业绩评价：{m.get('evaluation')}")
        if h.get("drivers"):
            L.append(f"- 主要影响因素：{h['drivers']}")
        if h.get("note"):
            L.append(f"- 口径提示：{h['note']}")
        if h.get("qdii"):
            L.append("- ⚠️ QDII：盘中代理反映的是隔夜海外市场，净值披露滞后 T+1~T+2")
        L.append("")

    p = rep.get("portfolio") or {}
    if p.get("matrix"):
        L.append("## 组合层面")
        L.append("### 代理风险因子相关性（不等于持仓重合）")
        for it in p["matrix"]:
            c = it["corr"]
            L.append(f"- {it['a']} × {it['b']}：相关性 {c if c is not None else '样本不足'}"
                     f"（{it['n']} 个共同日）")
        if p.get("nav_matrix"):
            L.append("### 基金实际净值相关性")
            for it in p["nav_matrix"]:
                c = it["corr"]
                L.append(f"- {it['a']} × {it['b']}：相关性 {c if c is not None else '样本不足'}"
                         f"（{it['n']} 个共同净值日）")
        if p.get("concentration"):
            c = p["concentration"]
            L.append(f"- 集中度：HHI {c['hhi']}（{c['label']}）"
                     f"｜权重 " + "、".join(f"{k} {v}%" for k, v in c["weights"].items()))
        if p.get("class_exposure"):
            L.append("- 类别敞口：" + "、".join(f"{k} {v}%" for k, v in p["class_exposure"].items()))
        for w in p.get("warnings") or []:
            L.append(f"- ⚠️ {w}")
        L.append("")

    if rep.get("gaps"):
        L.append("## 数据缺口 / 需人工兜底")
        for g in rep["gaps"]:
            L.append(f"- {g}")
        L.append("")

    L.append("---")
    L.append("代理涨跌 ≠ 基金净值涨跌；预估为回归模型输出，含残差，仅供方向参考。")
    L.append("位置温度是「历史位置」，不是估值高低判断；位置低不等于便宜。")
    L.append("研究与学习辅助，不构成投资建议。")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="基金雷达 · 数据档案生成")
    ap.add_argument("codes", nargs="*", help="只跑指定基金代码（可多个）")
    ap.add_argument("--fresh", action="store_true", help="忽略净值缓存")
    ap.add_argument("--list", action="store_true", help="只打印清单")
    ap.add_argument("--config", help="指定清单文件路径")
    args = ap.parse_args()

    wl = common.load_watchlist(args.config)
    if not wl:
        print("未找到自选清单：请把 config/watchlist.example.json 复制为 "
              "config/watchlist.local.json 后填写。")
        return 2
    errors, warnings = common.validate_watchlist(wl)
    for msg in warnings:
        print(f"[WARN] {msg}")
    if errors:
        for msg in errors:
            print(f"[FAIL] {msg}")
        return 2
    if args.list:
        print(f"清单来源：{wl.get('_path')}")
        for h in wl.get("holdings") or []:
            print(f"  {h.get('code')}  {h.get('name')}  proxy={h.get('proxy')}  weight={h.get('weight')}")
        return 0

    print("=== 基金雷达 · 抓取 ===")
    rep = build(wl, only=set(args.codes) if args.codes else None, fresh=args.fresh)
    md = render_md(rep)
    print()
    print(md)

    stamp = rep["date"]
    mp = common.save_text(os.path.join(common.CACHE_DIR, f"portfolio_{stamp}.md"), md)
    jp = common.save_json(os.path.join(common.CACHE_DIR, f"portfolio_{stamp}.json"),
                          {k: v for k, v in rep.items()})
    print(f"\n[已写出] {mp}")
    print(f"[已写出] {jp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
