"""Профили: раскрой отрезков по хлыстам и параметрическое сечение.

Профиль продаётся хлыстами фиксированной длины (например 2500 мм). Отрезки
на кромки стекол (в том числе одного профиля на нескольких сторонах и разных
стеклах) раскладываются по хлыстам «первый подходящий по убыванию»; на каждый
рез добавляется запас. Отрезок длиннее хлыста собирается из нескольких хлыстов
со стыком."""
from __future__ import annotations



def bar_length(pr: dict) -> float:
    try:
        return float(pr.get("length") or 0)
    except (TypeError, ValueError):
        return 0.0


def cut_allowance(pr: dict) -> float:
    v = pr.get("cut_allowance")
    return 5.0 if v in (None, "") else float(v)


def pack(pieces: list[dict], bar: float, kerf: float) -> dict:
    """pieces: [{"len": мм, "label": "..."}] → хлысты.
    Возвращает {"bars": [{"cuts": [...], "used": мм, "rest": мм, "joined": bool}], "count", "total", "waste"}."""
    bars: list[dict] = []
    if bar <= 0:
        return {"bars": [], "count": 0, "total": sum(p["len"] for p in pieces), "waste": 0.0}
    items = []
    for p in pieces:
        L = float(p["len"])
        if L + kerf > bar:  # длиннее хлыста — целые хлысты со стыком + остаток
            whole = int(L // bar)
            rest = L - whole * bar
            if rest > 0 and rest + kerf > bar:
                whole += 1
                rest = 0.0
            for _ in range(whole):
                bars.append({"cuts": [{**p, "len": bar, "part": True}], "used": bar, "rest": 0.0, "joined": True})
            if rest > 0:
                items.append({**p, "len": round(rest, 1), "part": True})
        else:
            items.append({**p, "len": L})
    items.sort(key=lambda x: -x["len"])
    for it in items:
        need = it["len"] + kerf
        target = next((b for b in bars if not b["joined"] and b["rest"] >= need - 1e-6), None)
        if target is None:
            target = {"cuts": [], "used": 0.0, "rest": bar, "joined": False}
            bars.append(target)
        target["cuts"].append(it)
        target["used"] += need
        target["rest"] = bar - target["used"]
    for b in bars:
        b["used"] = round(b["used"], 1)
        b["rest"] = round(max(0.0, b["rest"]), 1)
    total = sum(float(p["len"]) for p in pieces)
    return {"bars": bars, "count": len(bars), "total": round(total, 1),
            "waste": round(len(bars) * bar - total, 1)}


def describe_plan(plan: dict, bar: float) -> str:
    """Короткая строка раскроя для спецификации: «хл.1: 1950+500 (ост. 40); хл.2: …»."""
    parts = []
    for i, b in enumerate(plan["bars"], 1):
        cuts = "+".join(f"{c['len']:g}" for c in b["cuts"])
        parts.append(f"хл.{i}: {cuts}" + (" (стык)" if b["joined"] else f" (ост. {b['rest']:g})"))
    return "; ".join(parts)


def is_seal(pr: dict | None) -> bool:
    return bool(pr) and pr.get("kind") == "seal"


def seal_section(pr: dict, glass_t: float | None = None, gap: float | None = None) -> dict:
    """Уплотнитель с лепестком (торец): П-паз надевается на кромку стекла, лепесток
    перекрывает зазор и ложится на соседнее стекло. X: 0 — кончик лепестка."""
    B = float(pr.get("depth") or 36.5)        # общая ширина
    flap = float(pr.get("flap") or 25)        # лепесток до спинки паза
    H = float(pr.get("height") or 11)
    t = float(pr.get("wall") or 1.2)
    slot = float(pr.get("slot") or pr.get("thickness_max") or 8)
    slot = min(slot, H - 2 * t)
    gt = float(glass_t or slot)
    edge = flap + t                            # торец стекла
    outline = [(0, H - t), (flap, H - t), (flap, 0), (B, 0), (B, t), (edge, t), (edge, H - t), (B, H - t), (B, H), (0, H)]
    gy = (H - gt) / 2
    ext = max(10.0, B * 0.35)
    glass = [(edge, gy), (B + ext, gy), (B + ext, gy + gt), (edge, gy + gt)]
    g = float(gap) if gap not in (None, "") else t + 2
    nb_edge = edge - g
    neighbor = [(-ext, gy), (nb_edge, gy), (nb_edge, gy + gt), (-ext, gy + gt)] if nb_edge > -ext else []
    return {"seal": True, "outline": outline, "glass": glass, "neighbor": neighbor, "B": B, "H": H, "slot": slot,
            "flap": flap, "wall": t, "glass_t": gt, "gap": g, "overlap": round(edge - g, 1),
            "out": edge, "in": B - edge, "wall_to_glass": t, "back": t}


def is_magnet(pr: dict | None) -> bool:
    return bool(pr) and pr.get("kind") == "magnet"


def magnet_section(pr: dict, glass_t: float | None = None) -> dict:
    """Магнитный уплотнитель (одна половина пары). X: 0 — линия стыка магнитов
    (для 90° — ось соседнего стекла), торец стекла на расстоянии to_axis."""
    e = float(pr.get("to_axis") or 10)          # от торца стекла до стыка/оси соседнего стекла
    seat = float(pr.get("seat") or 10)          # длина паза на стекле
    H = float(pr.get("height") or 10)
    t = float(pr.get("wall") or 1.2)
    slot = min(float(pr.get("slot") or pr.get("thickness_max") or 8), H - 2 * t)
    gt = float(glass_t or slot)
    sh = (H - slot) / 2
    outline = [(0, 0), (e + seat, 0), (e + seat, sh), (e, sh), (e, H - sh), (e + seat, H - sh), (e + seat, H), (0, H)]
    gy = (H - gt) / 2
    ext = max(10.0, (e + seat) * 0.6)
    glass = [(e, gy), (e + seat + ext, gy), (e + seat + ext, gy + gt), (e, gy + gt)]
    mag = [(t, t), (min(e - t, t + max(3.0, e * 0.45)), t), (min(e - t, t + max(3.0, e * 0.45)), H - t), (t, H - t)]
    return {"magnet": True, "angle": float(pr.get("angle") or 90), "outline": outline, "glass": glass, "magnet_pts": mag,
            "B": e + seat, "H": H, "slot": slot, "wall": t, "glass_t": gt, "to_axis": e, "seat": seat,
            "out": e, "in": seat, "wall_to_glass": e, "back": t}


def section(pr: dict, glass_t: float | None = None) -> dict:
    """Параметрическое сечение П-профиля (мм), X — от стены, Y — поперёк стекла.
    Возвращает контур профиля, прямоугольник стекла и размеры."""
    if is_seal(pr):
        return seal_section(pr, glass_t)
    if is_magnet(pr):
        return magnet_section(pr, glass_t)
    B = float(pr.get("depth") or 20)                       # ширина от стены
    H = float(pr.get("height") or (float(pr.get("thickness_max") or 10) + 2 * float(pr.get("wall") or 1.5) + 4))
    t = float(pr.get("wall") or 1.5)
    back = float(pr.get("back") or max(t, 2.0))
    slot = float(pr.get("slot") or pr.get("thickness_max") or 10)
    slot = min(slot, H - 2 * t)
    lip = max(0.0, (H - slot) / 2)                          # губки у входа в паз
    gap = (H - slot) / 2
    w2g = pr.get("wall_to_glass")
    w2g = float(w2g) if w2g not in (None, "") else max(0.0, B - float(pr.get("seat_depth") or 0))
    gt = float(glass_t or min(slot, float(pr.get("thickness_max") or slot)))
    outer = [(0, 0), (B, 0), (B, gap), (B - t, gap), (B - t, t), (back, t), (back, H - t), (B - t, H - t),
             (B - t, H - gap), (B, H - gap), (B, H), (0, H)]
    if lip <= t:  # паз во всю высоту: простая П-форма
        outer = [(0, 0), (B, 0), (B, t), (back, t), (back, H - t), (B, H - t), (B, H), (0, H)]
    gy = (H - gt) / 2
    glass = [(w2g, gy), (B + max(12.0, B * 0.5), gy), (B + max(12.0, B * 0.5), gy + gt), (w2g, gy + gt)]
    return {"outline": outer, "glass": glass, "B": B, "H": H, "slot": slot, "wall_to_glass": w2g,
            "glass_t": gt, "wall": t, "back": back, "out": w2g, "in": B - w2g}
