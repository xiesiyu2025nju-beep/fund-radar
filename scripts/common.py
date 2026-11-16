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


def session():
    global _SESSION
    if requests is None:
        raise RuntimeError("缺少依赖 requests，请先执行：pip install -r requirements.txt")
    if _SESSION is None:
        _SESSION = requests.Session()
        _SESSION.headers.update({"User-Agent": UA})
        try:
            requests.packages.urllib3.disable_warnings()
            _SESSION.verify = False
        except Exception:  # noqa: BLE001
            pass
    return _SESSION


def http_get(url, referer=None, tries=3, timeout=15, encoding=None):
    """GET，失败重试；返回 Response 或 None。"""
    headers = {"Referer": referer} if referer else {}
    for i in range(tries):
        try:
            r = session().get(url, headers=headers, timeout=timeout)
            if encoding:
                r.encoding = encoding
            if r.status_code == 200:
                return r
        except Exception:  # noqa: BLE001
            pass
        if i < tries - 1:
            time.sleep(1.2 * (i + 1))
    return None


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
