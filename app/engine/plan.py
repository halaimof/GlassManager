"""Вид сверху (план): стены, стекла в толщину, двери с траекторией открывания,
профили и уплотнители на торцах, размеры.

Система координат плана: X — вдоль фронта (от левой стены), Y — вглубь душевой
(от наружной плоскости фронта к задней стене). На экране и в PDF фронт внизу —
как будто смотрим сверху, стоя перед душевой.
"""
from __future__ import annotations

import math

from .dims import fmt
from .profiles import section as profile_section

WALL = 70.0           # толщина стены на чертеже
SLIDE_OFFSET = 12.0   # раздвижная дверь — снаружи стационара, с зазором


def _rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _hinge_edges(data: dict, lib) -> dict[str, tuple[str, str, str]]:
    """Петли двери: {panel_id: (кромка, открывание петли one|both, название)}."""
    out: dict[str, tuple[str, str, str]] = {}
    for inst in data.get("hardware", []):
        model = lib.get("hardware", inst.get("model_id"))
        if not model:
            continue
        cat = (lib.get("categories", model.get("category_id")) or {}).get("name", "").lower()
        if "петл" not in cat and "петл" not in model["name"].lower():
            continue
        for t in (inst.get("targets") or {}).values():
            if t.get("panel_id") and t.get("edge") in ("left", "right"):
                out.setdefault(t["panel_id"], (t["edge"], model.get("swing") or "one", model["name"]))
    return out


def build_plan(data: dict, glasses: list[dict], planes: list[dict], lib, meas: dict, sl: dict | None = None) -> dict:
    s = data.get("settings") or {}
    warnings: list[str] = []
    items: list[dict] = []
    dims: list[dict] = []
    if not glasses:
        return {"items": items, "dims": dims, "bbox": [0, 0, 1000, 500]}
    W = meas.get("W") or max(g["x"] + g["w"] for g in glasses if g["plane"] == "front")
    has_side = any(pl["key"] == "side" for pl in planes)
    D = meas.get("depth") or (next((pl["L"] for pl in planes if pl["key"] == "side"), 0)) or 0
    hinges = _hinge_edges(data, lib)
    by_plane: dict[str, list[dict]] = {}
    for g in glasses:
        by_plane.setdefault(g["plane"], []).append(g)
    front = sorted(by_plane.get("front", []), key=lambda g: g["x"])
    wall_len = max(D, 350.0)

    # стены
    if front and front[0]["panel"].get("_kind_left") == "wall":
        items.append({"kind": "wall", "pts": _rect(-WALL, -60, 0, wall_len + (WALL if has_side else 0))})
    if front and front[-1]["panel"].get("_kind_right") == "wall":
        items.append({"kind": "wall", "pts": _rect(W, -60, W + WALL, wall_len)})
    side = sorted(by_plane.get("side", []), key=lambda g: g["x"])
    if side and side[-1]["panel"].get("_kind_right") == "wall":
        items.append({"kind": "wall", "pts": _rect(-WALL, D, W + 60, D + WALL)})

    def T_of(g):
        return float(g.get("thickness") or s.get("thickness") or 8)

    def glass_item(g, pts, plane, a, b):
        items.append({"kind": "glass", "id": g["id"], "name": g["name"], "type": g["type"], "pts": pts,
                      "plane": plane, "span": [a, b]})

    # фронт: наружная плоскость y = 0, стекло внутрь
    front_geo = {}
    for g in front:
        T = T_of(g)
        y0 = 0.0
        if g["type"] == "sliding_door":
            y0 = -(T + (sl["glass_gap"] if sl else SLIDE_OFFSET))
        a, b = g["x"], g["x"] + g["w"]
        glass_item(g, _rect(a, y0, b, y0 + T), "front", a, b)
        front_geo[g["id"]] = (a, b, y0, T)
    # боковая: наружная плоскость x = W, стекло внутрь, от угла (y = 0) к задней стене
    side_geo = {}
    for g in side:
        T = T_of(g)
        a, b = g["x"], g["x"] + g["w"]
        glass_item(g, _rect(W - T, a, W, b), "side", a, b)
        side_geo[g["id"]] = (a, b, T)

    # двери: открывание наружу / внутрь / в обе стороны (маятник) на 90°
    def opening_of(g):
        """Куда открывается: задано у двери, иначе по петлям (маятниковые — в обе стороны)."""
        o = g["panel"].get("opening") or "auto"
        hg = hinges.get(g["id"])
        if o == "auto":
            o = "both" if hg and hg[1] == "both" else "out"
        if o == "both" and hg and hg[1] != "both":
            warnings.append(f"{g['name']}: петли «{hg[2]}» открываются в одну сторону, а дверь задана «в обе стороны»")
        return o

    def directions(g):
        return {"out": [-1], "in": [1], "both": [-1, 1]}.get(opening_of(g), [-1])

    def hinge_side(g):
        pn = g["panel"]
        if pn.get("hinge_side") in ("left", "right"):
            return pn["hinge_side"]
        hg = hinges.get(g["id"])
        if hg:
            return hg[0]
        return "right" if pn.get("_kind_right") == "glass" else ("left" if pn.get("_kind_left") == "glass" else
                                                                 ("left" if pn.get("_kind_left") == "wall" else "right"))

    for g in front:
        if g["type"] == "door":
            a, b, y0, T = front_geo[g["id"]]
            he = hinge_side(g)
            px = a if he == "left" else b
            w = b - a
            sign = 1 if he == "left" else -1
            for d in directions(g):
                hy = y0 if d < 0 else y0 + T  # наружу — от наружной плоскости, внутрь — от внутренней
                items.append({"kind": "swing", "hinge": [px, hy], "r": w, "from": [px + sign * w, hy], "to": [px, hy + d * w],
                              "id": g["id"], "dir": "in" if d > 0 else "out"})
        if g["type"] == "sliding_door":
            a, b, y0, T = front_geo[g["id"]]
            # стрелка в сторону открывания: к стационару
            other = [o for o in front if o["type"] == "stationary"]
            to_left = bool(other) and other[0]["x"] < a
            yy = y0 - 45
            items.append({"kind": "arrow", "p1": [(a + b) / 2 + (150 if to_left else -150), yy],
                          "p2": [(a + b) / 2 + (-150 if to_left else 150), yy]})
    for g in side:
        if g["type"] == "door":
            a, b, T = side_geo[g["id"]]
            he = hinge_side(g)
            px = a if he == "left" else b
            w = b - a
            for d in directions(g):
                hx = W if d < 0 else W - T  # наружу — вправо (x > W), внутрь — в душевую
                items.append({"kind": "swing", "hinge": [hx, px], "r": w, "from": [hx, px + (w if px == a else -w)],
                              "to": [hx - d * w, px], "id": g["id"], "dir": "in" if d > 0 else "out"})

    # раздвижная: трек на неподвижном стекле (снаружи) и напольная направляющая
    if sl:
        tt = float(sl["params"].get("track_t") or 10)
        items.append({"kind": "profile", "name": f"Трек {sl['track_length']:g} мм", "pts":
                      _rect(sl["track_x"], -tt, sl["track_x"] + sl["track_length"], 0), "glass_id": sl["fixed_id"]})
        fg = front_geo.get(sl["fixed_id"])
        dg = front_geo.get(sl["door_id"])
        if fg and dg:
            P = sl["params"]
            gl, gw = float(P.get("guide_len") or 50.5), float(P.get("guide_w") or 31)
            cy = dg[2] + dg[3] / 2
            items.append({"kind": "profile", "name": "Направляющая напольная", "pts":
                          _rect(sl["guide_x"], cy - gw / 2, sl["guide_x"] + gl, cy + gw / 2), "glass_id": sl["door_id"]})

    # профили и уплотнители на торцах (сечение в плане)
    for g in glasses:
        geo_f, geo_s = front_geo.get(g["id"]), side_geo.get(g["id"])
        for band in g.get("profile_bands") or []:
            if band["side"] not in ("left", "right"):
                continue
            pr = lib.get("profiles", band.get("profile_id"))
            if not pr:
                continue
            sec = profile_section(pr, T_of(g))
            out, inn, H = sec["out"], sec["in"], sec["H"]
            kind = "seal" if band.get("seal") else ("magnet" if band.get("magnet") else "profile")
            if geo_f:
                a, b, y0, T = geo_f
                cy = y0 + T / 2
                if band["side"] == "left":
                    pts = _rect(a - out, cy - H / 2, a + inn, cy + H / 2)
                else:
                    pts = _rect(b - inn, cy - H / 2, b + out, cy + H / 2)
            elif geo_s:
                a, b, T = geo_s
                cx = W - T / 2
                if band["side"] == "left":
                    pts = _rect(cx - H / 2, a - out, cx + H / 2, a + inn)
                else:
                    pts = _rect(cx - H / 2, b - inn, cx + H / 2, b + out)
            else:
                continue
            items.append({"kind": kind, "name": pr["name"], "pts": pts, "glass_id": g["id"]})

    _check_clashes(items, warnings)

    # размеры: ширины стекол фронта и проём — снаружи (спереди), глубина — справа
    for g in front:
        a, b, y0, T = front_geo[g["id"]]
        dims.append({"t": "lin", "dir": "h", "p1": [a, y0], "p2": [b, y0], "side": "bottom", "level": 1, "text": fmt(b - a)})
    if W:
        dims.append({"t": "lin", "dir": "h", "p1": [0, 0], "p2": [W, 0], "side": "bottom", "level": 2, "text": fmt(W), "overall": True})
    for g in side:
        a, b, T = side_geo[g["id"]]
        dims.append({"t": "lin", "dir": "v", "p1": [W, a], "p2": [W, b], "side": "right", "level": 1, "text": fmt(b - a)})
    if has_side and D:
        dims.append({"t": "lin", "dir": "v", "p1": [W, 0], "p2": [W, D], "side": "right", "level": 2, "text": fmt(D), "overall": True})
    xs = [p[0] for it in items if "pts" in it for p in it["pts"]] + [0, W]
    ys = [p[1] for it in items if "pts" in it for p in it["pts"]] + [0]
    for it in items:
        if it["kind"] == "swing":
            it["arc"] = arc_points(it)
            xs += [p[0] for p in it["arc"]]
            ys += [p[1] for p in it["arc"]]
    bbox = [min(xs), min(ys), max(xs), max(ys)]
    return {"items": items, "dims": dims, "bbox": bbox, "W": W, "D": D, "warnings": warnings}


def _check_clashes(items: list[dict], warnings: list[str]) -> None:
    """Задевание: сектор, который заметает дверь при открывании на 90°, против стен,
    других стекол и их профилей. Пересечения отмечаются на плане красным."""
    from shapely.geometry import Polygon

    names = {it["id"]: it["name"] for it in items if it["kind"] == "glass"}
    obstacles = []
    for it in items:
        if it["kind"] == "wall":
            obstacles.append(("стену", None, Polygon(it["pts"])))
        elif it["kind"] == "glass":
            obstacles.append((f"стекло «{it['name']}»", it["id"], Polygon(it["pts"])))
        elif it["kind"] in ("profile", "seal", "magnet"):
            obstacles.append((f"«{it['name']}» ({names.get(it.get('glass_id'), '')})", it.get("glass_id"), Polygon(it["pts"])))
    clashes = []
    for it in items:
        if it["kind"] != "swing":
            continue
        arc = arc_points(it, 48)
        sector = Polygon([it["hinge"], *arc]).buffer(-1.0)  # допуск 1 мм — касание у петли не считается
        if sector.is_empty:
            continue
        hit = []
        for label, gid, poly in obstacles:
            if gid == it["id"]:
                continue
            inter = sector.intersection(poly)
            if inter.area > 1.0:
                hit.append(label)
                for geom in getattr(inter, "geoms", [inter]):
                    if geom.geom_type == "Polygon" and geom.area > 1.0:
                        clashes.append({"kind": "clash", "pts": [list(p) for p in geom.exterior.coords[:-1]]})
        if hit:
            it["clash"] = hit
            where = "внутрь" if it.get("dir") == "in" else "наружу"
            warnings.append(f"{names.get(it['id'], 'Дверь')}: при открывании {where} задевает " + ", ".join(dict.fromkeys(hit)))
    items.extend(clashes)


def arc_points(it: dict, steps: int = 24) -> list[list[float]]:
    """Дуга открывания двери: от закрытого положения до открытого (90°)."""
    hx, hy = it["hinge"]
    a0 = math.atan2(it["from"][1] - hy, it["from"][0] - hx)
    a1 = math.atan2(it["to"][1] - hy, it["to"][0] - hx)
    da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    return [[hx + it["r"] * math.cos(a0 + da * i / steps), hy + it["r"] * math.sin(a0 + da * i / steps)] for i in range(steps + 1)]
