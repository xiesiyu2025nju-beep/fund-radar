# -*- coding: utf-8 -*-
"""把数据档案 + 人工/AI 写的解读，渲染成一封邮件安全的 HTML 简报。

为什么单独做渲染器：手写 HTML 每次都要重排样式、容易漏字段、也容易把数字抄错。
这里只做两件事——**数据部分全部来自 report.py 的 JSON**，**解读部分全部来自 narrative.json**，
两者分离，谁出错一眼能看出来。

narrative.json 结构（全部可选，缺哪块就跳过哪块）：
{
  "overview": "一句话概览",
  "timing_note": "本轮数据时点与适用场景",
  "market_story": "今日市场主线与资产间风格切换",
  "next_watch": "组合下一观察节点",
  "per_fund": {
    "000218": {
      "position": "位置与走势点评",
      "drivers": "当日驱动因素与方向",
      "short_term": "短期(数日~数周)主导变量",
      "long_term":  "长期(数季~数年)底层逻辑",
      "logic_chain": "从事件到基金影响的推演链",
      "watch_next": "下一步看什么信号",
      "decision": {
        "now": "现阶段动作",
        "reasons": ["最多两条决定性理由"],
        "improve_if": "改善条件",
        "worsen_if": "恶化条件",
        "avoid": "当前避免"
      },
      "stance": "偏谨慎/中性/偏积极",
      "stance_reason": "给出倾向的依据",
      "action": "五种条件式提示之一",
      "action_evidence_ids": ["ev-已核验证据ID"]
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


def render_context_boxes(rep, nar):
    """补充时点、市场主线与下一观察节点，不把它们挤进一句话概览。"""
    nar = nar or {}
    timing = nar.get("timing_note")
    if not timing and "收盘后" in str(rep.get("session_label") or ""):
        timing = "本轮使用当日收盘行情，只用于收盘后复盘与下一交易日准备，不回填为盘中可得信息。"
    items = [
        ("时点说明", timing, "#fff8e8", "#b78622"),
        ("今日市场主线", nar.get("market_story"), "#f5f8fc", "#315a9a"),
        ("下一观察节点", nar.get("next_watch"), "#f5f8fc", "#315a9a"),
    ]
    out = []
    for label, value, bg, border in items:
        if value:
            out.append(
                f'<div style="font-size:12px;line-height:1.75;color:#333;background:{bg};'
                f'border-left:3px solid {border};padding:8px 12px;margin-top:7px;">'
                f'<b>{label}：</b>{esc(value)}</div>'
            )
    return "".join(out)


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


def _verified_evidence(evidence, code):
    return [it for it in (evidence or {}).get("items") or []
            if it.get("status") == "verified" and it.get("display_eligible")
            and (code in (it.get("fund_codes") or []) or "*" in (it.get("fund_codes") or []))]


def _render_evidence(items):
    if not items:
        return (f'<div style="margin-top:8px;font-size:11px;color:{GREY};line-height:1.6;">'
                f'资讯证据：未检索到已核验的可靠信息；不使用搜索摘要或低质量来源补齐。</div>')
    rows = []
    for it in items:
        url = str(it.get("url") or "")
        if not url.startswith(("https://", "http://")):
            continue
        rows.append(
            f'<li style="margin:4px 0;"><a href="{html.escape(url, quote=True)}" '
            f'style="color:#315a9a;text-decoration:none;">{esc(it.get("title") or url)}</a>'
            f' <span style="color:{GREY};">[{esc(it.get("source_tier"))} · '
            f'{esc(it.get("publisher"))} · {esc(it.get("published_at"))}]</span><br>'
            f'{esc(it.get("claim"))}</li>')
    if not rows:
        return ""
    return (f'<div style="margin-top:8px;font-size:11px;line-height:1.6;">'
            f'<b style="color:{NAVY};">资讯证据：</b><ul style="margin:3px 0 0 18px;padding:0;">'
            f'{"".join(rows)}</ul></div>')


def _render_action(n, evidence_items):
    allowed = {"继续观察", "维持既定计划", "暂缓新增", "复核组合集中度", "等待事件落地"}
    action = n.get("action")
    if action not in allowed:
        return (f'<div style="margin-top:8px;font-size:11px;color:{GREY};">'
                f'持仓提示（非投资指令）：本次未形成；缺少已核验证据或个体仓位、成本、期限与风险信息。</div>')
    evidence_ids = set(n.get("action_evidence_ids") or [])
    eligible = [it for it in evidence_items
                if it.get("id") in evidence_ids and it.get("recommendation_eligible")]
    if not eligible:
        return (f'<div style="margin-top:8px;font-size:11px;color:{GREY};">'
                f'持仓提示（非投资指令）未展示：缺少满足来源与交叉核验要求的证据。</div>')
    decision = n.get("decision") if isinstance(n.get("decision"), dict) else {}
    now = decision.get("now") or n.get("action_reason") or action
    reasons = decision.get("reasons") or []
    if isinstance(reasons, str):
        reasons = [reasons]
    reasons = [str(x) for x in reasons if x][:2]
    detail = ""
    if reasons:
        detail += (f'<div style="margin-top:5px;"><b>为什么：</b>'
                   + "；".join(esc(x) for x in reasons) + "。</div>")
    improve_if = decision.get("improve_if")
    worsen_if = decision.get("worsen_if") or n.get("invalidation")
    avoid = decision.get("avoid")
    if improve_if:
        detail += f'<div style="margin-top:3px;"><b>改善条件：</b>{esc(improve_if)}</div>'
    if worsen_if:
        detail += f'<div style="margin-top:3px;"><b>恶化条件：</b>{esc(worsen_if)}</div>'
    if avoid:
        detail += f'<div style="margin-top:3px;"><b>当前避免：</b>{esc(avoid)}</div>'
    return (f'<div style="margin-top:9px;padding:9px 11px;background:#fff8e8;'
            f'border-left:3px solid #b78622;font-size:13px;line-height:1.7;">'
            f'<b>现阶段动作：{esc(now)}</b>'
            f'{detail}<div style="margin-top:4px;font-size:10px;color:{GREY};">'
            f'依据：{len(eligible)} 条已核验证据，详见上方来源。</div></div>')


def render_fund_cards(rep, nar, evidence=None):
    pf = (nar or {}).get("per_fund") or {}
    out = []
    for r in rep["rows"]:
        hh, m, q, e, v = r["holding"], r["metrics"], r["quote"], r["estimate"], r["valuation"]
        code = hh.get("code")
        n = pf.get(code) or {}
        evidence_items = _verified_evidence(evidence, code)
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
                  ("当日驱动", n.get("drivers")),
                  ("短期（数日~数周）", n.get("short_term") or
                   "本次未生成短期解读；需核验最新事件、市场变量和下一观察节点。"),
                  ("长期（数季~数年）", n.get("long_term") or
                   "本次未生成长期解读；需结合正式定期报告、底层资产与结构性驱动。"),
                  ("逻辑链（推演）", n.get("logic_chain")),
                  ("下一步观察", n.get("watch_next"))]
        txt = "".join(f'<div style="margin-top:8px;font-size:13px;line-height:1.75;">'
                      f'<b style="color:{NAVY};">{k}：</b>{esc(val)}</div>'
                      for k, val in blocks if val)
        if v.get("hint"):
            txt += (f'<div style="margin-top:8px;font-size:12px;color:{GREY};line-height:1.7;">'
                    f'机械提示：{esc(v["hint"])}</div>')
        stance = n.get("stance") if n.get("stance") in STANCE else None
        if stance and not n.get("decision") and not (e and e.get("reliability") == "低"):
            sfg, sbg = STANCE[stance]
            txt += (f'<div style="margin-top:8px;font-size:13px;line-height:1.7;">'
                    f'<span style="background:{sfg};color:{sbg};font-weight:700;padding:1px 8px;'
                    f'border-radius:3px;">{esc(stance)}</span>'
                    f'　{esc(n.get("stance_reason") or "")}</div>')
        if evidence is not None:
            txt += _render_evidence(evidence_items)
        txt += _render_action(n, evidence_items)
        parts.append(txt)
        parts.append("</div>")
        out.append("".join(parts))
    return "".join(out)


def render_watchlist(rep, nar):
    """把逐只卡片里的下一观察条件汇总，提升决策可读性但不重复买卖提示。"""
    pf = (nar or {}).get("per_fund") or {}
    rows = []
    for r in rep.get("rows") or []:
        hh = r.get("holding") or {}
        n = pf.get(hh.get("code")) or {}
        watch = n.get("watch_next")
        if not watch:
            continue
        decision = n.get("decision") if isinstance(n.get("decision"), dict) else {}
        stance = decision.get("now") or (n.get("stance") if n.get("stance") in STANCE else "未给倾向")
        rows.append(
            f'<tr style="border-bottom:1px solid #eee;">'
            f'<td style="padding:6px 5px;white-space:nowrap;">{esc(hh.get("short") or hh.get("name"))}</td>'
            f'<td style="padding:6px 5px;white-space:nowrap;">{esc(stance)}</td>'
            f'<td style="padding:6px 5px;line-height:1.6;">{esc(watch)}</td></tr>'
        )
    if not rows:
        return ""
    return (f'<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;'
            f'font-size:11px;min-width:560px;"><tr style="background:#f2f3f5;color:#333;">'
            f'<th style="padding:6px 5px;text-align:left;">基金</th>'
            f'<th style="padding:6px 5px;text-align:left;">当前判断</th>'
            f'<th style="padding:6px 5px;text-align:left;">下一观察节点</th></tr>'
            f'{"".join(rows)}</table></div>')


def render_portfolio(rep, nar):
    p = rep.get("portfolio") or {}
    if not p.get("matrix") and not p.get("nav_matrix"):
        return ""

    def strongest_positive(items):
        valid = [it for it in (items or []) if it.get("corr") is not None and it.get("corr") > 0]
        return max(valid, key=lambda it: it["corr"]) if valid else None

    proxy_top = strongest_positive(p.get("matrix"))
    nav_top = strongest_positive(p.get("nav_matrix"))
    bits = []
    if proxy_top:
        bits.append(f'代理层为{proxy_top["a"]}与{proxy_top["b"]}（{proxy_top["corr"]}）')
    if nav_top:
        bits.append(f'实际净值层为{nav_top["a"]}与{nav_top["b"]}（{nav_top["corr"]}）')

    note = (nar or {}).get("portfolio_note")
    out = []
    if note:
        out.append(f'<div style="font-size:13px;line-height:1.75;">{esc(note)}</div>')
    if bits:
        weight_note = p.get("weight_note") or "集中度按已配置权重计算"
        weight_tail = f'；{esc(weight_note)}' if "等权" not in str(note or "") else ""
        out.append(
            f'<div style="font-size:12px;line-height:1.75;color:#555;margin-top:6px;">'
            f'近90日正相关最高的组合：{"；".join(esc(x) for x in bits)}。'
            f'相关性只表示近期共同波动，不等于底层持仓重合{weight_tail}。</div>'
        )
    for w in p.get("warnings") or []:
        out.append(f'<div style="font-size:12px;color:{UP};margin-top:4px;">⚠️ {esc(w)}</div>')
    return "".join(out)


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


def render_html(rep, nar=None, title=None, evidence=None):
    if evidence:
        # 独立调用 render_html.py 时也执行同一套来源与字段校验，避免绕过证据闸门。
        import news_context
        news_context.validate_evidence(evidence)
    date = rep.get("date") or common.today_str()
    head = (f'<div style="background:{NAVY};color:#fff;padding:18px 20px;">'
            f'<div style="font-size:20px;font-weight:700;">📊 {esc(title or rep.get("title") or "基金雷达简报")}</div>'
            f'<div style="font-size:13px;opacity:.85;margin-top:4px;">{esc(date)} · '
            f'{esc(rep.get("session_label") or "")} · 数据抓取 {esc(rep.get("generated_at"))}</div></div>')

    body = ['<div style="padding:16px 20px;">']
    body.append(render_overview(rep, nar))
    body.append(render_context_boxes(rep, nar))
    body.append(sec_head("①", "组合速览"))
    body.append(render_table(rep))
    market = render_market(rep)
    if market:
        body.append(f'<div style="margin-top:14px;">{market}</div>')
    body.append(sec_head("②", "逐只解读"))
    body.append(render_fund_cards(rep, nar, evidence))
    section_no = 3
    watchlist = render_watchlist(rep, nar)
    if watchlist:
        body.append(sec_head(f"{section_no}.", "观察清单"))
        body.append(watchlist)
        section_no += 1
    pf = render_portfolio(rep, nar)
    if pf:
        body.append(sec_head(f"{section_no}.", "组合层面：风险因子是否同向"))
        body.append(pf)
        section_no += 1
    if rep.get("gaps"):
        body.append(sec_head(f"{section_no}.", "数据缺口"))
        body.append('<ul style="font-size:12px;line-height:1.7;color:#555;margin:6px 0 0 18px;">'
                    + "".join(f"<li>{esc(g)}</li>" for g in rep["gaps"]) + "</ul>")
        section_no += 1
    body.append(sec_head(f"{section_no}.", "口径与免责"))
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
    ap.add_argument("--evidence", help="资讯证据 JSON（可选，只渲染 status=verified）")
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
    evidence = common.load_json(args.evidence) if args.evidence else None
    html_txt = render_html(rep, nar, args.title, evidence)
    out = args.out or os.path.join(common.CACHE_DIR, f"brief_{rep.get('date') or common.today_str()}.html")
    common.save_text(out, html_txt)
    print(f"[OK] 已生成 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
