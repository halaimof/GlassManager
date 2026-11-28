"""Спецификации: стекла, фурнитура, профили, дополнительные позиции комплекта."""
from __future__ import annotations

import math

from ..geometry.formula import FormulaError, eval_formula
from .library import Library
from .profiles import bar_length, cut_allowance, describe_plan, pack

EDGE_RU = {"left": "левая", "right": "правая", "top": "верх", "bottom": "низ"}


def formula_vars(data: dict, glasses: list[dict]) -> dict[str, float]:
    m = data.get("measurement") or {}
    widths = [float(m[k]) for k in ("width_top", "width_mid", "width_bottom") if m.get(k) not in (None, "")]
    heights = [float(m[k]) for k in ("height_left", "height_right") if m.get(k) not in (None, "")]
    doors = [g for g in glasses if g["type"] in ("door", "sliding_door")]
    fixed = [g for g in glasses if g["type"] not in ("door", "sliding_door")]
    return {
        "W": min(widths) if widths else 0.0,
        "H": min(heights) if heights else 0.0,
        "W_door": doors[0]["w"] if doors else 0.0,
        "H_door": doors[0]["h"] if doors else 0.0,
        "W_fixed": fixed[0]["w"] if fixed else 0.0,
        "H_fixed": fixed[0]["h"] if fixed else 0.0,
        "H_max": max((g["h"] for g in glasses), default=0.0),
        "W_total": sum(g["w"] for g in glasses),
        "n_doors": float(len(doors)),
        "n_glass": float(len(glasses)),
    }


def _edge_length(g: dict, edge: str) -> float:
    pts = g["outline"]
    if len(pts) == 4:
        bl, br, tr, tl = pts
        a, b = {"left": (bl, tl), "right": (br, tr), "top": (tl, tr), "bottom": (bl, br)}[edge]
        return math.hypot(b[0] - a[0], b[1] - a[1])
    return g["h"] if edge in ("left", "right") else g["w"]


def build_bom(data: dict, glasses: list[dict], lib: Library, by_id: dict[str, dict]) -> dict:
    settings = data.get("settings") or {}
    hw_color = settings.get("hardware_color") or ""
    glass_rows = []
    for g in glasses:
        glass_rows.append({
            "pos": g["pos"], "id": g["id"], "name": g["name"], "type": g["type_name"],
            "w": round(g["w"], 1), "h": round(g["h"], 1), "thickness": g["thickness"],
            "color": g["color"], "glass_type": g["glass_type"], "tempered": g["tempered"],
            "edge_work": g["edge_work"], "qty": g["qty"],
            "shape": "фигурное" if g.get("shape_type") not in (None, "rect") else "прямоугольное",
            "holes": len(g.get("holes", [])), "cutouts": len(g.get("cut_boxes", [])),
            "area": round(g["w"] * g["h"] / 1e6, 3),
        })

    hw: dict[str, dict] = {}
    for inst in data.get("hardware", []):
        model = lib.get("hardware", inst.get("model_id"))
        if not model:
            continue
        row = hw.setdefault(model["id"], {
            "kind": "hardware",
            "manufacturer": lib.manufacturer_name(model.get("manufacturer_id")),
            "article": model.get("article") or "",
            "name": model["name"],
            "category": (lib.get("categories", model.get("category_id")) or {}).get("name", ""),
            "color": model.get("color") or hw_color,
            "qty": 0, "length": None, "unit": "шт", "note": model.get("note") or "",
        })
        row["qty"] += int(inst.get("qty") or 1)

    prof: dict[str, dict] = {}
    panels = {p["id"]: p for p in data.get("panels", [])}
    for g in glasses:
        p = panels.get(g["id"])
        if not p:
            continue
        for edge, e in (p.get("edges") or {}).items():
            pr = lib.get("profiles", e.get("profile_id"))
            if not pr:
                continue
            row = prof.setdefault(pr["id"], {
                "kind": "profile", "profile_id": pr["id"],
                "manufacturer": lib.manufacturer_name(pr.get("manufacturer_id")),
                "article": pr.get("article") or "",
                "name": pr["name"],
                "category": "Уплотнитель" if pr.get("kind") in ("seal", "magnet") else "Профиль",
                "color": pr.get("color") or hw_color,
                "qty": 0, "length": None, "unit": "шт", "note": "",
                "bar": bar_length(pr), "kerf": cut_allowance(pr), "pieces": [],
                "profile": pr, "glass_t": 0.0,
            })
            row["glass_t"] = max(row["glass_t"], float(g.get("thickness") or 0))
            L = round((g.get("profile_pieces") or {}).get(edge) or _edge_length(g, edge))
            for _ in range(int(g.get("qty") or 1)):
                row["pieces"].append({"len": L, "label": f"{g['name']}: {EDGE_RU.get(edge, edge)}", "glass_id": g["id"], "edge": edge})
    for row in prof.values():
        finish_profile_row(row)

    extra = []
    variables = formula_vars(data, glasses)
    for it in data.get("extra_items", []):
        src = lib.get("hardware", it.get("model_id")) or lib.get("profiles", it.get("profile_id"))
        length = None
        lf = (it.get("length_formula") or "").strip()
        note = it.get("note") or ""
        if lf:
            try:
                length = round(eval_formula(lf, variables))
            except FormulaError as e:
                note = f"{note} [ошибка длины: {e}]".strip()
        extra.append({
            "kind": "extra",
            "manufacturer": lib.manufacturer_name((src or {}).get("manufacturer_id")),
            "article": (src or {}).get("article") or "",
            "name": (src or {}).get("name") or it.get("name") or "Позиция",
            "category": (lib.get("categories", (src or {}).get("category_id")) or {}).get("name", "") if src else "",
            "color": (src or {}).get("color") or hw_color,
            "qty": it.get("qty") or 1, "length": length, "unit": it.get("unit") or "шт", "note": note,
        })
    return {"glass": glass_rows, "hardware": list(hw.values()) + list(prof.values()) + extra}


def finish_profile_row(row: dict) -> dict:
    """Считает раскрой: сколько хлыстов купить и как резать."""
    pieces = row["pieces"]
    cuts = ", ".join(f"{p['len']:g} ({p['label']})" for p in pieces)
    if row["bar"] > 0:
        plan = pack(pieces, row["bar"], row["kerf"])
        row["plan"] = plan
        row["qty"] = plan["count"]
        row["length"] = round(row["bar"])
        row["unit"] = "хлыст"
        joined = any(b["joined"] for b in plan["bars"])
        row["note"] = (f"Отрезки: {cuts}. Раскрой: {describe_plan(plan, row['bar'])}"
                       + (". Есть отрезок длиннее хлыста — нужен стык" if joined else ""))
    else:  # длина хлыста не задана — по отрезкам
        row["plan"] = None
        row["qty"] = len(pieces)
        row["length"] = round(sum(p["len"] for p in pieces))
        row["unit"] = "м.п."
        row["note"] = f"Длина хлыста не задана. Отрезки: {cuts}"
    return row


def merge_profiles(boms: list[dict], prefixes: list[str] | None = None) -> list[dict]:
    """Общий раскрой профиля по заказу: отрезки всех изделий одного профиля — в одни хлысты."""
    merged: dict[str, dict] = {}
    for i, bom in enumerate(boms):
        pre = (prefixes[i] if prefixes else "")
        for r in bom.get("hardware", []):
            if r.get("kind") != "profile":
                continue
            m = merged.setdefault(r["profile_id"], {**{k: v for k, v in r.items() if k not in ("pieces", "plan")}, "pieces": []})
            m["glass_t"] = max(m.get("glass_t") or 0, r.get("glass_t") or 0)
            m["pieces"] += [{**p, "label": f"{pre}{p['label']}"} for p in r["pieces"]]
    return [finish_profile_row(m) for m in merged.values()]
