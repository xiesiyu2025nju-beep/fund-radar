# -*- coding: utf-8 -*-
"""体检：把「跑不起来 / 数据抓不到 / 邮件发不出」这三类问题一次性查清楚。

  python doctor.py

只读不改，不会发信、不会写配置。
"""
import os
import sys
import platform

import common


def line(ok, text, hint=""):
    mark = "✅" if ok is True else ("⚠️" if ok is None else "❌")
    print(f"{mark} {text}" + (f"\n   → {hint}" if hint and ok is not True else ""))


def main():
    print(f"=== 基金雷达 · 环境体检 ===")
    print(f"Python {sys.version.split()[0]} / {platform.system()} {platform.release()}")
    print(f"Skill 目录：{common.SKILL_DIR}")
    print("")

    # 1. 依赖
    try:
        import requests
        line(True, f"requests {requests.__version__}")
    except ImportError:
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
    try:
        import funddata
        pz = funddata.fetch_pingzhong("000001")
        if pz and pz.get("name"):
            line(True, f"净值源（天天基金）可用：样例 {pz['name']}")
        else:
            line(False, "净值源不可达", "检查网络/代理；天天基金 pingzhongdata 接口是否变更")
    except Exception as e:  # noqa: BLE001
        line(False, "净值源异常", str(e))

    # 4. 行情源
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

    # 5. 清单
    wl = common.load_watchlist()
    if wl:
        n = len(wl.get("holdings") or [])
        line(True, f"自选清单：{n} 只（{wl.get('_path')}）")
        for h in (wl.get("holdings") or []):
            if not h.get("proxy"):
                line(None, f"{h.get('code')} 未配置 proxy，将无法做实时与预估")
    else:
        line(False, "没有自选清单", "cp config/watchlist.example.json config/watchlist.local.json")

    # 6. 邮件
    cfg = {}
    if os.path.exists(send_mail_path := os.path.join(common.SKILL_DIR, ".mail_config.json")):
        import json
        try:
            with open(send_mail_path, "r", encoding="utf-8") as f:
                cfg = json.load(f) or {}
        except Exception:  # noqa: BLE001
            cfg = {}
    if cfg.get("user") and cfg.get("authcode"):
        line(True, f"邮件通道已配置：{cfg.get('user')} → {cfg.get('to') or cfg.get('user')}"
                   f"（{cfg.get('host')}:{cfg.get('port')}）")
    else:
        line(None, "邮件通道未配置（不影响看简报）",
             "python send_mail.py --save-config --user 你的邮箱 --authcode 授权码 --to 收件邮箱")

    print("\n体检完成。研究与学习辅助，不构成投资建议。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
