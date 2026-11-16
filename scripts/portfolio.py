# -*- coding: utf-8 -*-
"""组合层面：相关性矩阵 + 集中度。

单只基金看得再细，也回答不了「这几只一起买，是不是在赌同一个东西」。
这个模块用代理标的的日收益算两两相关性，再按权重算 HHI 与分类占比。

全部是自持数据的机械计算，不含判断。研究与学习辅助，非投资建议。
"""


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    vx = sum((a - mx) ** 2 for a in xs) ** 0.5
    vy = sum((b - my) ** 2 for b in ys) ** 0.5
    if vx == 0 or vy == 0:
        return None
    return cov / (vx * vy)


def corr_matrix(ret_maps, labels, min_common=30):
    """ret_maps: {label: {date: pct}}。返回 [(label_a, label_b, corr, n)] 的上三角。"""
    out = []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, b = labels[i], labels[j]
            ra, rb = ret_maps.get(a) or {}, ret_maps.get(b) or {}
            common_dates = sorted(set(ra) & set(rb))
            if len(common_dates) < min_common:
                out.append((a, b, None, len(common_dates)))
                continue
            c = pearson([ra[d] for d in common_dates], [rb[d] for d in common_dates])
            out.append((a, b, round(c, 2) if c is not None else None, len(common_dates)))
    return out


def concentration(weights):
    """weights: {label: 权重(0~1 或任意正数，自动归一化)} -> HHI 与集中度标签。"""
    items = {k: float(v) for k, v in (weights or {}).items() if v and float(v) > 0}
    total = sum(items.values())
    if not items or total <= 0:
        return None
    norm = {k: v / total for k, v in items.items()}
    hhi = sum(w ** 2 for w in norm.values()) * 10000
    if hhi >= 2500:
        label = "高度集中"
    elif hhi >= 1500:
        label = "偏集中"
    else:
        label = "相对分散"
    return {"hhi": round(hhi), "label": label, "weights": {k: round(w * 100, 1) for k, w in norm.items()}}


def class_exposure(rows):
    """按 asset_class 汇总权重（rows 需带 weight 与 asset_class）。"""
    agg = {}
    for r in rows:
        cls = r.get("asset_class") or "未分类"
        agg[cls] = agg.get(cls, 0) + float(r.get("weight") or 0)
    total = sum(agg.values())
    if total <= 0:
        return {}
    return {k: round(v / total * 100, 1) for k, v in sorted(agg.items(), key=lambda x: -x[1])}


def high_pairs(matrix, threshold=0.8):
    return [p for p in matrix if p[2] is not None and abs(p[2]) >= threshold]
