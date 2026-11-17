# -*- coding: utf-8 -*-
"""体检：把「跑不起来 / 数据抓不到 / 邮件发不出」这三类问题一次性查清楚。

  python doctor.py

不会发信、不会写配置；会创建缓存目录并做一次临时写入探针。
"""
import os
import sys
import platform

import common

FAILURES = 0
WARNINGS = 0


def line(ok, text, hint=""):
    global FAILURES, WARNINGS
    if ok is False:
        FAILURES += 1
    elif ok is None:
        WARNINGS += 1
    mark = "✅" if ok is True else ("⚠️" if ok is None else "❌")
    print(f"{mark} {text}" + (f"\n   → {hint}" if hint and ok is not True else ""))


def main():
    print(f"=== 基金雷达 · 环境体检 ===")
    print(f"Python {sys.version.split()[0]} / {platform.system()} {platform.release()}")
    print(f"Skill 目录：{common.SKILL_DIR}")
    print("")

    # 1. 依赖
    dependency_ok = True
    try:
        import requests
        line(True, f"requests {requests.__version__}")
    except ImportError:
        dependency_ok = False
        line(False, "缺少 requests", "pip install -r requirements.txt")

    # 2. 目录
    try:
        os.makedirs(common.CACHE_DIR, exist_ok=True)
        probe = os.path.join(common.CACHE_DIR, ".write_test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        line(True, f"缓存目录可写：{common.CACHE_DIR}")
    except Exception as e:  # noqa: BLE001
        line(False, "缓存目录不可写", str(e))

    # 3. 净值源
    if dependency_ok:
        try:
            import funddata
            txt = common.http_text("https://fund.eastmoney.com/pingzhongdata/000001.js",
                                   referer="https://fund.eastmoney.com/", timeout=20)
            pz = funddata.parse_pingzhong(txt) if txt else None
            if pz and pz.get("name"):
                line(True, f"净值源（天天基金）可用：样例 {pz['name']}")
            else:
                line(False, "净值源不可达",
                     common.last_http_error() or "检查接口是否变更")
        except Exception as e:  # noqa: BLE001
            line(False, "净值源异常", str(e))
    else:
        line(None, "跳过净值源体检（缺少 requests）")

    # 4. 行情源
    if dependency_ok:
      try:
        import quotes
        q = quotes.quote("sh000300")
        line(True, f"行情源可用：沪深300 {q['pct']:+.2f}%（{q['source']}）") if q else line(
            False, "行情源不可达", "腾讯/新浪均失败，简报需改用搜索兜底")
        q2 = quotes.sina_quote("sh000001")
        line(True, "新浪备源可用") if q2 else line(None, "新浪备源不可用（仅影响降级）")
        k = quotes.kline("sh000300", 30)
        line(True, f"K 线可用（{len(k)} 根）") if len(k) >= 20 else line(
            False, "K 线不足", "预估模型需要至少 20 根日 K")
      except Exception as e:  # noqa: BLE001
        line(False, "行情源异常", str(e))
    else:
        line(None, "跳过行情与 K 线体检（缺少 requests）")

    # 5. 清单
    wl = common.load_watchlist()
    if wl:
        n = len(wl.get("holdings") or [])
        line(True, f"自选清单：{n} 只（{wl.get('_path')}）")
        errors, warnings = common.validate_watchlist(wl)
        for msg in errors:
            line(False, f"清单错误：{msg}")
        for msg in warnings:
            line(None, f"清单提示：{msg}")
        if dependency_ok:
            import quotes
            proxies = [h.get("proxy") for h in (wl.get("holdings") or []) if h.get("proxy")]
            live = quotes.tencent_batch(proxies)
            for proxy in proxies:
                if proxy not in live and not quotes.sina_quote(proxy):
                    line(None, f"代理 {proxy} 实时行情不可用，请更换或核对代码")
                    continue
                k = quotes.kline(proxy, 30)
                if len(k) < 20:
                    line(None, f"代理 {proxy} K线不足（{len(k)}根），无法稳定回归")
    else:
        line(False, "没有自选清单", "cp config/watchlist.example.json config/watchlist.local.json")

    # 6. 邮件
    import send_mail
    cfg = send_mail.load_config()
    mail_user = cfg.get("user")
    mail_auth = cfg.get("authcode")
    mail_to = cfg.get("to") or mail_user
    if mail_user and mail_auth:
        line(True, f"邮件通道已配置：{mail_user} → {mail_to}"
                   f"（{cfg.get('host')}:{cfg.get('port')}）")
    else:
        line(None, "邮件通道未配置（不影响看简报）",
             "先保存非敏感邮箱配置，再通过 FUND_RADAR_SMTP_AUTHCODE 提供授权码")

    print(f"\n体检完成：{FAILURES} 项失败，{WARNINGS} 项提示。"
          "研究与学习辅助，不构成投资建议。")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
