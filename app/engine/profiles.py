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


def section(pr: dict, glass_t: float | None = None) -> dict:
    """Параметрическое сечение П-профиля (мм), X — от стены, Y — поперёк стекла.
    Возвращает контур профиля, прямоугольник стекла и размеры."""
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
            "glass_t": gt, "wall": t, "back": back}
