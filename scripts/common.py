# -*- coding: utf-8 -*-
"""公共基础设施：路径、HTTP 重试、格式化、JSON 读写。

设计原则：
  - 只用标准库 + requests，尽量减少依赖；
  - 所有网络请求都走同一套「重试 + 超时 + UA」，避免各模块各写一套；
  - 失败一律返回 None，由上层决定降级策略，不抛异常打断整份简报。
"""
import os
import re
import sys
import json
import time
import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(SKILL_DIR, "cache")
CONFIG_DIR = os.path.join(SKILL_DIR, "config")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

try:
    import requests  # noqa: E402
except ImportError:  # pragma: no cover
    requests = None

_SESSION = None
_LAST_HTTP_ERROR = None


def session():
    global _SESSION
    if requests is None:
        raise RuntimeError("缺少依赖 requests，请先执行：pip install -r requirements.txt")
    if _SESSION is None:
        _SESSION = requests.Session()
        _SESSION.headers.update({"User-Agent": UA})
    return _SESSION


def http_get(url, referer=None, tries=3, timeout=15, encoding=None):
    """GET，失败重试；返回 Response 或 None。"""
    global _LAST_HTTP_ERROR
    _LAST_HTTP_ERROR = None
    headers = {"Referer": referer} if referer else {}
    for i in range(tries):
        try:
            r = session().get(url, headers=headers, timeout=timeout)
            if encoding:
                r.encoding = encoding
            if r.status_code == 200:
                return r
            _LAST_HTTP_ERROR = f"HTTP {r.status_code}: {url}"
        except Exception as e:  # noqa: BLE001
            _LAST_HTTP_ERROR = f"{type(e).__name__}: {e}"
        if i < tries - 1:
            time.sleep(1.2 * (i + 1))
    return None


def last_http_error():
    """返回最近一次 HTTP 失败原因，供体检和排障输出。"""
    return _LAST_HTTP_ERROR


def http_text(url, **kw):
    r = http_get(url, **kw)
    return r.text if r is not None else None


def http_json(url, **kw):
    r = http_get(url, **kw)
    if r is None:
        return None
    try:
        return r.json()
    except Exception:  # noqa: BLE001
        return None


# ------------------------------ 格式化 ------------------------------
def fmt_pct(v, digits=2):
    if v is None:
        return "—"
    return f"{v:+.{digits}f}%"


def fmt_num(v, digits=2):
    if v is None:
        return "—"
    return f"{v:.{digits}f}"


def fmt_ts(ms):
    try:
        return datetime.datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        return str(ms)


def today_str():
    return datetime.date.today().isoformat()


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def safe_name(s, limit=60):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", (s or "").strip())[:limit]


# ------------------------------ 文件 ------------------------------
def load_json(path, default=None):
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def save_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    return path


def save_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def load_watchlist(path=None):
    """读自选清单：优先 config/watchlist.local.json，其次 参数路径，最后 example。"""
    cands = []
    if path:
        cands.append(path)
    cands.append(os.path.join(CONFIG_DIR, "watchlist.local.json"))
    cands.append(os.path.join(CONFIG_DIR, "watchlist.json"))
    cands.append(os.path.join(CONFIG_DIR, "watchlist.example.json"))
    for p in cands:
        data = load_json(p)
        if data:
            if isinstance(data, dict):
                data["_path"] = p
            return data
    return None


def validate_watchlist(data):
    """校验自选清单结构，返回 (errors, warnings)。不修改原对象。"""
    errors, warnings = [], []
    if not isinstance(data, dict):
        return ["清单根节点必须是 JSON 对象"], warnings
    holdings = data.get("holdings")
    if not isinstance(holdings, list) or not holdings:
        return ["holdings 必须是非空数组"], warnings

    seen = set()
    weighted = 0
    weight_values = []
    for i, h in enumerate(holdings, start=1):
        if not isinstance(h, dict):
            errors.append(f"第 {i} 项必须是对象")
            continue
        code = str(h.get("code") or "").strip()
        if not re.fullmatch(r"\d{6}", code):
            errors.append(f"第 {i} 项基金代码必须是 6 位数字：{code or '空'}")
        elif code in seen:
            errors.append(f"基金代码重复：{code}")
        seen.add(code)
        proxy = str(h.get("proxy") or "").strip()
        if not proxy:
            warnings.append(f"{code or f'第 {i} 项'} 未配置 proxy，无法生成实时预估")
        elif not re.fullmatch(r"(?:(?:sh|sz)\d{6}|hk[A-Za-z0-9]+)", proxy):
            warnings.append(f"{code} 的 proxy 格式非常见腾讯代码：{proxy}，请运行 doctor.py 验证")
        if h.get("weight") is not None:
            weighted += 1
            try:
                w = float(h["weight"])
                if not 0 < w <= 1:
                    errors.append(f"{code} 的 weight 必须在 (0, 1]：{h['weight']}")
                else:
                    weight_values.append(w)
            except (TypeError, ValueError):
                errors.append(f"{code} 的 weight 不是数字：{h.get('weight')}")

    if 0 < weighted < len(holdings):
        errors.append("weight 必须全部填写或全部不填，不能混用实际权重与等权假设")
    if weighted == len(holdings) and len(weight_values) == len(holdings):
        total = sum(weight_values)
        if abs(total - 1.0) > 0.02:
            warnings.append(f"weight 合计为 {total:.3f}，计算时会自动归一化；建议配置合计为 1")
    return errors, warnings
