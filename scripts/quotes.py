# -*- coding: utf-8 -*-
"""行情层：跟踪标的的盘中实时涨跌 + 日 K 线。

数据源优先级：
  1. 腾讯 qt.gtimg.cn（批量、快、字段全）
  2. 新浪 hq.sinajs.cn（备源，腾讯失败时自动降级）
  3. K 线：腾讯 web.ifzq.gtimg.cn -> 新浪 getKLineData

为什么不用天天基金估值接口：该接口已多次改版/返回 404，且无法给出代理标的与模型诊断。
为什么不用东方财富 push2：在部分网络/代理环境下间歇性被拦，稳定性不如上两者。

重要口径：代理标的的盘中涨跌 ≠ 基金净值涨跌（联接基金留有现金、有申赎与费率影响）。
"""
import time

import common


# ------------------------------ 实时行情 ------------------------------
def tencent_batch(codes):
    """批量取腾讯行情 -> {code: {name, price, prev_close, pct, time, source}}"""
    if not codes:
        return {}
    r = common.http_get("https://qt.gtimg.cn/q=" + ",".join(codes),
                        referer="https://gu.qq.com/", encoding="gbk", timeout=10)
    out = {}
    if r is None:
        return out
    for line in r.text.strip().split(";"):
        if "=" not in line:
            continue
        key = line.split("=")[0].replace("v_", "").strip()
        parts = line.split('"')
        if len(parts) < 2 or not parts[1]:
            continue
        f = parts[1].split("~")
        if len(f) < 6:
            continue
        try:
            price, prev = float(f[3]), float(f[4])
            if prev <= 0:
                continue
            out[key] = {
                "source": "腾讯行情",
                "name": f[1],
                "price": price,
                "prev_close": prev,
                "pct": round((price / prev - 1) * 100, 2),
                "time": f[30] if len(f) > 30 else "",
            }
        except Exception:  # noqa: BLE001
            continue
    return out


def sina_quote(code):
    r = common.http_get(f"https://hq.sinajs.cn/list={code}",
                        referer="https://finance.sina.com.cn/", encoding="gbk", timeout=10)
    if r is None:
        return None
    try:
        f = r.text.split('"')[1].split(",")
        if len(f) < 6:
            return None
        name, prev, price = f[0], float(f[2]), float(f[3])
        if prev <= 0:
            return None
        return {
            "source": "新浪行情",
            "name": name,
            "price": price,
            "prev_close": prev,
            "pct": round((price / prev - 1) * 100, 2),
            "time": f"{f[30]} {f[31]}" if len(f) > 31 else "",
        }
    except Exception:  # noqa: BLE001
        return None


def quote(code):
    """单只实时行情，腾讯失败降级新浪；都失败返回 None（上层应改用搜索兜底）。"""
    q = tencent_batch([code]).get(code)
    return q or sina_quote(code)


# ------------------------------ 日 K 线 ------------------------------
def kline_tencent(code, n=90):
    d = common.http_json(
        f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,{n},qfq",
        referer="https://gu.qq.com/", timeout=15)
    if not d:
        return []
    try:
        node = (d.get("data") or {}).get(code) or {}
        rows = node.get("qfqday") or node.get("day") or []
        return [(row[0], float(row[2])) for row in rows if len(row) >= 3]
    except Exception:  # noqa: BLE001
        return []


def kline_sina(code, n=90):
    """新浪日 K 备源（仅 A 股/指数代码可用）。"""
    sym = code
    d = common.http_json(
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen={n}",
        referer="https://finance.sina.com.cn/", timeout=15)
    if not d or not isinstance(d, list):
        return []
    out = []
    for row in d:
        try:
            out.append((row["day"], float(row["close"])))
        except Exception:  # noqa: BLE001
            continue
    return out


def kline(code, n=90):
    k = kline_tencent(code, n)
    if len(k) < 30 and not code.startswith("hk"):
        k2 = kline_sina(code, n)
        if len(k2) > len(k):
            k = k2
    return k


def returns_map(series):
    """[(date, close)] -> {date: pct}"""
    out = {}
    for i in range(1, len(series)):
        d, v = series[i]
        prev = series[i - 1][1]
        if prev:
            out[d] = (v / prev - 1) * 100
    return out


# ------------------------------ 市场驱动指标 ------------------------------
DEFAULT_MARKET = [
    ("sh000001", "上证指数", False),
    ("sh000300", "沪深300", True),
    ("sz399006", "创业板指", False),
    ("sh000922", "中证红利", True),
    ("hkHSI", "恒生指数", True),
    ("hkHSTECH", "恒生科技", False),
    ("sh513500", "标普500ETF", True),
    ("sh518880", "黄金ETF(华安)", False),
    ("sh511260", "十年国债ETF", False),
]


def market_snapshot(specs=None, with_d20=True):
    """市场温度计：一组关键指数的当日涨跌，部分带近20日。"""
    specs = specs or DEFAULT_MARKET
    quotes = tencent_batch([c for c, _, _ in specs])
    items = []
    for code, label, want_d20 in specs:
        row = {"code": code, "label": label, "pct": None}
        q = quotes.get(code)
        if q:
            row.update({"pct": q["pct"], "price": q["price"], "time": q["time"],
                        "source": q["source"]})
        if with_d20 and want_d20:
            k = kline(code, 30)
            if len(k) >= 21:
                row["d20"] = round((k[-1][1] / k[-21][1] - 1) * 100, 2)
            time.sleep(0.3)
        items.append(row)
    return items
