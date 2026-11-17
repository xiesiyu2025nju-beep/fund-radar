# -*- coding: utf-8 -*-
"""历史位置温度：不看 PE，只描述「这只基金现在处在自己历史的什么位置」。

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
    """机械风险提示，只描述状态，不给仓位或买卖指令。"""
    if bucket == "低位":
        if trend in ("下行", "下行中的反弹"):
            return "位置低但趋势仍向下，低位不等于企稳；重点观察趋势何时停止恶化"
        return "低位且趋势改善，可结合既定计划继续观察确认，不因单一分位采取行动"
    if bucket == "偏低":
        if trend == "下行":
            return "偏低但仍在走弱，历史位置与趋势信号相互矛盾"
        return "偏低且未继续恶化，可按既定观察框架跟踪"
    if bucket == "中性":
        return "位置中性，趋势信息更重要；不因单日波动改变风险判断"
    if bucket == "偏高":
        if trend in ("上行", "上行中的回调"):
            return "偏高但趋势未破，重点关注趋势转弱和集中度变化"
        return "偏高且动能减弱，组合风险上升，需复核单只与同类资产集中度"
    return "高位区间，对回撤更敏感；需重点复核风险承受能力与组合集中度"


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
