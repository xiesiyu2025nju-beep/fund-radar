# -*- coding: utf-8 -*-
"""位置估值（price-based valuation）：不看 PE，看「这只基金现在处在自己历史的什么位置」。

为什么不直接用 PE/PB：
  - 场外基金没有统一的估值口径；指数 PE 依赖付费或不稳定数据源，公开接口经常失效；
  - 基金净值本身已经包含分红、费率、申赎影响，用「累计净值分位 + 回撤 + 距高点 + 均线偏离」
    得到的「位置」对实际操作更直接，且完全可复现。
所以本模块给出的是**位置温度**，不是「便宜/贵」的绝对判断。
位置低 ≠ 便宜：下跌趋势里分位会一路走低，「低」可能只是跌得久。

温度构成（0~100，越高越接近历史高位）：
    0.60 * 近3年净值分位 + 0.25 * 近1年净值分位 + 0.15 * (100 + 距历史高点)
分档：<20 低位 / 20-40 偏低 / 40-60 中性 / 60-80 偏高 / >80 高位
"""
BUCKETS = [
    (20, "低位"),
    (40, "偏低"),
    (60, "中性"),
    (80, "偏高"),
    (101, "高位"),
]


def _wavg(items):
    """items: [(value, weight)]，跳过 None 并重新归一化。"""
    items = [(v, w) for v, w in items if v is not None]
    if not items:
        return None
    tw = sum(w for _, w in items)
    return sum(v * w for v, w in items) / tw


def trend_label(d20, d60):
    d20 = d20 if d20 is not None else 0
    d60 = d60 if d60 is not None else 0
    if d20 > 2 and d60 > 5:
        return "上行"
    if d20 < -2 and d60 < -5:
        return "下行"
    if d20 > 0 and d60 < -5:
        return "下行中的反弹"
    if d20 < 0 and d60 > 5:
        return "上行中的回调"
    return "震荡"


def temperature(m):
    """m 为 funddata.analyze() 的输出。"""
    score = _wavg([
        (m.get("pctl_3y"), 0.60),
        (m.get("pctl_1y"), 0.25),
        (100 + m["from_high"] if m.get("from_high") is not None else None, 0.15),
    ])
    if score is None:
        return {"score": None, "bucket": "未知", "trend": "未知", "hint": ""}
    score = max(0.0, min(100.0, score))
    bucket = next(name for limit, name in BUCKETS if score < limit)
    trend = trend_label(m.get("d20"), m.get("d60"))
    return {
        "score": round(score, 1),
        "bucket": bucket,
        "trend": trend,
        "hint": staging_hint(bucket, trend),
    }


def staging_hint(bucket, trend):
    """机械的分批节奏提示（不是买卖指令）。"""
    if bucket == "低位":
        if trend in ("下行", "下行中的反弹"):
            return "位置低但趋势仍向下，属「接落刀」区间；若参与宜极小额度试仓并等企稳信号"
        return "低位且趋势改善，可用分批方式建立仓位，单次不超过计划额度的 1/3"
    if bucket == "偏低":
        if trend == "下行":
            return "偏低但仍在走弱，宜放缓节奏、拉长分批间隔"
        return "偏低区间，可维持既有定投/分批节奏，不必急于加码"
    if bucket == "中性":
        return "位置中性，按既定计划执行最稳妥，不因单日涨跌改变节奏"
    if bucket == "偏高":
        if trend in ("上行", "上行中的回调"):
            return "偏高但趋势未破，持有为主；新增仓位宜克制，别追高"
        return "偏高且动能减弱，新增需谨慎，优先考虑降低单只集中度"
    return "高位区间，追高的赔率不佳；若仓位过重，可考虑分批降低敞口（非指令）"


def valuation_block(m):
    """组装成可写进简报/JSON 的一段。"""
    return {
        "score": m.get("score"),
        "bucket": m.get("bucket"),
        "trend": m.get("trend"),
        "hint": m.get("hint"),
        "pctl_3y": m.get("pctl_3y"),
        "pctl_1y": m.get("pctl_1y"),
        "from_high": m.get("from_high"),
        "mdd": m.get("mdd"),
        "mdd_3y": m.get("mdd_3y"),
        "ma60_dev": m.get("ma60_dev"),
    }
