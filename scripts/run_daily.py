# -*- coding: utf-8 -*-
"""一条命令跑完「抓数据 → 渲染 HTML → （可选）发邮件」的完整链路。

给定时任务用：
  python run_daily.py --send

手动看一眼不发信：
  python run_daily.py

解读层（narrative）可选：如果存在 cache/narrative_YYYY-MM-DD.json（或 config/narrative.json），
会被自动读入；没有就只出数据版简报，不会报错。

退出码：0 成功（发信时代表邮件已发出）/ 2 配置或输入问题 / 3 发信失败
"""
import os
import sys
import argparse

import common
import report as report_mod
import render_html
import send_mail


def main():
    ap = argparse.ArgumentParser(description="基金雷达 · 每日一键流程")
    ap.add_argument("--codes", nargs="*", help="只跑指定代码")
    ap.add_argument("--fresh", action="store_true", help="忽略净值缓存")
    ap.add_argument("--send", action="store_true", help="生成后直接发邮件")
    ap.add_argument("--to", help="收件邮箱（覆盖配置）")
    ap.add_argument("--subject", help="邮件主题，默认「基金雷达 · YYYY-MM-DD」")
    ap.add_argument("--config", help="指定自选清单")
    ap.add_argument("--no-market", action="store_true", help="跳过市场温度计（更快）")
    args = ap.parse_args()

    wl = common.load_watchlist(args.config)
    if not wl:
        print("[FAIL] 没找到自选清单：把 config/watchlist.example.json 复制成 "
              "config/watchlist.local.json 再改。")
        return 2

    print("=== 1/3 抓数据 ===")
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

    print("=== 2/3 渲染简报 ===")
    nar = (common.load_json(os.path.join(common.CACHE_DIR, f"narrative_{stamp}.json"))
           or common.load_json(os.path.join(common.CONFIG_DIR, "narrative.json")))
    html_txt = render_html.render_html(rep, nar)
    out = os.path.join(common.CACHE_DIR, f"brief_{stamp}.html")
    common.save_text(out, html_txt)
    print(f"[OK] 简报：{out}" + ("" if nar else "（未找到 narrative，输出为数据版）"))

    if not args.send:
        print("=== 3/3 跳过发送（未加 --send）===")
        return 0

    print("=== 3/3 发送 ===")
    cfg = send_mail.load_config()
    subject = args.subject or f"基金雷达 · {stamp}"
    code = send_mail.send(html_txt, subject, cfg, args.to)
    if code != 0:
        print(f"[FAIL] 邮件未发出（退出码 {code}）。简报已留在 {out}，可直接打开查看。")
    return code


if __name__ == "__main__":
    sys.exit(main())
