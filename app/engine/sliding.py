"""Раздвижная система на треке по неподвижному стеклу (по вертикальному сечению производителя).

Неподвижное стекло стоит в опорном профиле (низ — «fixed_bottom» от пола), на нём
снаружи — трек 30×10 на креплениях через отверстия (ось — «track_y» от верха стекла).
Дверь висит на роликах по треку (отверстия — «roller_y» от верха двери), снизу её
держит напольная направляющая (низ двери — «door_bottom» от пола), от подъёма —
ограничители. Дверь снаружи, между стеклами — «glass_gap».

Подготовка в три шага: prepare() — ширины/высоты до раскладки; add_ops() — отверстия
после раскладки; info() — трек, спецификация, сечение, вид спереди/сверху.
"""
from __future__ import annotations

from ..geometry.formula import FormulaError, eval_formula

DEFAULTS = {
    "enabled": True,
    "fixed_width": "A / 2",    # ширина неподвижного стекла (формула)
    "overlap": 50,             # перехлёст двери над неподвижным стеклом
    "glass_gap": 35,           # между стеклами (чистый, в плане)
    "fixed_bottom": 5,         # низ неподвижного стекла от пола (опорный профиль)
    "door_bottom": 10,         # низ двери от пола (направляющая)
    "door_top_drop": 0,        # дверь ниже верха неподвижного стекла на
    "track_y": 65,             # ось крепления трека от верха неподвижного стекла
    "track_h": 30, "track_t": 10,
    "mount_d": 12, "mount_edge": 100, "mount_count": 0,     # 0 — авто: 2, при ширине > 1000 — 3
    "roller_y": 40, "roller_edge": 80, "roller_d": 12,
    "stop_y": 115, "stop_d": 10, "stop_count": 2,
    "track_length": "L",
    # напольная направляющая (по умолчанию BE-238): длина вдоль двери, ширина, высота, паз, дно паза
    "guide_len": 50.5, "guide_w": 31, "guide_h": 23, "guide_slot": 14, "guide_floor": 4,
    "guide_offset": 0,         # от края двери (со стороны неподвижного стекла в закрытом положении) до направляющей       # формула длины трека: L — проём, Ws/Wd — ширины стекол
    "components": {},          # {"track": id, "roller": id, "stop": id, "mount": id, "guide": id, "support": id}
}

COMPONENTS = [("track", "Трек 30×10"), ("roller", "Ролик"), ("stop", "Ограничитель"),
              ("mount", "Крепление трека к стеклу"), ("guide", "Направляющая напольная")]


def params(data: dict) -> dict | None:
    sl = data.get("sliding")
    if not sl or not sl.get("enabled"):
        return None
    p = dict(DEFAULTS)
    p.update({k: v for k, v in sl.items() if v not in (None, "")})
    p["components"] = dict(sl.get("components") or {})
    return p


def _pair(data: dict):
    front = [p for p in data["panels"] if p.get("plane", "front") == "front"]
    fixed = next((p for p in front if p["type"] in ("stationary", "fixed")), None)
    door = next((p for p in front if p["type"] == "sliding_door"), None)
    return fixed, door


def _f(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(default)


def prepare(data: dict) -> dict | None:
    """Ширины, положение и низ/верх стекол — до раскладки."""
    P = params(data)
    if not P:
        return None
    fixed, door = _pair(data)
    if not fixed or not door:
        return None
    fw = str(P["fixed_width"] or "A / 2")
    fixed["width"] = {"mode": "formula", "value": None, "formula": fw}
    door["width"] = {"mode": "formula", "value": None, "formula": f"A - ({fw}) + {_f(P['overlap'])}"}
    door_right = data["panels"].index(fixed) < data["panels"].index(door)
    door["x_formula"] = "L - dr - w" if door_right else "dl"
    # неподвижное — у своей стены: слева по порядку, справа — от правой стены
    fixed["x_formula"] = "" if door_right else "L - dr - w"
    fixed["edges"]["right" if door_right else "left"]["kind"] = "free"
    fixed["edges"]["left" if door_right else "right"]["kind"] = "wall"
    door["edges"]["left" if door_right else "right"]["kind"] = "free"
    door["edges"]["right" if door_right else "left"]["kind"] = "wall"
    if not fixed["edges"]["bottom"].get("profile_id") and fixed["edges"]["bottom"].get("override") in (None, ""):
        fixed["edges"]["bottom"]["override"] = _f(P["fixed_bottom"])
    door["edges"]["bottom"]["kind"] = "floor"
    door["edges"]["bottom"]["override"] = _f(P["door_bottom"])
    door["edges"]["top"]["override"] = _f(P["door_top_drop"])
    return {"P": P, "fixed_id": fixed["id"], "door_id": door["id"], "door_right": door_right}


def _hole(panel_id, x, y, d, name, i=0):
    return {"id": f"sl-{panel_id}-{name}-{i}", "type": "hole", "panel_id": panel_id, "name": name, "generated": True,
            "x": x, "y": {"ref": "top", "value": y}, "d": d}


def mount_positions(P: dict, w: float) -> list[dict]:
    n = int(_f(P["mount_count"]) or (3 if w > 1000 else 2))
    e = _f(P["mount_edge"], 100)
    xs = [{"ref": "left", "value": e}, {"ref": "right", "value": e}]
    if n >= 3:
        step = (w - 2 * e) / (n - 1)
        xs[1:1] = [{"ref": "left", "value": round(e + step * i, 1)} for i in range(1, n - 1)]
    return xs


def add_ops(data: dict, st: dict | None, glasses: list[dict]) -> None:
    """Отверстия под крепления трека, ролики и ограничители — по фактическим размерам стекол."""
    if not st:
        return
    P = st["P"]
    by = {g["id"]: g for g in glasses}
    fixed, door = by.get(st["fixed_id"]), by.get(st["door_id"])
    ops = data.setdefault("operations", [])
    if fixed:
        for i, x in enumerate(mount_positions(P, fixed["w"])):
            ops.append(_hole(fixed["id"], x, _f(P["track_y"]), _f(P["mount_d"], 12), "Крепление трека", i))
    if door:
        e = _f(P["roller_edge"], 80)
        for i, x in enumerate(({"ref": "left", "value": e}, {"ref": "right", "value": e})):
            ops.append(_hole(door["id"], x, _f(P["roller_y"]), _f(P["roller_d"], 12), "Ролик", i))
        n = int(_f(P["stop_count"], 2))
        for i, x in enumerate([{"ref": "left", "value": e}, {"ref": "right", "value": e}][:n]):
            ops.append(_hole(door["id"], x, _f(P["stop_y"]), _f(P["stop_d"], 10), "Ограничитель", i))


def info(data: dict, st: dict | None, glasses: list[dict], planes: list[dict], meas: dict, lib, warnings: list[str]) -> dict | None:
    if not st:
        return None
    P = st["P"]
    by = {g["id"]: g for g in glasses}
    fixed, door = by.get(st["fixed_id"]), by.get(st["door_id"])
    if not fixed or not door:
        return None
    L = meas.get("W") or (fixed["w"] + door["w"])
    try:
        track_len = eval_formula(str(P["track_length"] or "L"), {"L": L, "Ws": fixed["w"], "Wd": door["w"],
                                                                 "W": L, "A": L})
    except FormulaError as e:
        warnings.append(f"Раздвижная: длина трека — {e}")
        track_len = L
    T = float(fixed.get("thickness") or 8)
    fixed_top = fixed["y"] + fixed["h"]
    ty = fixed_top - _f(P["track_y"])
    x0 = 0.0 if st["door_right"] else max(0.0, L - track_len)
    # трек на виде спереди (поверх неподвижного стекла и двери)
    front_track = [x0, ty - _f(P["track_h"]) / 2, x0 + track_len, ty + _f(P["track_h"]) / 2]
    ov = (fixed["x"] + fixed["w"]) - door["x"] if st["door_right"] else (door["x"] + door["w"]) - fixed["x"]
    if ov < 10:
        warnings.append(f"Раздвижная: перехлёст двери над неподвижным стеклом всего {ov:.0f} мм")
    # направляющая: у края двери, который в закрытом положении заходит на неподвижное стекло
    gl, gw, gh = _f(P["guide_len"], 50.5), _f(P["guide_w"], 31), _f(P["guide_h"], 23)
    gslot, gfloor, goff = _f(P["guide_slot"], 14), _f(P["guide_floor"], 4), _f(P["guide_offset"])
    if st["door_right"]:
        gx0 = door["x"] + goff
    else:
        gx0 = door["x"] + door["w"] - goff - gl
    front_guide = [gx0, 0.0, gx0 + gl, gh]
    Td = float(door.get("thickness") or T)
    db = _f(P["door_bottom"])
    if db < gfloor:
        warnings.append(f"Раздвижная: низ двери ({db:g} мм) ниже дна паза направляющей ({gfloor:g} мм) — дверь будет тереться")
    elif gh - db < 8:
        warnings.append(f"Раздвижная: дверь заходит в направляющую всего на {gh - db:g} мм")
    if Td > gslot:
        warnings.append(f"Раздвижная: дверь {Td:g} мм не входит в паз направляющей {gslot:g} мм")
    if _f(P["glass_gap"], 35) + Td / 2 < gw / 2 + 1:
        warnings.append("Раздвижная: направляющая шире промежутка между стеклами — упрётся в неподвижное стекло")
    door_top = door["y"] + door["h"]
    if door_top - _f(P["roller_y"]) < ty + _f(P["track_h"]) / 2 - 1:
        warnings.append("Раздвижная: ось роликов ниже верха трека — проверьте «ролик от верха двери» и «трек от верха»")

    # спецификация
    comp = P["components"]
    n_mounts = len(mount_positions(P, fixed["w"]))
    rows = []
    for key, default, qty, length in (("track", "Трек 30×10", 1, round(track_len)), ("roller", "Ролик", 2, None),
                                      ("stop", "Ограничитель", int(_f(P["stop_count"], 2)), None),
                                      ("mount", "Крепление трека к стеклу", n_mounts, None),
                                      ("guide", "Направляющая напольная", 1, None)):
        if not qty:
            continue
        m = lib.get("hardware", comp.get(key)) or lib.get("profiles", comp.get(key))
        rows.append({"kind": "sliding", "manufacturer": lib.manufacturer_name((m or {}).get("manufacturer_id")),
                     "article": (m or {}).get("article") or "", "name": (m or {}).get("name") or default,
                     "category": "Раздвижная система", "color": (m or {}).get("color") or (data.get("settings") or {}).get("hardware_color") or "",
                     "qty": qty, "length": length, "unit": "шт", "note": "раздвижная система" + ("" if m else " (модель не выбрана)")})
    return {"params": {k: v for k, v in P.items() if k != "components"}, "fixed_id": fixed["id"], "door_id": door["id"],
            "door_right": st["door_right"], "track_length": round(track_len, 1), "track_x": x0, "front_track": front_track,
            "front_guide": front_guide, "guide_x": gx0,
            "overlap": round(ov, 1), "bom": rows, "section": section(P, T, float(door.get("thickness") or T)),
            "glass_gap": _f(P["glass_gap"], 35)}


def section(P: dict, T: float, Td: float) -> dict:
    """Вертикальное сечение (схема, мм) с разрывом по высоте: верхний узел и низ у пола.
    X — поперёк стекол (неподвижное слева, дверь справа — снаружи), Y — вверх."""
    gap = _f(P["glass_gap"], 35)
    xd0, xd1 = T + gap, T + gap + Td
    ty, th, tt = _f(P["track_y"]), _f(P["track_h"]), _f(P["track_t"])
    drop, ry, sy = _f(P["door_top_drop"]), _f(P["roller_y"]), _f(P["stop_y"])
    top_len = max(ty + th, sy + 25, ry + 40) + 25
    brk = -top_len                       # разрыв
    floor = brk - 70                     # пол в схеме
    fb, db = _f(P["fixed_bottom"]), _f(P["door_bottom"])
    items = []

    def rect(x0, y0, x1, y1, cls):
        items.append({"t": "rect", "x0": min(x0, x1), "y0": min(y0, y1), "x1": max(x0, x1), "y1": max(y0, y1), "cls": cls})

    # стекла (с разрывом)
    rect(0, 0, T, brk + 6, "glass")
    rect(0, brk - 6, T, floor + fb, "glass")
    rect(xd0, -drop, xd1, brk + 6, "glass")
    rect(xd0, brk - 6, xd1, floor + db, "glass")
    items.append({"t": "line", "p1": [-30, brk + 6], "p2": [xd1 + 30, brk + 6], "cls": "break"})
    items.append({"t": "line", "p1": [-30, brk - 6], "p2": [xd1 + 30, brk - 6], "cls": "break"})
    # крепление трека: шайба изнутри, трек снаружи на неподвижном стекле
    rect(-10, -ty - 12, 0, -ty + 12, "hw")
    rect(0, -ty - 4, T + tt, -ty + 4, "bolt")
    rect(T, -ty - th / 2, T + tt, -ty + th / 2, "track")
    # ролик: на двери, катится по треку
    rc = -drop - ry
    rect(T + tt + 1, rc - 14, xd0 - 1, rc + 14, "roller")
    rect(xd0, rc - 4, xd1, rc + 4, "bolt")
    rect(xd1, rc - 12, xd1 + 8, rc + 12, "hw")
    # ограничитель
    sc = -drop - sy
    rect(T + tt + 2, sc - 9, xd0 - 1, sc + 9, "roller")
    rect(xd0, sc - 3, xd1, sc + 3, "bolt")
    rect(xd1, sc - 9, xd1 + 6, sc + 9, "hw")
    # низ: опорный профиль под неподвижным стеклом, направляющая у двери
    rect(-3, floor, T + 3, floor + fb + 12, "profile")
    gw, gh = _f(P["guide_w"], 31), _f(P["guide_h"], 23)
    gs, gf = _f(P["guide_slot"], 14), _f(P["guide_floor"], 4)
    gc = (xd0 + xd1) / 2
    rect(gc - gw / 2, floor, gc + gw / 2, floor + gh, "guide")
    rect(gc - gs / 2, floor + gf, gc + gs / 2, floor + gh, "slot")
    rect(xd0, brk - 6, xd1, floor + db, "glass")
    items.append({"t": "line", "p1": [-40, floor], "p2": [xd1 + 40, floor], "cls": "floor"})
    dims = [
        {"p1": [-22, 0], "p2": [-22, -ty], "text": f"{ty:g}", "dir": "v"},
        {"p1": [xd1 + 22, -drop], "p2": [xd1 + 22, rc], "text": f"{ry:g}", "dir": "v"},
        {"p1": [xd1 + 34, -drop], "p2": [xd1 + 34, sc], "text": f"{sy:g}", "dir": "v"},
        {"p1": [T, 18], "p2": [xd0, 18], "text": f"{gap:g}", "dir": "h"},
        {"p1": [-22, floor], "p2": [-22, floor + fb], "text": f"{fb:g}", "dir": "v"},
        {"p1": [gc + gw / 2 + 8, floor], "p2": [gc + gw / 2 + 8, floor + db], "text": f"{db:g}", "dir": "v"},
        {"p1": [gc + gw / 2 + 20, floor], "p2": [gc + gw / 2 + 20, floor + gh], "text": f"{gh:g}", "dir": "v"},
    ]
    labels = [
        {"p": [T, 6], "text": "неподвижное", "anchor": "end"}, {"p": [xd0, -drop + 6], "text": "дверь"},
        {"p": [T + tt + 2, -ty - th / 2 - 8], "text": f"трек {th:g}×{tt:g}"},
    ]
    labels.append({"p": [gc - gw / 2 - 2, floor + gh + 3], "text": "направляющая", "anchor": "end"})
    return {"items": items, "dims": dims, "labels": labels, "bbox": [-45, floor - 10, max(xd1 + 50, gc + gw / 2 + 30), 30]}
