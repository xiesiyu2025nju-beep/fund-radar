# -*- coding: utf-8 -*-
"""今日预估：用「基金日涨跌 vs 代理标的日涨跌」的滚动一元回归，把代理标的的盘中涨跌
映射成基金的当日预估涨跌，并给出区间与可信度。

模型（写进简报时照抄这段口径）：
    r_fund(t) = alpha + beta * r_proxy(t) + e(t)
  取最近 W 个共同披露日（默认 60）做 OLS，得到 beta、相关系数 corr、残差标准差 sigma；
  今日预估 = alpha + beta * 代理标的当日实时涨跌；
  参考带 = 预估 ± 1.28*预测标准误（正态近似下约 80%）。

能信到什么程度，看三个数：
  corr      —— 代理是否真的代表这只基金（指数基金通常 >0.95，主动基金可能只有 0.6~0.9）
  sigma     —— 回归解释不掉的日波动，区间宽度直接由它决定
  lag       —— 净值与代理是否同日对齐（QDII 常错位 1~2 个交易日，模型必须打折）

本模型是纯机械拟合，不预测未来、不含任何主观判断。研究与学习辅助，非投资建议。
"""
import math

import common
import quotes


def _pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    vx = math.sqrt(sum((a - mx) ** 2 for a in xs))
    vy = math.sqrt(sum((b - my) ** 2 for b in ys))
    if vx == 0 or vy == 0:
        return None
    return cov / (vx * vy)


def _pairs(fund_ret, proxy_ret, lag=0):
    """按日期对齐，lag>0 表示代理领先基金 lag 个交易日。"""
    pdate = sorted(proxy_ret)
    idx = {d: i for i, d in enumerate(pdate)}
    out = []
    for d, fr in fund_ret.items():
        if d not in idx:
            continue
        j = idx[d] - lag
        if 0 <= j < len(pdate):
            out.append((proxy_ret[pdate[j]], fr))
    return out


def _predict_from_pairs(pairs, x0):
    """用训练样本拟合 OLS，并返回单点预测及约80%预测参考带。"""
    if len(pairs) < 3:
        return None
    xs = [a for a, _ in pairs]
    ys = [b for _, b in pairs]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((a - mx) ** 2 for a in xs)
    if sxx == 0:
        return None
    beta = sum((a - mx) * (b - my) for a, b in pairs) / sxx
    alpha = my - beta * mx
    resid = [b - (alpha + beta * a) for a, b in pairs]
    sigma = math.sqrt(sum(r ** 2 for r in resid) / max(n - 2, 1))
    pred = alpha + beta * x0
    pred_se = sigma * math.sqrt(1 + 1 / n + (x0 - mx) ** 2 / sxx)
    band = 1.28155 * pred_se
    return pred, pred - band, pred + band


def _rolling_backtest(pairs, max_tests=20, min_train=20):
    """逐点向前回测；每次只用预测点之前的数据，避免样本内自证。"""
    if len(pairs) < min_train + 3:
        return None
    start = max(min_train, len(pairs) - max_tests)
    errors, covered, directions = [], 0, 0
    for i in range(start, len(pairs)):
        fit = _predict_from_pairs(pairs[:i], pairs[i][0])
        if not fit:
            continue
        pred, low, high = fit
        actual = pairs[i][1]
        errors.append(abs(actual - pred))
        covered += int(low <= actual <= high)
        directions += int((pred >= 0) == (actual >= 0))
    n = len(errors)
    if not n:
        return None
    return {
        "n": n,
        "mae": round(sum(errors) / n, 3),
        "direction_accuracy": round(directions / n, 3),
        "band_coverage": round(covered / n, 3),
    }


def estimate(fund_series, proxy_kline, proxy_pct, window=60, min_pairs=15):
    """fund_series: [(ts, 累计净值)]；proxy_kline: [(date, close)]；proxy_pct: 代理当日实时涨跌%。"""
    if not fund_series or not proxy_kline or proxy_pct is None:
        return None
    fr = quotes.returns_map([(common.fmt_ts(ts), v) for ts, v in fund_series])
    pr = quotes.returns_map(proxy_kline)
    pairs = _pairs(fr, pr)[-window:]
    if len(pairs) < min_pairs:
        return None

    xs = [a for a, _ in pairs]
    ys = [b for _, b in pairs]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    varx = sum((a - mx) ** 2 for a in xs) / n
    if varx == 0:
        return None
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / n
    beta = cov / varx
    alpha = my - beta * mx
    corr = _pearson(xs, ys)
    resid = [b - (alpha + beta * a) for a, b in zip(xs, ys)]
    # 回归残差标准差使用 n-2 自由度；预测标准误还包含均值和 x0 位置的不确定性。
    sigma = math.sqrt(sum(r ** 2 for r in resid) / max(n - 2, 1))

    # 滞后扫描：找出相关性最强的错位（仅作提示，不用它改模型）
    best_lag, best_corr = 0, corr
    for lag in (-2, -1, 1, 2):
        cp = _pairs(fr, pr, lag)[-window:]
        if len(cp) < min_pairs:
            continue
        c = _pearson([a for a, _ in cp], [b for _, b in cp])
        if c is not None and (best_corr is None or abs(c) > abs(best_corr)):
            best_lag, best_corr = lag, c

    est = alpha + beta * proxy_pct
    sxx = sum((a - mx) ** 2 for a in xs)
    pred_se = sigma * math.sqrt(1 + 1 / n + ((proxy_pct - mx) ** 2 / sxx if sxx else 0))
    band = 1.28155 * pred_se
    if corr is None:
        rel = "不可用"
    elif abs(corr) >= 0.9:
        rel = "高"
    elif abs(corr) >= 0.7:
        rel = "中"
    else:
        rel = "低"

    return {
        "est_pct": round(est, 2),
        "low": round(est - band, 2),
        "high": round(est + band, 2),
        "beta": round(beta, 3),
        "alpha": round(alpha, 3),
        "corr": round(corr, 3) if corr is not None else None,
        "r2": round(corr ** 2, 3) if corr is not None else None,
        "n": n,
        "resid_std": round(sigma, 3),
        "prediction_se": round(pred_se, 3),
        "interval_method": "normal_approx_80_prediction_band",
        "reliability": rel,
        "lag": best_lag,
        "lag_corr": round(best_corr, 3) if best_corr is not None else None,
        "proxy_pct": proxy_pct,
        "window": window,
        "backtest": _rolling_backtest(pairs),
    }


def describe(e):
    """把模型输出翻译成一句人话，供简报正文使用。"""
    if not e:
        return "模型数据不足，未给出今日预估。"
    if e.get("reliability") == "低":
        return (f"代理与基金近 60 个共同披露日的相关性仅 {e.get('corr')}，"
                "模型不适合给出确定的盘中预估数字；仅保留诊断值供复盘。")
    txt = (f"以代理标的今日 {e['proxy_pct']:+.2f}% 计，模型预估 {e['est_pct']:+.2f}%"
           f"（约 80% 预测参考带 {e['low']:+.2f}% ~ {e['high']:+.2f}%，可信度{e['reliability']}，"
           f"beta {e['beta']}、相关性 {e['corr']}、样本 {e['n']} 日）。")
    if e.get("lag") not in (0, None):
        txt += (f"注意：最强相关出现在错位 {e['lag']} 个交易日处"
                f"（相关性 {e['lag_corr']}），说明净值与代理并非同日对齐，该预估需打折看待。")
    return txt
