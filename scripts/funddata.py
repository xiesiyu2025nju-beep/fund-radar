# -*- coding: utf-8 -*-
"""基金净值与位置指标：数据源为天天基金公开接口 pingzhongdata/{code}.js。

这个模块是本 skill 的数据底座，回答「这只基金现在在哪」：
  最新净值、区间收益、最大回撤、距历史高点、近1年/近3年净值分位、规模与环比、
  资产配置、现任经理与任职回报、同类排名、业绩评价。

口径说明（务必在输出里如实标注）：
  - 收益/回撤基于「累计净值」序列计算，已含分红再投；
  - 近20日 / 近60日 按净值披露日（约等于交易日）逐行回溯，不是自然日；
  - 近一周 / 近1年 / 近3年 / 今年以来按自然日回溯；
  - 单位净值是官方披露值，A 股基金当晚更新，盘中看到的最新净值通常是前一交易日。
"""
import os
import re
import json
import time
import datetime

import common

CACHE_SUB = os.path.join(common.CACHE_DIR, "pingzhong")
TTL_SECONDS = 3 * 3600


# ------------------------------ 抓取 ------------------------------
def fetch_pingzhong(code, fresh=False):
    """抓取并解析 pingzhongdata；带本地缓存（默认 3 小时）。"""
    cache_path = os.path.join(CACHE_SUB, f"{code}.js")
    txt = None
    if not fresh and os.path.exists(cache_path):
        age = time.time() - os.path.getmtime(cache_path)
        if age < TTL_SECONDS:
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    txt = f.read()
            except Exception:  # noqa: BLE001
                txt = None
    if not txt:
        txt = common.http_text(f"https://fund.eastmoney.com/pingzhongdata/{code}.js",
                              referer="https://fund.eastmoney.com/", timeout=20)
        if txt:
            # 缓存原始文本（而非解析结果，解析规则变了也能重解析）
            try:
                os.makedirs(CACHE_SUB, exist_ok=True)
                with open(cache_path, "w", encoding="utf-8") as f:
                    f.write(txt)
            except Exception:  # noqa: BLE001
                pass
    if not txt:
        return None
    return parse_pingzhong(txt)


def parse_pingzhong(txt):
    def var(name, default=None):
        m = re.search(r"var\s+" + re.escape(name) + r"\s*=\s*(.*?);\s*(?:/\*|var\s|function|$)",
                      txt, re.S)
        if not m:
            return default
        raw = m.group(1).strip()
        try:
            return json.loads(raw)
        except Exception:  # noqa: BLE001
            return raw.strip('"')

    return {
        "name": var("fS_name"),
        "code": var("fS_code"),
        "费率": var("fund_Rate"),
        "起购": var("fund_minsg"),
        "单位净值走势": var("Data_netWorthTrend"),      # [{x:ts, y:nav, equityReturn, unitMoney}]
        "累计净值走势": var("Data_ACWorthTrend"),       # [[ts, acworth], ...]
        "累计收益率走势": var("Data_grandTotal"),        # [{name, data:[[ts,pct]]}] 本基金/同类/沪深300
        "同类排名走势": var("Data_rateInSimilarType"),   # [[ts, rank], ...]
        "规模变动": var("Data_fluctuationScale"),
        "资产配置": var("Data_assetAllocation"),
        "业绩评价": var("Data_performanceEvaluation"),
        "基金经理": var("Data_currentFundManager"),
    }


# ------------------------------ 序列工具 ------------------------------
def ac_series(pz):
    """累计净值序列 [(ts, value)]，按时间升序。"""
    raw = pz.get("累计净值走势") or []
    out = []
    for row in raw:
        try:
            ts, v = row[0], row[1]
            if v is None:
                continue
            out.append((float(ts), float(v)))
        except Exception:  # noqa: BLE001
            continue
    out.sort(key=lambda x: x[0])
    return out


def nav_series(pz):
    """单位净值序列 [(ts, value)]。"""
    out = []
    for d in (pz.get("单位净值走势") or []):
        if not isinstance(d, dict) or d.get("y") is None:
            continue
        try:
            out.append((float(d["x"]), float(d["y"])))
        except Exception:  # noqa: BLE001
            continue
    out.sort(key=lambda x: x[0])
    return out


def ret_calendar(series, days):
    """自然日回溯区间收益 %。"""
    if len(series) < 2:
        return None
    last_ts, last_v = series[-1]
    target = last_ts - days * 86400 * 1000
    if series[0][0] > target:
        return None
    # 标准区间收益使用目标日当日或之前最近一个披露值，避免周末/节假日
    # 取目标日之后的净值导致区间被无意缩短。
    base = next((v for ts, v in reversed(series) if ts <= target), None)
    if not base:
        return None
    return round((last_v / base - 1) * 100, 2)


def ret_rows(series, n):
    """按披露日逐行回溯 n 行的区间收益 %（近20日/近60日用这个）。"""
    if len(series) < n + 1:
        return None
    base = series[-1 - n][1]
    if not base:
        return None
    return round((series[-1][1] / base - 1) * 100, 2)


def max_drawdown(series):
    """最大回撤 %（负数）。"""
    if not series:
        return None
    peak, mdd = -1e9, 0.0
    for _, v in series:
        peak = max(peak, v)
        if peak > 0:
            mdd = min(mdd, v / peak - 1)
    return round(mdd * 100, 2)


def year_return(series, year=None):
    """今年以来收益 %。"""
    if not series:
        return None
    year = year or datetime.date.today().year
    jan1 = datetime.datetime(year, 1, 1).timestamp() * 1000
    # YTD 应从上一年最后一个有效净值起算，才能包含当年第一个交易日涨跌。
    base = next((v for ts, v in reversed(series) if ts < jan1), None)
    if base is None:
        base = next((v for ts, v in series if ts >= jan1), None)
    if not base:
        return None
    return round((series[-1][1] / base - 1) * 100, 2)


def percentile(series, value):
    """value 在序列中的分位（0~100，越高越接近历史高位）。"""
    vals = [v for _, v in series]
    if not vals or value is None:
        return None
    n = sum(1 for v in vals if v <= value)
    return round(n / len(vals) * 100, 1)


def ma_deviation(series, n=60):
    """当前值相对 n 日均值的偏离 %。"""
    if len(series) < n:
        return None
    ma = sum(v for _, v in series[-n:]) / n
    if not ma:
        return None
    return round((series[-1][1] / ma - 1) * 100, 2)


def daily_returns(series):
    """[(ts, v)] -> {date_str: pct}"""
    out = {}
    for i in range(1, len(series)):
        d = common.fmt_ts(series[i][0])
        prev = series[i - 1][1]
        if prev:
            out[d] = (series[i][1] / prev - 1) * 100
    return out


# ------------------------------ 主分析 ------------------------------
def analyze(code, fresh=False):
    """返回一只基金的位置/收益/规模档案。抓不到时返回 {'error': ...}。"""
    pz = fetch_pingzhong(code, fresh=fresh)
    if not pz:
        return {"code": code, "error": "净值数据抓取失败（天天基金接口不可达或代码有误）"}

    ac = ac_series(pz)
    nav = nav_series(pz)
    out = {
        "code": code,
        "name": pz.get("name") or code,
        "rate": pz.get("费率"),
        "min_buy": pz.get("起购"),
        "source": f"https://fund.eastmoney.com/pingzhongdata/{code}.js",
    }
    if not ac:
        out["error"] = "累计净值走势为空"
        return out

    cur = ac[-1][1]
    out["nav"] = round(nav[-1][1], 4) if nav else None
    out["nav_date"] = common.fmt_ts(nav[-1][0]) if nav else common.fmt_ts(ac[-1][0])
    out["ac_date"] = common.fmt_ts(ac[-1][0])
    try:
        latest_date = datetime.datetime.strptime(out["nav_date"], "%Y-%m-%d").date()
        out["nav_age_days"] = (datetime.date.today() - latest_date).days
    except (TypeError, ValueError):
        out["nav_age_days"] = None
    out["since_inception"] = round((cur / ac[0][1] - 1) * 100, 2) if ac[0][1] else None
    out["history_start"] = common.fmt_ts(ac[0][0])
    out["history_days"] = round((ac[-1][0] - ac[0][0]) / 86400000)
    out["pctl_inception"] = percentile(ac, cur)
    hist_max = max(v for _, v in ac)
    out["hist_high"] = round(hist_max, 4)
    out["from_high"] = round((cur / hist_max - 1) * 100, 2) if hist_max else None

    out["d20"] = ret_rows(ac, 20)
    out["d60"] = ret_rows(ac, 60)
    out["w1"] = ret_calendar(ac, 7)
    out["ytd"] = year_return(ac)
    out["y1"] = ret_calendar(ac, 365)
    out["y3"] = ret_calendar(ac, 365 * 3)
    out["mdd"] = max_drawdown(ac)
    out["mdd_3y"] = None
    last_ts = ac[-1][0]
    win3y = [(t, v) for t, v in ac if t >= last_ts - 365 * 3 * 86400 * 1000]
    has_3y_history = ac[0][0] <= last_ts - 365 * 3 * 86400 * 1000
    if has_3y_history and len(win3y) > 30:
        out["mdd_3y"] = max_drawdown(win3y)
        out["pctl_3y"] = percentile(win3y, cur)
    else:
        out["pctl_3y"] = None
    win1y = [(t, v) for t, v in ac if t >= last_ts - 365 * 86400 * 1000]
    has_1y_history = ac[0][0] <= last_ts - 365 * 86400 * 1000
    out["pctl_1y"] = percentile(win1y, cur) if has_1y_history else None
    out["ma60_dev"] = ma_deviation(ac, 60)
    out["ma20_dev"] = ma_deviation(ac, 20)
    out["hist_days"] = len(ac)

    # 规模（亿元）与环比
    fs = pz.get("规模变动") or {}
    if isinstance(fs, dict) and fs.get("series"):
        s = fs["series"]
        try:
            out["scale"] = s[-1].get("y")
            cats = fs.get("categories") or []
            out["scale_date"] = cats[-1] if cats else ""
            if len(s) >= 2 and s[-2].get("y"):
                out["scale_chg"] = round((float(s[-1]["y"]) / float(s[-2]["y"]) - 1) * 100, 2)
        except Exception:  # noqa: BLE001
            pass

    # 资产配置（最新一期）
    aa = pz.get("资产配置") or {}
    if isinstance(aa, dict) and aa.get("categories"):
        cats = aa["categories"]
        parts = []
        for s in aa.get("series") or []:
            data = s.get("data") or []
            name = s.get("name") or ""
            if "占" not in name:      # 跳过「净资产」这类非占比序列
                continue
            if data and data[-1] is not None:
                parts.append(f"{name} {data[-1]}%")
        if parts:
            out["asset_alloc_date"] = cats[-1]
            out["asset_alloc"] = "；".join(parts)

    # 现任经理与任职回报
    fm = pz.get("基金经理") or []
    if isinstance(fm, list) and fm:
        m = fm[0]
        prof = m.get("profit") or {}
        ser = (prof.get("series") or [{}])[0].get("data") if prof.get("series") else None
        out["manager"] = m.get("name")
        out["manager_tenure"] = m.get("workTime")
        out["manager_fundsize"] = m.get("fundSize")
        if prof.get("categories") and ser:
            parts = []
            for c, d in zip(prof["categories"], ser):
                try:
                    parts.append(f"{c} {float(d.get('y')):.2f}%")
                except Exception:  # noqa: BLE001
                    continue
            if parts:
                out["manager_return"] = "、".join(parts)
                out["manager_return_date"] = prof.get("jzrq")

    # 同类排名（天天基金口径，数值越小越前）
    rk = pz.get("同类排名走势") or []
    if rk:
        last = rk[-1]
        try:
            val = last.get("y") if isinstance(last, dict) else last[1]
            out["rank_latest"] = val
            out["rank_date"] = (common.fmt_ts(last.get("x") if isinstance(last, dict) else last[0]))
        except Exception:  # noqa: BLE001
            pass

    # 业绩评价（天天基金五维）
    pe = pz.get("业绩评价") or {}
    if isinstance(pe, dict) and pe.get("categories") and isinstance(pe.get("data"), list):
        pairs = [(c, v) for c, v in zip(pe["categories"], pe["data"]) if v is not None]
        if pairs:
            out["evaluation"] = "；".join(f"{c} {v}" for c, v in pairs)

    out["_series"] = ac[:]
    return out


def strip_series(metrics):
    m = dict(metrics)
    m.pop("_series", None)
    return m
