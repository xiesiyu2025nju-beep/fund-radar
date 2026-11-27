# -*- coding: utf-8 -*-
"""一条命令跑完「抓数据 → 资讯证据 → 渲染 HTML → （可选）发邮件」的完整链路。

给定时任务用：
  python run_daily.py --send

手动看一眼不发信：
  python run_daily.py

解读层（narrative）可选：如果存在 cache/narrative_YYYY-MM-DD.json（或 config/narrative.json），
会被自动读入；没有就只出数据版简报，不会报错。

资讯层默认生成 query_plan 并加载 cache/evidence_YYYY-MM-DD.json；只有已核验证据进入简报。
--discover-news 仅发现候选链接，不会把搜索摘要自动升级为证据。

退出码：0 成功（发信时代表邮件已发出）/ 2 配置或输入问题 / 3 发信失败 / 4 数据质量不足
"""
import os
import sys
import argparse

import common
import report as report_mod
import render_html
import send_mail
import news_context


def critical_data_gaps(rep):
    """返回会让默认邮件失去核心价值的数据质量问题。"""
    rows = rep.get("rows") or []
    problems = []
    if not rows or all(r.get("metrics", {}).get("error") for r in rows):
        problems.append("全部净值数据不可用")
    if not rows or all(not r.get("quote") for r in rows):
        problems.append("全部实时代理行情不可用")
    return problems


def main():
    ap = argparse.ArgumentParser(description="基金雷达 · 每日一键流程")
    ap.add_argument("--codes", nargs="*", help="只跑指定代码")
    ap.add_argument("--fresh", action="store_true", help="忽略净值缓存")
    ap.add_argument("--send", action="store_true", help="生成后直接发邮件")
    ap.add_argument("--to", help="收件邮箱（覆盖配置）")
    ap.add_argument("--subject", help="邮件主题，默认「基金雷达 · YYYY-MM-DD」")
    ap.add_argument("--config", help="指定自选清单")
    ap.add_argument("--no-market", action="store_true", help="跳过市场温度计（更快）")
    ap.add_argument("--allow-degraded-send", action="store_true",
                    help="即使核心数据源全部失败也允许发送（默认阻止）")
    ap.add_argument("--discover-news", action="store_true",
                    help="使用 Brave Search API 发现白名单候选；仍需打开原文核实")
    ap.add_argument("--skip-news", action="store_true", help="跳过资讯检索计划与证据加载")
    args = ap.parse_args()

    wl = common.load_watchlist(args.config)
    if not wl:
        print("[FAIL] 没找到自选清单：把 config/watchlist.example.json 复制成 "
              "config/watchlist.local.json 再改。")
        return 2
    errors, warnings = common.validate_watchlist(wl)
    for msg in warnings:
        print(f"[WARN] {msg}")
    if errors:
        for msg in errors:
            print(f"[FAIL] {msg}")
        return 2

    print("=== 1/4 抓数据 ===")
    rep = report_mod.build(wl, only=set(args.codes) if args.codes else None,
                           fresh=args.fresh, with_market=not args.no_market)
    stamp = rep["date"]
    md = report_mod.render_md(rep)
    mp = common.save_text(os.path.join(common.CACHE_DIR, f"portfolio_{stamp}.md"), md)
    jp = common.save_json(os.path.join(common.CACHE_DIR, f"portfolio_{stamp}.json"), rep)
    print(f"[OK] 数据档案：{mp}")
    print(f"[OK] 数据 JSON：{jp}")
    if rep.get("gaps"):
        print("[缺口] " + "；".join(rep["gaps"]))

    critical = critical_data_gaps(rep)
    if args.send and critical and not args.allow_degraded_send:
        print(f"[FAIL] {'；'.join(critical)}，已阻止发送空壳简报。"
              "如确认仍要发送，请显式加 --allow-degraded-send。")
        return 4

    evidence = None
    if not args.skip_news:
        print("=== 2/4 生成资讯检索计划 ===")
        evidence_path = os.path.join(common.CACHE_DIR, f"evidence_{stamp}.json")
        existing = common.load_json(evidence_path) or {}
        policy = news_context.load_policy()
        evidence = news_context.build_context(rep, wl, existing, policy)
        if args.discover_news:
            news_context.discover_brave(evidence, os.getenv("BRAVE_SEARCH_API_KEY"), policy)
        ev_errors, ev_warnings = news_context.validate_evidence(evidence, policy)
        news_context.update_coverage(evidence, rep)
        evidence["validation"] = {"errors": ev_errors, "warnings": ev_warnings}
        common.save_json(evidence_path, evidence)
        print(f"[OK] 证据文件：{evidence_path}")
        for msg in ev_warnings:
            print(f"[WARN] {msg}")
        for msg in ev_errors:
            print(f"[WARN] {msg}（无效条目不会支撑持仓提示）")

    print("=== 3/4 渲染简报 ===")
    nar = (common.load_json(os.path.join(common.CACHE_DIR, f"narrative_{stamp}.json"))
           or common.load_json(os.path.join(common.CONFIG_DIR, "narrative.json")))
    html_txt = render_html.render_html(rep, nar, evidence=evidence)
    out = os.path.join(common.CACHE_DIR, f"brief_{stamp}.html")
    common.save_text(out, html_txt)
    print(f"[OK] 简报：{out}" + ("" if nar else "（未找到 narrative，输出为数据版）"))

    if not args.send:
        print("=== 4/4 跳过发送（未加 --send）===")
        return 0

    print("=== 4/4 发送 ===")
    cfg = send_mail.load_config()
    subject = args.subject or f"基金雷达 · {stamp}"
    code = send_mail.send(html_txt, subject, cfg, args.to)
    if code != 0:
        print(f"[FAIL] 邮件未发出（退出码 {code}）。简报已留在 {out}，可直接打开查看。")
    return code


if __name__ == "__main__":
    sys.exit(main())
