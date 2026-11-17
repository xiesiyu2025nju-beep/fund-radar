# -*- coding: utf-8 -*-
"""把数据档案 + 人工/AI 写的解读，渲染成一封邮件安全的 HTML 简报。

为什么单独做渲染器：手写 HTML 每次都要重排样式、容易漏字段、也容易把数字抄错。
这里只做两件事——**数据部分全部来自 report.py 的 JSON**，**解读部分全部来自 narrative.json**，
两者分离，谁出错一眼能看出来。

narrative.json 结构（全部可选，缺哪块就跳过哪块）：
{
  "overview": "一句话概览",
  "per_fund": {
    "000218": {
      "position": "位置与走势点评",
      "short_term": "短期(数日~数周)主导变量",
      "long_term":  "长期(数季~数年)底层逻辑",
      "stance": "偏谨慎/中性/偏积极",
      "stance_reason": "给出倾向的依据"
    }
  },
  "portfolio_note": "组合层面点评",
  "disclaimer": "自定义免责声明（可选）"
}

用法：
  python render_html.py --data cache/portfolio_2026-11-16.json --out cache/brief_2026-11-16.html
  python render_html.py --data ... --narrative cache/narrative_2026-11-16.json --out ...
"""
import os
import re
import sys
import json
import html
import argparse

import common

UP = "#c0392b"      # 涨：红（A 股习惯）
DOWN = "#1a9c4e"    # 跌：绿
NAVY = "#1a2b4a"
GREY = "#8a8f98"

BADGE = {
    "低位": ("#e8f5ee", "#1a7f4b"),
    "偏低": ("#eef7f1", "#2c8b57"),
    "中性": ("#f2f3f5", "#5a6270"),
    "偏高": ("#fdf1e6", "#a4622a"),
    "高位": ("#fbeaea", "#b3362f"),
    "未知": ("#f2f3f5", "#5a6270"),
}
STANCE = {
    "偏积极": ("#fbeaea", "#b3362f"),
    "中性": ("#f2f3f5", "#5a6270"),
    "偏谨慎": ("#e8f5ee", "#1a7f4b"),
}


def esc(s):
    """转义 HTML，但保留 **粗体** 与换行。"""
    if s is None:
        return ""
    t = html.escape(str(s))
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return t.replace("\n", "<br>")


def color(v, bold=False):
    if v is None:
        return f"color:{GREY};"
    c = UP if v > 0 else (DOWN if v < 0 else "#333")
    return f"color:{c};" + ("font-weight:700;" if bold else "")


def pct(v, digits=2):
    if v is None:
        return "—"
    return f"{v:+.{digits}f}%"


def cell(v, digits=2, bold=False):
    return f'<td style="padding:6px 4px;text-align:right;{color(v, bold)}">{pct(v, digits)}</td>'


def td_text(v, align="left", extra=""):
    return f'<td style="padding:6px 4px;text-align:{align};{extra}">{v}</td>'


# ------------------------------ 各区块 ------------------------------
def sec_head(no, title):
    return (f'<h2 style="font-size:16px;color:{NAVY};border-bottom:2px solid {NAVY};'
            f'padding-bottom:6px;margin:24px 0 10px;">{no} {title}</h2>')


def render_overview(rep, nar):
    ov = (nar or {}).get("overview")
    if not ov:
        return ""
    return (f'<div style="font-size:14px;line-height:1.75;color:#222;background:#f8f9fb;'
            f'border-left:3px solid {NAVY};padding:10px 14px;margin-bottom:6px;">{esc(ov)}</div>')


def render_table(rep):
    head = ["基金", "标的实时", "今日预估", "最新净值", "近一周", "近20日", "今年以来", "距最高", "位置温度"]
    h = "".join(
        f'<th style="padding:6px 4px;text-align:{ "left" if i == 0 else "right"};font-weight:600;">{x}</th>'
        for i, x in enumerate(head))
    rows = []
    for idx, r in enumerate(rep["rows"]):
        hh, m, q, e, v = r["holding"], r["metrics"], r["quote"], r["estimate"], r["valuation"]
        bg = "#fafafa" if idx % 2 else "#ffffff"
        if e and e.get("reliability") == "低":
            est_cell = td_text(f'<span style="color:{GREY};">不展示<br>低可信</span>', "right")
        elif e:
            est_cell = (f'<td style="padding:6px 4px;text-align:right;{color(e["est_pct"])}">'
                        f'{pct(e["est_pct"])}<br><span style="color:{GREY};font-size:10px;">'
                        f'{esc(e["reliability"])}</span></td>')
        else:
            est_cell = td_text("—", "right")
        nav_cell = (f'<td style="padding:6px 4px;text-align:right;">{m.get("nav", "—")}'
                    f'<br><span style="color:{GREY};font-size:10px;">{m.get("nav_date", "")}</span></td>')
        bfg, bbg = BADGE.get(v.get("bucket") or "未知", BADGE["未知"])
        temp_cell = (f'<td style="padding:6px 4px;text-align:right;">'
                     f'<span style="background:{bfg};color:{bbg};padding:1px 5px;border-radius:3px;">'
                     f'{esc(v.get("bucket") or "—")}</span>'
                     f'<br><span style="color:{GREY};font-size:10px;">{v.get("score") if v.get("score") is not None else "—"}</span></td>')
        rows.append(
            f'<tr style="border-bottom:1px solid #eee;background:{bg};">'
            f'<td style="padding:6px 4px;">{esc(hh.get("short") or hh.get("name"))}'
            f'<br><span style="color:{GREY};font-size:10px;">{hh.get("code")}</span></td>'
            + cell(q["pct"] if q else None, 2, True)
            + est_cell + nav_cell
            + cell(m.get("w1")) + cell(m.get("d20")) + cell(m.get("ytd")) + cell(m.get("from_high"))
            + temp_cell + "</tr>")
    return (f'<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;'
            f'font-size:11px;min-width:620px;">'
            f'<tr style="background:{NAVY};color:#fff;">{h}</tr>{"".join(rows)}</table></div>')


def render_fund_cards(rep, nar):
    pf = (nar or {}).get("per_fund") or {}
    out = []
    for r in rep["rows"]:
        hh, m, q, e, v = r["holding"], r["metrics"], r["quote"], r["estimate"], r["valuation"]
        code = hh.get("code")
        n = pf.get(code) or {}
        bfg, bbg = BADGE.get(v.get("bucket") or "未知", BADGE["未知"])

        parts = [f'<div style="border:1px solid #e8eaee;border-radius:6px;padding:12px 14px;margin-bottom:14px;">']
        parts.append(
            f'<div style="font-size:14px;font-weight:700;color:{NAVY};margin-bottom:6px;">'
            f'{esc(hh.get("name"))} <span style="color:{GREY};font-weight:400;font-size:12px;">'
            f'{code}</span>'
            f'<span style="float:right;background:{bfg};color:{bbg};font-size:11px;font-weight:600;'
            f'padding:2px 8px;border-radius:10px;">{esc(v.get("bucket") or "—")} '
            f'{v.get("score") if v.get("score") is not None else ""}</span></div>')

        # 数字行
        parts.append('<div style="font-size:12px;line-height:1.9;color:#333;">')
        if q:
            parts.append(f'代理 {esc(hh.get("proxy_name"))}：<span style="{color(q["pct"])}">'
                         f'{pct(q["pct"])}</span>　')
        if e and e.get("reliability") != "低":
            parts.append(f'今日预估：<span style="{color(e["est_pct"])}">{pct(e["est_pct"])}</span>'
                         f'（约80%预测参考带 {pct(e["low"])} ~ {pct(e["high"])}，'
                         f'可信度{esc(e["reliability"])}）')
            parts.append(f'<br><span style="color:{GREY};font-size:11px;">模型：beta {e["beta"]}、'
                         f'相关性 {e["corr"]}、样本 {e["n"]} 日、残差 ±{e["resid_std"]}pp</span>')
        elif e:
            parts.append(f'今日预估：<span style="color:{GREY};">不展示确定数字（可信度低）</span>'
                         f'<br><span style="color:{GREY};font-size:11px;">模型诊断：beta {e["beta"]}、'
                         f'相关性 {e["corr"]}、样本 {e["n"]} 日；'
                         f'{esc(e.get("reliability_reason") or "代理相关性不足")}</span>')
        if e and e.get("backtest"):
            bt = e["backtest"]
            parts.append(f'<br><span style="color:{GREY};font-size:11px;">滚动回测：{bt["n"]} 次、'
                         f'MAE {bt["mae"]}pp、方向命中 {bt["direction_accuracy"] * 100:.1f}%、'
                         f'参考带覆盖 {bt["band_coverage"] * 100:.1f}%</span>')
        parts.append("<br>")
        if not m.get("error"):
            parts.append(f'净值 {m.get("nav")}（{m.get("nav_date")}）　'
                         f'近一周 <span style="{color(m.get("w1"))}">{pct(m.get("w1"))}</span>　'
                         f'近20日 <span style="{color(m.get("d20"))}">{pct(m.get("d20"))}</span>　'
                         f'近60日 <span style="{color(m.get("d60"))}">{pct(m.get("d60"))}</span>　'
                         f'今年以来 <span style="{color(m.get("ytd"))}">{pct(m.get("ytd"))}</span>')
            position_bits = []
            if m.get("pctl_3y") is not None:
                position_bits.append(f'近3年分位 {m["pctl_3y"]}%')
            if m.get("pctl_1y") is not None:
                position_bits.append(f'近1年分位 {m["pctl_1y"]}%')
            if not position_bits and m.get("pctl_inception") is not None:
                position_bits.append(f'成立以来分位 {m["pctl_inception"]}%')
            if m.get("mdd_3y") is not None:
                position_bits.append(f'近3年最大回撤 {pct(m["mdd_3y"])}')
            position_bits.append(
                f'相对60日均线 <span style="{color(m.get("ma60_dev"))}">{pct(m.get("ma60_dev"))}</span>'
            )
            parts.append(f'<br>距历史最高 <span style="{color(m.get("from_high"))}">'
                         f'{pct(m.get("from_high"))}</span>　' + '　'.join(position_bits))
            if m.get("scale") is not None:
                parts.append(f'<br>规模 {m.get("scale")} 亿元（{m.get("scale_date")}'
                             + (f'，环比 {pct(m.get("scale_chg"))}' if m.get("scale_chg") is not None else "")
                             + '）')
        else:
            parts.append(f'<span style="color:{UP};">净值数据缺失：{esc(m["error"])}</span>')
        parts.append("</div>")

        # 解读
        blocks = [("位置与走势", n.get("position")),
                  ("短期（数日~数周）", n.get("short_term")),
                  ("长期（数季~数年）", n.get("long_term"))]
        txt = "".join(f'<div style="margin-top:8px;font-size:13px;line-height:1.75;">'
                      f'<b style="color:{NAVY};">{k}：</b>{esc(val)}</div>'
                      for k, val in blocks if val)
        if v.get("hint"):
            txt += (f'<div style="margin-top:8px;font-size:12px;color:{GREY};line-height:1.7;">'
                    f'机械提示：{esc(v["hint"])}</div>')
        stance = n.get("stance") if n.get("stance") in STANCE else None
        if stance and not (e and e.get("reliability") == "低"):
            sfg, sbg = STANCE[stance]
            txt += (f'<div style="margin-top:8px;font-size:13px;line-height:1.7;">'
                    f'<span style="background:{sfg};color:{sbg};font-weight:700;padding:1px 8px;'
                    f'border-radius:3px;">{esc(stance)}</span>'
                    f'　{esc(n.get("stance_reason") or "")}</div>')
        parts.append(txt)
        parts.append("</div>")
        out.append("".join(parts))
    return "".join(out)


def render_portfolio(rep, nar):
    p = rep.get("portfolio") or {}
    if not p.get("matrix") and not p.get("nav_matrix"):
        return ""

    def corr_table(items, title, note):
        if not items:
            return ""
        rows = []
        for it in items:
            c = it["corr"]
            tag = ""
            if c is not None and abs(c) >= 0.8:
                tag = f' <span style="color:{UP};font-size:11px;">高共同波动</span>'
            rows.append(f'<tr style="border-bottom:1px solid #eee;">'
                        f'<td style="padding:5px 4px;">{esc(it["a"])} × {esc(it["b"])}</td>'
                        f'<td style="padding:5px 4px;text-align:right;">{c if c is not None else "样本不足"}'
                        f'{tag}</td>'
                        f'<td style="padding:5px 4px;text-align:right;color:{GREY};font-size:10px;">{it["n"]}</td></tr>')
        return (f'<div style="font-size:12px;font-weight:700;color:{NAVY};margin:8px 0 4px;">{esc(title)}</div>'
                f'<table style="width:100%;border-collapse:collapse;font-size:11px;">'
                f'<tr style="background:#f2f3f5;color:#333;">'
                f'<th style="padding:5px 4px;text-align:left;">配对</th>'
                f'<th style="padding:5px 4px;text-align:right;">近90日相关性</th>'
                f'<th style="padding:5px 4px;text-align:right;">样本日</th></tr>'
                f'{"".join(rows)}</table>'
                f'<div style="font-size:10px;color:{GREY};margin-top:3px;">{esc(note)}</div>')

    tables = corr_table(p.get("matrix"), "代理风险因子相关性", "反映代理资产共同波动，不等于持仓重合。")
    tables += corr_table(p.get("nav_matrix"), "基金实际净值相关性", "基于共同净值披露日，仍不等于底层持仓重合。")
    extra = ""
    if p.get("concentration"):
        c = p["concentration"]
        extra += (f'<div style="font-size:12px;color:#333;margin-top:8px;">集中度 HHI '
                  f'{c["hhi"]}（{esc(c["label"])}）｜'
                  + "、".join(f'{esc(k)} {v}%' for k, v in c["weights"].items()) + "</div>")
    elif p.get("weight_note"):
        extra += f'<div style="font-size:11px;color:{GREY};margin-top:8px;">{esc(p["weight_note"])}</div>'
    if p.get("class_exposure"):
        extra += ('<div style="font-size:12px;color:#333;margin-top:4px;">类别敞口：'
                  + "、".join(f'{esc(k)} {v}%' for k, v in p["class_exposure"].items()) + "</div>")
    for w in p.get("warnings") or []:
        extra += (f'<div style="font-size:12px;color:{UP};margin-top:4px;">⚠️ {esc(w)}</div>')
    note = (nar or {}).get("portfolio_note")
    if note:
        extra += (f'<div style="font-size:13px;line-height:1.75;margin-top:8px;">{esc(note)}</div>')
    return tables + extra


def render_market(rep):
    items = [it for it in rep.get("market") or [] if it.get("pct") is not None]
    if not items:
        return ""
    cells = []
    for it in items:
        d20 = (f'<br><span style="color:{GREY};font-size:10px;">20日 {pct(it.get("d20"))}</span>'
               if it.get("d20") is not None else "")
        cells.append(f'<td style="padding:6px 8px;text-align:center;">'
                     f'<div style="font-size:11px;color:#555;">{esc(it["label"])}</div>'
                     f'<div style="font-size:13px;{color(it["pct"], True)}">{pct(it["pct"])}</div>'
                     f'{d20}</td>')
    return (f'<table style="width:100%;border-collapse:collapse;background:#fafbfc;'
            f'border:1px solid #e8eaee;border-radius:6px;">'
            f'<tr>{"".join(cells)}</tr></table>')


def render_html(rep, nar=None, title=None):
    date = rep.get("date") or common.today_str()
    head = (f'<div style="background:{NAVY};color:#fff;padding:18px 20px;">'
            f'<div style="font-size:20px;font-weight:700;">📊 {esc(title or rep.get("title") or "基金雷达简报")}</div>'
            f'<div style="font-size:13px;opacity:.85;margin-top:4px;">{esc(date)} · '
            f'{esc(rep.get("session_label") or "")} · 数据抓取 {esc(rep.get("generated_at"))}</div></div>')

    body = ['<div style="padding:16px 20px;">']
    body.append(render_overview(rep, nar))
    body.append(sec_head("①", "组合速览"))
    body.append(render_table(rep))
    market = render_market(rep)
    if market:
        body.append(f'<div style="margin-top:14px;">{market}</div>')
    body.append(sec_head("②", "逐只解读"))
    body.append(render_fund_cards(rep, nar))
    pf = render_portfolio(rep, nar)
    if pf:
        body.append(sec_head("③", "组合层面：风险因子是否同向"))
        body.append(pf)
    if rep.get("gaps"):
        body.append(sec_head("④", "数据缺口"))
        body.append('<ul style="font-size:12px;line-height:1.7;color:#555;margin:6px 0 0 18px;">'
                    + "".join(f"<li>{esc(g)}</li>" for g in rep["gaps"]) + "</ul>")
    body.append(sec_head("⑤", "口径与免责"))
    disc = (nar or {}).get("disclaimer") or ""
    body.append(
        f'<div style="font-size:11px;line-height:1.8;color:#666;">'
        f'净值与规模来自天天基金公开披露（A 股基金当晚更新，盘中看到的最新净值通常是前一交易日）；'
        f'代理标的实时行情来自腾讯/新浪公开行情；今日预估为「基金日涨跌 vs 代理日涨跌」滚动回归的机械输出，'
        f'含残差，仅供方向参考。<br>'
        f'<b>代理涨跌 ≠ 基金净值涨跌</b>：联接基金留有现金、有申赎与费率影响，实际净值会有偏离。'
        f'QDII 净值滞后 T+1~T+2，盘中代理反映的是隔夜海外市场。<br>'
        f'位置温度是「历史位置」而非估值高低，位置低不等于便宜。<br>'
        f'{esc(disc)}<br>'
        f'研究与学习辅助，不构成投资建议；基金有风险，投资须谨慎。'
        f'</div>')
    body.append("</div>")

    return (f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1.0">'
            f'<title>{esc(title or rep.get("title") or "基金雷达简报")} · {esc(date)}</title></head>'
            f'<body style="margin:0;padding:0;background:#f4f5f7;">'
            f'<div style="max-width:680px;margin:0 auto;background:#fff;'
            f'font-family:-apple-system,\'PingFang SC\',\'Microsoft YaHei\',sans-serif;color:#222;">'
            f'{head}{"".join(body)}</div></body></html>')


def main():
    ap = argparse.ArgumentParser(description="基金雷达 · HTML 简报渲染")
    ap.add_argument("--data", help="report.py 产出的 JSON，默认取 cache 下最新一份")
    ap.add_argument("--narrative", help="解读 JSON（可选）")
    ap.add_argument("--out", help="输出 HTML 路径，默认 cache/brief_日期.html")
    ap.add_argument("--title", help="覆盖标题")
    args = ap.parse_args()

    data_path = args.data
    if not data_path:
        cands = sorted(f for f in os.listdir(common.CACHE_DIR)
                       if f.startswith("portfolio_") and f.endswith(".json")) \
            if os.path.isdir(common.CACHE_DIR) else []
        if not cands:
            print("[FAIL] cache 下没有数据档案，请先跑 report.py")
            return 2
        data_path = os.path.join(common.CACHE_DIR, cands[-1])
    rep = common.load_json(data_path)
    if not rep:
        print(f"[FAIL] 读不到数据：{data_path}")
        return 2
    nar = common.load_json(args.narrative) if args.narrative else None
    html_txt = render_html(rep, nar, args.title)
    out = args.out or os.path.join(common.CACHE_DIR, f"brief_{rep.get('date') or common.today_str()}.html")
    common.save_text(out, html_txt)
    print(f"[OK] 已生成 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
