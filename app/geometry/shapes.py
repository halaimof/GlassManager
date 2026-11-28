"""Многоугольник со сторонами-дугами (зеркала, фигурное стекло).

Вершины задаются в мм; у каждой стороны (от вершины i к i+1) может быть дуга:
  {"r": радиус, "dir": "out" | "in", "big": False}
  out — выпуклая наружу, in — вогнутая, big — дуга больше полуокружности.
"""
from __future__ import annotations

import math

from .prims import bulge_arc, discretize
from .quad import GeometryError


def _bulge(p, q, arc: dict) -> float:
    r = float(arc.get("r") or 0)
    c = math.hypot(q[0] - p[0], q[1] - p[1])
    if r <= 0 or c < 1e-9:
        return 0.0
    if r < c / 2 - 1e-6:
        raise GeometryError(f"Радиус R{r:g} меньше половины длины стороны ({c / 2:.1f} мм)")
    half = math.asin(min(1.0, c / (2 * r)))
    theta = 2 * half
    if arc.get("big"):
        theta = 2 * math.pi - theta
    b = math.tan(theta / 4)
    # контур идёт против часовой: выпуклая наружу дуга тоже против часовой (bulge > 0),
    # вогнутая — по часовой (bulge < 0)
    return b if arc.get("dir", "out") == "out" else -b


def polygon_with_arcs(points: list, arcs: list | None) -> tuple[list, list, list]:
    """Возвращает (точки контура для расчётов, дуги-примитивы, стороны).
    Стороны: [{"p1", "p2", "arc": seg|None, "r", "length"}] — для размеров и подсветки."""
    if len(points) < 2:
        raise GeometryError("Нужно минимум 2 вершины")
    arcs = list(arcs or []) + [None] * (len(points) - len(arcs or []))
    pts = [(float(p[0]), float(p[1])) for p in points]
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    edges = [(pts[i], pts[(i + 1) % len(pts)], arcs[i]) for i in range(len(pts))]
    if len(pts) == 2:
        if not any(a and a.get("r") for a in arcs):
            raise GeometryError("Из двух вершин без дуги стекло не построить")
    elif area < 0:
        edges = [(q, p, a) for (p, q, a) in reversed(edges)]
    out_pts, out_arcs, out_edges = [], [], []
    for p, q, a in edges:
        b = _bulge(p, q, a) if a and a.get("r") else 0.0
        if abs(b) > 1e-12:
            seg = bulge_arc(p, q, b)
            dp = discretize(seg)  # с учётом направления обхода
            if math.hypot(dp[0][0] - p[0], dp[0][1] - p[1]) > 1e-6:
                dp = list(reversed(dp))
            out_pts += [tuple(x) for x in dp[:-1]]
            clean = {k: v for k, v in seg.items() if k != "rev"}
            out_arcs.append(clean)
            sweep = 4 * math.atan(abs(b))
            out_edges.append({"p1": list(p), "p2": list(q), "arc": clean, "r": seg["r"], "length": seg["r"] * sweep})
        else:
            out_pts.append(p)
            out_edges.append({"p1": list(p), "p2": list(q), "arc": None, "r": None,
                              "length": math.hypot(q[0] - p[0], q[1] - p[1])})
    minx = min(x for x, _ in out_pts)
    miny = min(y for _, y in out_pts)
    shift = lambda v: [v[0] - minx, v[1] - miny]  # noqa: E731
    out_pts = [(x - minx, y - miny) for x, y in out_pts]
    for a in out_arcs:
        a["c"] = shift(a["c"])
    for e in out_edges:
        e["p1"], e["p2"] = shift(e["p1"]), shift(e["p2"])
    return out_pts, out_arcs, out_edges


def straight_edges(pts: list) -> list:
    return [{"p1": list(pts[i]), "p2": list(pts[(i + 1) % len(pts)]), "arc": None, "r": None,
             "length": math.hypot(pts[(i + 1) % len(pts)][0] - pts[i][0], pts[(i + 1) % len(pts)][1] - pts[i][1])}
            for i in range(len(pts))]


def straight_plus_arc(H: float, R: float, W: float) -> dict:
    """Заготовка «прямой край + дуга» (зеркала): левый край высотой H, правая сторона — дуга R,
    наибольшая ширина W. Возвращает {"points", "arcs"} для многоугольника."""
    if H <= 0 or R <= 0 or W <= 0:
        raise GeometryError("Высота, радиус и ширина должны быть больше нуля")
    if W > 2 * R:
        raise GeometryError("Ширина больше диаметра дуги")
    cx = W - R
    k = R * R - cx * cx
    if k < 0:
        raise GeometryError("Дуга с таким радиусом не проходит через верх левого края")
    cy = H - math.sqrt(k)
    if R * R - cy * cy > 0 and cy > 0:
        b = cx + math.sqrt(R * R - cy * cy)  # где дуга выходит на низ
    else:
        b = 0.0
    if b > 1e-3:
        return {"points": [[0, 0], [b, 0], [0, H]], "arcs": [None, {"r": R, "dir": "out", "big": False}, None]}
    # дуга возвращается на левый край: от y_b до верха (полукруг и больше)
    y_b = max(0.0, H - 2 * math.sqrt(k))
    if y_b > 1.0:
        raise GeometryError(f"Дуга R{R:g} шириной {W:g} не дотягивается до низа края высотой {H:g} "
                            f"(не хватает {y_b:.0f} мм) — проверьте размеры")
    big = cx > 0  # центр правее прямого края (внутри стекла) — дуга больше полуокружности
    return {"points": [[0, round(y_b, 4)], [0, H]], "arcs": [{"r": R, "dir": "out", "big": big}, None]}
