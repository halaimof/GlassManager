"""Подсветка зеркала: матовая полоса с лица, светодиодная лента сзади, сенсорная кнопка.

Настройки стекла (panel["light"]):
  enabled      — включена ли подсветка
  edges        — "all" (по периметру) или список номеров сторон контура
  stripe_w     — ширина матовой полосы с лица, мм (0 — без полосы)
  stripe_off   — отступ полосы от края, мм
  led_off      — отступ оси ленты от края с обратной стороны, мм
  sensor       — {"enabled", "d", "x": {ref, value}, "y": {ref, value}} — центр сенсора
Всё строится от итогового контура стекла (с вырезами), поэтому полоса огибает выпилы.
"""
from __future__ import annotations

import math

from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon
from shapely.ops import unary_union

from ..geometry.prims import bulge_arc, discretize
from .operations import resolve_x, resolve_y

EDGE_NAMES_RECT = ["Низ", "Право", "Верх", "Лево"]


def contour_polygon(contour: list) -> Polygon:
    pts = []
    n = len(contour)
    for i in range(n):
        x1, y1, b = contour[i]
        x2, y2, _ = contour[(i + 1) % n]
        if abs(b) < 1e-9:
            pts.append((x1, y1))
        else:
            seg = bulge_arc((x1, y1), (x2, y2), b)
            dp = discretize(seg, 0.05)
            if math.hypot(dp[0][0] - x1, dp[0][1] - y1) > 1e-6:
                dp = list(reversed(dp))
            pts += dp[:-1]
    return Polygon(pts).buffer(0)


def edge_names(g: dict) -> list[str]:
    edges = g.get("shape_edges") or []
    if g.get("shape_type") in (None, "rect") and len(edges) == 4:
        return list(EDGE_NAMES_RECT)
    out = []
    for i, e in enumerate(edges, 1):
        if e.get("arc"):
            out.append(f"Сторона {i} — дуга R{e['r']:g}, {e['length']:.0f} мм")
        else:
            out.append(f"Сторона {i} — {e['length']:.0f} мм")
    return out


def _edge_line(e: dict) -> LineString:
    if e.get("arc"):
        a = e["arc"]
        pts = discretize(a, 0.05)
        # направление стороны — от p1 к p2
        if math.hypot(pts[0][0] - e["p1"][0], pts[0][1] - e["p1"][1]) > math.hypot(pts[-1][0] - e["p1"][0], pts[-1][1] - e["p1"][1]):
            pts = list(reversed(pts))
        return LineString(pts)
    return LineString([tuple(e["p1"]), tuple(e["p2"])])


def _rings(geom) -> list[list[list[float]]]:
    """Полигон(ы) → список колец (внешнее + отверстия) для отрисовки."""
    out = []
    polys = list(geom.geoms) if isinstance(geom, MultiPolygon) else ([geom] if isinstance(geom, Polygon) else [])
    for pg in polys:
        if pg.is_empty or pg.area < 1:
            continue
        out.append([[round(x, 2), round(y, 2)] for x, y in pg.exterior.coords])
        for r in pg.interiors:
            out.append([[round(x, 2), round(y, 2)] for x, y in r.coords])
    return out


def _lines(geom) -> list[list[list[float]]]:
    if geom.is_empty:
        return []
    parts = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
    out = []
    for ln in parts:
        if isinstance(ln, (LineString,)) and ln.length > 1:
            out.append([[round(x, 2), round(y, 2)] for x, y in ln.coords])
        elif isinstance(ln, MultiLineString):
            out += _lines(ln)
    return out


def compute_light(g: dict, cfg: dict, axes: dict) -> dict | None:
    if not cfg or not cfg.get("enabled"):
        return None
    G = contour_polygon(g["contour"])
    edges = g.get("shape_edges") or []
    sel = cfg.get("edges", "all")
    sw = float(cfg.get("stripe_w") or 0)
    so = float(cfg.get("stripe_off") or 0)
    lo = float(cfg.get("led_off") or 0)
    names = edge_names(g)
    if sel == "all" or not isinstance(sel, list):
        band = G.buffer(-so, join_style=2).difference(G.buffer(-(so + sw), join_style=2)) if sw > 0 else Polygon()
        inner = G.buffer(-lo, join_style=2) if lo > 0 else G
        led_geom = inner.boundary if not inner.is_empty else G.boundary
        where = "по периметру"
    else:
        zones, leds = [], []
        for i in sel:
            if not (0 <= int(i) < len(edges)):
                continue
            L = _edge_line(edges[int(i)])
            if sw > 0:
                zones.append(L.buffer(so + sw, cap_style=2, join_style=2).difference(L.buffer(so, cap_style=2, join_style=2)))
            led = L.offset_curve(lo) if lo > 0 else L  # контур против часовой: внутрь — влево
            leds.append(led)
        band = unary_union(zones).intersection(G) if zones else Polygon()
        led_geom = unary_union(leds).intersection(G.buffer(0.01)) if leds else LineString()
        where = ", ".join(names[int(i)].split(" — ")[0] for i in sel if 0 <= int(i) < len(names)) or "—"
    led_lines = _lines(led_geom)
    led_len = sum(LineString(pl).length for pl in led_lines)
    out = {"band": _rings(band), "led": led_lines, "led_length": round(led_len), "where": where,
           "stripe_w": sw, "stripe_off": so, "led_off": lo, "note": cfg.get("note") or "", "sensor": None, "dims": []}
    sen = cfg.get("sensor") or {}
    if sen.get("enabled"):
        d = float(sen.get("d") or 30)
        try:
            cx = resolve_x(sen.get("x") or {"ref": "center", "value": 0}, g["w"])
            cy = resolve_y(sen.get("y") or {"ref": "bottom", "value": 300}, g["h"], g["y"], axes)
        except ValueError:
            cx, cy = g["w"] / 2, 300.0
        out["sensor"] = {"c": [round(cx, 2), round(cy, 2)], "r": d / 2}
        from .dims import fmt
        out["dims"] = [
            {"t": "lin", "dir": "h", "p1": [0, cy], "p2": [cx, cy], "side": "top", "level": 3, "text": fmt(cx)},
            {"t": "lin", "dir": "v", "p1": [cx, 0], "p2": [cx, cy], "side": "right", "level": 3, "text": fmt(cy)},
        ]
    return out
