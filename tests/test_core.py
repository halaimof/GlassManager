"""Тесты ядра: геометрия, расчёт душевой, обработка, фурнитура, экспорт."""
import io
import math
import os
import tempfile

os.environ.setdefault("GLASSCAD_DATA", tempfile.mkdtemp(prefix="glasscad-test-"))

import ezdxf  # noqa: E402
import pytest  # noqa: E402

from app.engine import Library, resolve  # noqa: E402
from app.engine.model import new_panel  # noqa: E402
from app.engine.templates import apply_kit, apply_template, builtin_templates  # noqa: E402
from app.export.dxf_export import glass_dxf  # noqa: E402
from app.geometry.contour import build_contour  # noqa: E402
from app.geometry.formula import FormulaError, eval_formula  # noqa: E402
from app.geometry.quad import GeometryError, solve_quad  # noqa: E402


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ------------------------------------------------------------------ геометрия
def test_quad_sides_and_right_angle():
    bl, br, tr, tl = solve_quad(710, 970, 760, 950, "tl")
    assert dist(tl, tr) == pytest.approx(710)
    assert dist(tr, br) == pytest.approx(970)
    assert dist(br, bl) == pytest.approx(760)
    assert dist(bl, tl) == pytest.approx(950)
    v1 = (tr[0] - tl[0], tr[1] - tl[1])
    v2 = (bl[0] - tl[0], bl[1] - tl[1])
    assert v1[0] * v2[0] + v1[1] * v2[1] == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("corner", ["tr", "bl", "br"])
def test_quad_other_corners(corner):
    pts = solve_quad(700, 1000, 740, 980, corner)
    names = ["bl", "br", "tr", "tl"]
    i = names.index(corner)
    p, a, b = pts[i], pts[(i + 1) % 4], pts[(i - 1) % 4]
    dot = (a[0] - p[0]) * (b[0] - p[0]) + (a[1] - p[1]) * (b[1] - p[1])
    assert dot == pytest.approx(0, abs=1e-6)


def test_quad_impossible():
    with pytest.raises(GeometryError):
        solve_quad(100, 100, 1000, 100, "tl")


def test_formula():
    assert eval_formula("L / 2 + 30", {"L": 1200}) == 630
    assert eval_formula("min(A, 900)", {"A": 1000}) == 900
    with pytest.raises(FormulaError):
        eval_formula("__import__('os')", {})
    with pytest.raises(FormulaError):
        eval_formula("X + 1", {})


def test_edge_cutout_changes_contour_and_keeps_arcs():
    segs = [{"t": "line", "p1": [500, 400], "p2": [480, 400]},
            {"t": "arc", "c": [480, 430], "r": 30, "a0": 90, "a1": 270},
            {"t": "line", "p1": [480, 460], "p2": [500, 460]},
            {"t": "circle", "c": [100, 100], "r": 8}]
    r = build_contour([(0, 0), (500, 0), (500, 1000), (0, 1000)], segs)
    xs = {round(v[0], 3) for v in r["contour"]}
    assert 480.0 in xs                                  # вырез вошёл в контур
    assert any(abs(v[2]) > 0.9 for v in r["contour"])   # полуокружность сохранена как дуга (bulge≈−1)
    assert len(r["holes"]) == 1                          # внутреннее отверстие не меняет контур
    assert r["area"] == pytest.approx(500 * 1000 - (20 * 60 + math.pi * 30 ** 2 / 2), rel=1e-4)


# ------------------------------------------------------------------ расчёт душевой
def tmpl(key):
    t = next(t for t in builtin_templates() if t["builtin_key"] == key)
    return apply_template({"measurement": {"width_top": 1200, "width_bottom": 1203, "height_left": 2200}}, t)


def test_door_fixed_common_top_and_gaps():
    data = tmpl("door_fixed")
    res = resolve(data, Library())
    door, fixed = res["glasses"]
    assert door["w"] == 600
    assert fixed["w"] == pytest.approx(1200 - 600 - 4)
    assert door["y"] + door["h"] == fixed["y"] + fixed["h"] == 2000  # общий верх
    assert door["h"] == 1988                                          # перепад снизу (12 мм)
    assert not res["errors"]


def test_profile_deduction_reduces_glass():
    lib = Library({"profiles": {"p": {"id": "p", "name": "U", "data": {"depth": 20, "seat_depth": 15, "mounting_gap": 3}}}})
    data = tmpl("door_fixed")
    data["panels"][1]["edges"]["right"]["profile_id"] = "p"
    data["panels"][1]["edges"]["bottom"]["profile_id"] = "p"
    res = resolve(data, lib)
    fixed = res["glasses"][1]
    assert fixed["w"] == pytest.approx(1200 - 600 - 4 - 8)
    assert fixed["h"] == pytest.approx(2000 - 8)
    assert res["bom"]["hardware"][0]["kind"] == "profile"


def test_profile_bars_and_wall_to_glass():
    """Профиль 1587 (30×17, паз 8, от стены до стекла 8) хлыстами по 2500: справа и снизу одного стекла."""
    from app.engine.bom import merge_profiles
    from app.engine.profiles import pack, section

    pr = {"depth": 30, "height": 17, "slot": 8, "wall_to_glass": 8, "mounting_gap": 0, "wall": 1.5,
          "thickness_min": 8, "thickness_max": 8, "length": 2500, "cut_allowance": 5}
    lib = Library({"profiles": {"p": {"id": "p", "name": "1587-2500-5", "data": pr}}})
    data = tmpl("door_fixed")
    data["measurement"].update({"width_top": 1200, "height_left": 2000})
    data["panels"][1]["edges"]["right"]["profile_id"] = "p"
    data["panels"][1]["edges"]["bottom"]["profile_id"] = "p"
    res = resolve(data, lib)
    fixed = res["glasses"][1]
    assert fixed["h"] == pytest.approx(2000 - 8)                 # вычет = от стены до стекла
    row = next(r for r in res["bom"]["hardware"] if r["kind"] == "profile")
    # низ идёт до стены (+8), вертикаль стоит на нижнем профиле (−(30−8))
    assert [p["len"] for p in row["pieces"]] == [round(fixed["h"] + 8 - 30), round(fixed["w"] + 8)]
    band = {b["side"]: b for b in fixed["profile_bands"]}
    assert min(pt[1] for pt in band["right"]["pts"]) == pytest.approx(max(pt[1] for pt in band["bottom"]["pts"]))
    # режим «вертикальный до пола»
    pr["corner"] = "vertical"
    row2 = next(r for r in resolve(data, lib)["bom"]["hardware"] if r["kind"] == "profile")
    assert [p["len"] for p in row2["pieces"]] == [round(fixed["h"] + 8), round(fixed["w"] - 22)]
    pr["corner"] = "horizontal"
    # 1970 + 596 не влезают в один хлыст 2500 → 2 хлыста, один профиль на двух сторонах
    assert row["qty"] == 2 and row["unit"] == "хлыст" and row["length"] == 2500
    # общий раскрой по заказу: два таких изделия — отрезки 580 ложатся в остатки
    merged = merge_profiles([res["bom"], res["bom"]], ["1. ", "2. "])
    assert merged[0]["qty"] == 3 and len(merged[0]["pieces"]) == 4
    # на 20 мм длиннее хлыста — уже 2 хлыста
    assert pack([{"len": 2520, "label": "x"}], 2500, 5)["count"] == 2
    assert pack([{"len": 2490, "label": "x"}], 2500, 5)["count"] == 1
    assert pack([{"len": 1200, "label": "a"}, {"len": 1290, "label": "b"}], 2500, 5)["count"] == 1
    assert pack([{"len": 1200, "label": "a"}, {"len": 1300, "label": "b"}], 2500, 5)["count"] == 2
    sec = section(pr, 8)
    assert sec["B"] == 30 and sec["H"] == 17 and sec["wall_to_glass"] == 8 and sec["glass"][0][0] == 8
    # стекло 10 мм в паз 8 — предупреждение
    data["settings"]["thickness"] = 10
    assert any("толще" in w for w in resolve(data, lib)["warnings"])


def test_seal_with_flap_on_door_glass_joint():
    """Уплотнитель 36,5 (паз 8, лепесток 25) на кромке двери к глухарю: вычет не меняет, лепесток перекрывает зазор."""
    seal = {"kind": "seal", "depth": 36.5, "flap": 25, "height": 11, "slot": 8, "wall": 1.2, "length": 2200}
    lib = Library({"profiles": {"s": {"id": "s", "name": "Уплотнитель 36,5", "data": seal}}})
    data = tmpl("door_fixed")
    base = resolve(data, Library())
    data["panels"][0]["edges"]["right"]["profile_id"] = "s"
    res = resolve(data, lib)
    door = res["glasses"][0]
    assert door["w"] == pytest.approx(base["glasses"][0]["w"])        # размеры стекол не меняются
    band = door["profile_bands"][0]
    info = band["seal_info"]
    assert info["gap"] == pytest.approx(4) and info["overlap"] == pytest.approx(25 + 1.2 - 4)
    xs = [pt[0] for pt in band["pts"]]
    assert max(xs) == pytest.approx(door["w"] + 26.2) and min(xs) == pytest.approx(door["w"] - 10.3)
    row = next(r for r in res["bom"]["hardware"] if r["kind"] == "profile")
    assert row["category"] == "Уплотнитель" and row["qty"] == 1 and row["pieces"][0]["len"] == round(door["h"])
    seal["flap"] = 2
    assert any("не перекрывает" in w for w in resolve(data, lib)["warnings"])


def test_magnet_corner_and_plan_view():
    """Угловая: магнитный уплотнитель 90° (10 мм до оси соседнего стекла) на угловых кромках; вид сверху."""
    mag = {"kind": "magnet", "angle": 90, "to_axis": 10, "height": 10, "slot": 8, "length": 2500}
    lib = Library({"profiles": {"m": {"id": "m", "name": "Магнит 90°", "data": mag}}})
    data = tmpl("corner")
    data["measurement"].update({"width_top": 1200, "height_left": 2000, "depth": 900})
    base = resolve(data, Library())
    data["panels"][1]["edges"]["right"]["profile_id"] = "m"
    data["panels"][2]["edges"]["left"]["profile_id"] = "m"
    res = resolve(data, lib)
    fb = {g["id"]: g for g in base["glasses"]}
    for g in res["glasses"][1:]:
        assert g["w"] == pytest.approx(fb[g["id"]]["w"] - 14)        # 10 до оси + половина толщины 8
    plan = res["plan"]
    kinds = [it["kind"] for it in plan["items"]]
    assert kinds.count("glass") == 3 and "swing" in kinds and kinds.count("magnet") == 2 and "wall" in kinds
    side = next(it for it in plan["items"] if it["kind"] == "glass" and it["plane"] == "side")
    assert side["pts"][0][0] == pytest.approx(1200 - 8)
    # 180°: магнитная пара дверь–дверь → зазор = сумма
    d2 = tmpl("fixed_door_fixed")
    d2["panels"][0]["edges"]["right"]["profile_id"] = "m"
    d2["panels"][1]["edges"]["left"]["profile_id"] = "m"
    mag["angle"] = 180
    gl = resolve(d2, lib)["glasses"]
    assert gl[1]["x"] - (gl[0]["x"] + gl[0]["w"]) == pytest.approx(20)
    # открывание двери: внутрь / в обе стороны
    d3 = tmpl("door_fixed")
    swings = lambda d: [it for it in resolve(d, Library())["plan"]["items"] if it["kind"] == "swing"]  # noqa: E731
    assert [x["dir"] for x in swings(d3)] == ["out"] and swings(d3)[0]["to"][1] < 0
    d3["panels"][0]["opening"] = "in"
    assert [x["dir"] for x in swings(d3)] == ["in"] and swings(d3)[0]["to"][1] > 0
    d3["panels"][0]["opening"] = "both"
    d3["panels"][0]["hinge_side"] = "left"
    sw = swings(d3)
    assert sorted(x["dir"] for x in sw) == ["in", "out"] and all(x["hinge"][0] == pytest.approx(0, abs=50) for x in sw)
    # задевание: широкая дверь внутрь упирается в заднюю стену угловой
    d4 = tmpl("corner")
    d4["measurement"].update({"width_top": 1200, "height_left": 2000, "depth": 900})
    d4["panels"][0]["width"] = {"mode": "value", "value": 1000, "formula": ""}
    d4["panels"][0]["opening"] = "in"
    d4["panels"][0]["hinge_side"] = "left"
    r4 = resolve(d4, Library())
    assert any("задевает" in w and "стену" in w for w in r4["warnings"])
    assert any(it["kind"] == "clash" for it in r4["plan"]["items"])
    d4["panels"][0]["opening"] = "out"
    assert not any("задевает" in w for w in resolve(d4, Library())["warnings"])
    # петли в одну сторону, а дверь «в обе стороны» — предупреждение; маятниковые — авто «в обе»
    hinge = {"id": "h", "name": "Петля 90", "data": {"category_id": "c", "connection": "glass-glass", "swing": "one", "sides": []}}
    lib2 = Library({"hardware": {"h": hinge}, "categories": {"c": {"id": "c", "name": "Петли", "data": {}}}})
    d5 = tmpl("door_fixed")
    d5["hardware"] = [{"id": "i1", "model_id": "h", "targets": {"A": {"panel_id": d5["panels"][0]["id"], "edge": "right"}}, "qty": 2}]
    d5["panels"][0]["opening"] = "both"
    assert any("в одну сторону" in w for w in resolve(d5, lib2)["warnings"])
    hinge["data"]["swing"] = "both"
    d5["panels"][0]["opening"] = None
    assert sorted(x["dir"] for x in [it for it in resolve(d5, lib2)["plan"]["items"] if it["kind"] == "swing"]) == ["in", "out"]
    sl = resolve(tmpl("sliding"), Library())["plan"]
    assert any(it["kind"] == "arrow" for it in sl["items"])


def test_sliding_system():
    """Раздвижная на треке: ширины с перехлёстом, низ 5/10, отверстия, трек, спецификация, сечение, план."""
    data = tmpl("sliding")
    assert data["sliding"]["enabled"]
    data["measurement"] = {"width_top": 1400, "height_left": 2000}
    data["settings"]["top_mode"] = "fixed"
    data["settings"]["top_height"] = 2000
    res = resolve(data, Library())
    fixed, door = res["glasses"]
    assert fixed["w"] == pytest.approx(700) and door["w"] == pytest.approx(750)
    assert fixed["y"] == pytest.approx(5) and door["y"] == pytest.approx(10)
    assert door["x"] + door["w"] == pytest.approx(1400)
    assert len(fixed["holes"]) == 2 and fixed["holes"][0]["c"][1] == pytest.approx(fixed["h"] - 65)
    assert len(door["holes"]) == 4
    sl = res["sliding"]
    assert sl["track_length"] == 1400 and sl["overlap"] == pytest.approx(50)
    names = [r["name"] for r in res["bom"]["hardware"]]
    assert "Трек 30×10" in names and "Ролик" in names
    assert sl["section"]["items"] and sl["section"]["dims"]
    plan = res["plan"]
    pg = {it["id"]: it for it in plan["items"] if it["kind"] == "glass"}
    assert max(p[1] for p in pg[door["id"]]["pts"]) == pytest.approx(-35)
    # 3 крепления при ширине > 1000
    data["sliding"]["fixed_width"] = "1100"
    data["measurement"]["width_top"] = 1800
    assert len(resolve(data, Library())["glasses"][0]["holes"]) == 3
    # направляющая BE-238: у края двери, проверки паза и посадки
    r2 = resolve(data, Library())
    d2 = r2["glasses"][1]
    assert r2["sliding"]["front_guide"][0] == pytest.approx(d2["x"]) and r2["sliding"]["front_guide"][3] == 23
    assert not any("направляющ" in w for w in r2["warnings"])
    data["sliding"]["door_bottom"] = 3
    assert any("ниже дна паза" in w for w in resolve(data, Library())["warnings"])
    data["sliding"]["door_bottom"] = 10
    data["settings"]["thickness"] = 16
    assert any("не входит в паз" in w for w in resolve(data, Library())["warnings"])
    # дверь слева, неподвижное справа (стекла в другом порядке) — без наложения и ложного предупреждения
    d6 = tmpl("sliding")
    d6["measurement"] = {"width_top": 1200, "height_left": 2100}
    d6["panels"].reverse()
    r6 = resolve(d6, Library())
    dr6, fx6 = r6["glasses"]
    assert dr6["x"] == pytest.approx(0) and fx6["x"] + fx6["w"] == pytest.approx(1200)
    assert fx6["x"] - (dr6["x"] + dr6["w"]) == pytest.approx(-50)
    assert not any("Сумма ширин" in w for w in r6["warnings"])
    # walk-in и зеркала: свободный край — проём не обязан заполняться
    for key in ("walkin", "single"):
        assert not any("Сумма ширин" in w for w in resolve(tmpl(key), Library())["warnings"])
    data["sliding"]["enabled"] = False
    assert not resolve(data, Library())["sliding"]


def test_manual_override_wins():
    data = tmpl("door_fixed")
    data["panels"][1]["width_override"] = 555.5
    res = resolve(data, Library())
    assert res["glasses"][1]["w"] == 555.5


def test_sliding_formulas():
    data = tmpl("sliding")
    data["sliding"]["enabled"] = False  # старый режим: формулы шаблона
    res = resolve(data, Library())
    st, door = res["glasses"]
    assert st["w"] == 600 and door["w"] == 630
    assert door["x"] + door["w"] == pytest.approx(1200)


def test_corner_two_planes():
    data = tmpl("corner")
    data["measurement"]["depth"] = 900
    res = resolve(data, Library())
    side = [g for g in res["glasses"] if g["plane"] == "side"][0]
    assert side["w"] == 900
    assert len(res["planes"]) == 2


# ------------------------------------------------------------------ обработка
def test_hole_keeps_offset_from_right_edge_after_resize():
    data = tmpl("door_fixed")
    door = data["panels"][0]
    data["operations"] = [{"id": "h1", "panel_id": door["id"], "type": "hole", "d": 12,
                           "x": {"ref": "right", "value": 60}, "y": {"ref": "top", "value": 100}}]
    for w in (600, 720):
        door["width"]["value"] = w
        g = resolve(data, Library())["glasses"][0]
        assert g["holes"][0]["c"] == pytest.approx([w - 60, g["h"] - 100])


def test_group_mirror_and_repeat():
    data = tmpl("sliding")
    data["sliding"]["enabled"] = False
    sd = data["panels"][1]
    data["operations"] = [{"id": "g", "panel_id": sd["id"], "type": "group", "mirror": "x",
                           "repeat": {"count": 2, "step": 50, "dir": "v"},
                           "items": [{"d": 16, "x": {"ref": "left", "value": 80}, "y": {"ref": "top", "value": 30}}]}]
    g = resolve(data, Library())["glasses"][1]
    cs = sorted((round(h["c"][0], 3), round(h["c"][1], 3)) for h in g["holes"])
    w, hh = g["w"], g["h"]
    assert cs == sorted([(80, hh - 30), (80, hh - 80), (w - 80, hh - 30), (w - 80, hh - 80)])


def test_axis_binding():
    data = tmpl("door_fixed")
    data["axes"] = [{"id": "ax", "name": "Ось петли", "ref": "top", "offset": 250}]
    data["operations"] = [{"id": "h", "panel_id": data["panels"][0]["id"], "type": "hole", "d": 10,
                           "x": {"ref": "left", "value": 50}, "y": {"ref": "axis", "value": 0, "axis_id": "ax"}}]
    res = resolve(data, Library())
    door = res["glasses"][0]
    assert door["holes"][0]["c"][1] + door["y"] == pytest.approx(2000 - 250)


# ------------------------------------------------------------------ фурнитура
def _hinge_lib():
    prims_a = [{"id": "e", "segs": [{"t": "line", "p1": [0, -80], "p2": [0, 80]}], "snaps": []},
               {"id": "c1", "segs": [{"t": "circle", "c": [-25, 22], "r": 8}], "snaps": []}]
    prims_b = [{"id": "e", "segs": [{"t": "line", "p1": [0, -80], "p2": [0, 80]}], "snaps": []},
               {"id": "n", "segs": [{"t": "line", "p1": [0, -30], "p2": [20, -30]}, {"t": "line", "p1": [20, -30], "p2": [20, 30]},
                                    {"t": "line", "p1": [20, 30], "p2": [0, 30]}], "snaps": []}]
    hinge = {"id": "hg", "name": "Петля", "data": {"connection": "glass-glass", "joint_gap": 5, "sides": [
        {"key": "A", "dxf_id": "da", "roles": {"e": "aux"}, "edge_pid": "e", "glass_side": "left", "anchor": [0, 0]},
        {"key": "B", "dxf_id": "db", "roles": {"e": "aux"}, "edge_pid": "e", "glass_side": "right", "anchor": [0, 0]}]}}
    kit = {"id": "k", "items": [{"model_id": "hg", "placement": "hinge", "positions": [{"ref": "top", "offset": 250}]}]}
    return Library({"hardware": {"hg": hinge}}, {"da": {"data": {"primitives": prims_a}}, "db": {"data": {"primitives": prims_b}}}), kit


def test_hinge_applies_both_sides_and_gap():
    lib, kit = _hinge_lib()
    data = apply_kit(tmpl("fixed_door"), kit, lib)
    res = resolve(data, lib)
    fixed, door = res["glasses"]
    assert door["x"] - (fixed["x"] + fixed["w"]) == pytest.approx(5)  # зазор петли из базы
    assert len(fixed["holes"]) == 1                                   # сторона A — отверстие на глухаре
    hx, hy = fixed["holes"][0]["c"]
    assert hx == pytest.approx(fixed["w"] - 25)
    assert hy + fixed["y"] == pytest.approx(2000 - 250 + 22)
    xs = [v[0] for v in door["contour"]]
    assert min(xs) == pytest.approx(0) and any(abs(x - 20) < 1e-6 for x in xs)  # вырез на левой кромке двери
    assert door["cut_boxes"]


def test_dxf_export_layers_and_scale():
    lib, kit = _hinge_lib()
    res = resolve(apply_kit(tmpl("fixed_door"), kit, lib), lib)
    g = res["glasses"][1]
    raw = glass_dxf(g, axes=res["axes"])
    doc = ezdxf.read(io.StringIO(raw.decode("utf-8")))
    msp = doc.modelspace()
    layers = {e.dxf.layer for e in msp}
    assert {"GLASS", "DIM", "TEXT"} <= layers
    assert "AUX" not in layers
    poly = next(e for e in msp if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == "GLASS")
    xs = [p[0] for p in poly.get_points("xy")]
    ys = [p[1] for p in poly.get_points("xy")]
    assert max(xs) - min(xs) == pytest.approx(g["w"])
    assert max(ys) - min(ys) == pytest.approx(g["h"])


def test_dxf_import_roundtrip(tmp_path):
    from app.hardware_dxf import parse_dxf
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = 4
    m = doc.modelspace()
    m.add_line((0, 0), (0, 100), dxfattribs={"layer": "AUX"})
    m.add_lwpolyline([(0, 0, 0), (10, 0, 1), (10, 20, 0), (0, 20, 0)], format="xyb")
    m.add_circle((5, 50), 8)
    f = tmp_path / "x.dxf"
    doc.saveas(f)
    r = parse_dxf(f)
    kinds = sorted(p["etype"] for p in r["primitives"])
    assert kinds == ["CIRCLE", "LINE", "LWPOLYLINE"]
    poly = next(p for p in r["primitives"] if p["etype"] == "LWPOLYLINE")
    arc = next(s for s in poly["segs"] if s["t"] == "arc")
    assert arc["r"] == pytest.approx(10) and arc["c"] == pytest.approx([10, 10])
    labels = {s["label"] for p in r["primitives"] for s in p["snaps"]}
    assert {"Центр", "Середина", "Конечная точка"} <= labels


def test_new_panel_has_stable_id():
    p = new_panel("door")
    assert len(p["id"]) == 32 and p["name"] == "Дверь"


def test_cutout_anchor_edge_and_flush_notch():
    data = tmpl("door_fixed")
    door = data["panels"][0]
    # новый вырез: правый край вплотную к кромке, верх выреза в 300 мм от верха
    data["operations"] = [{"id": "c", "panel_id": door["id"], "type": "cutout", "w": 20, "h": 63, "r": 5,
                           "anchor": {"x": "edge", "y": "edge"},
                           "x": {"ref": "right", "value": 0}, "y": {"ref": "top", "value": 300}}]
    g = resolve(data, Library())["glasses"][0]
    x0, y0, x1, y1 = g["cut_boxes"][0]
    assert (x0, x1) == pytest.approx((g["w"] - 20, g["w"]))
    assert (y0, y1) == pytest.approx((g["h"] - 363, g["h"] - 300))
    # на кромке нет «рожек»: точки контура на правой кромке только вне выреза
    on_edge = [v[1] for v in g["contour"] if abs(v[0] - g["w"]) < 1e-6]
    assert all(y <= y0 + 1e-6 or y >= y1 - 1e-6 for y in on_edge)
    # размерная цепочка по Y справа идёт до краёв выреза: 300 и 63
    texts = [d["text"] for d in g["dims"] if d["t"] == "lin" and d["side"] == "right" and d["level"] == 1]
    assert "300" in texts and "63" in texts


def test_cutout_without_anchor_keeps_old_center_behaviour():
    data = tmpl("door_fixed")
    door = data["panels"][0]
    data["operations"] = [{"id": "c", "panel_id": door["id"], "type": "cutout", "w": 40, "h": 60, "r": 0,
                           "x": {"ref": "right", "value": 0}, "y": {"ref": "top", "value": 300}}]
    g = resolve(data, Library())["glasses"][0]
    x0, y0, x1, y1 = g["cut_boxes"][0]
    assert x0 == pytest.approx(g["w"] - 20) and (y1 - y0) == pytest.approx(60)


def test_edge_line_marked_as_processing_does_not_inflate_cut_size():
    segs = [{"t": "line", "p1": [500, 400], "p2": [480, 400]}, {"t": "line", "p1": [480, 400], "p2": [480, 463]},
            {"t": "line", "p1": [480, 463], "p2": [500, 463]}, {"t": "line", "p1": [500, 392.5], "p2": [500, 470.5]}]
    r = build_contour([(0, 0), (500, 0), (500, 1000), (0, 1000)], segs)
    assert [b[3] - b[1] for b in r["cut_boxes"]] == [pytest.approx(63)]


def test_dimension_layout_outside_and_without_overlaps():
    from app.export.dimlayout import layout_dims, ops_extent, text_w

    lib, kit = _hinge_lib()
    data = apply_kit(tmpl("fixed_door"), kit, lib)
    data["operations"] = [{"id": "g", "panel_id": data["panels"][1]["id"], "type": "group", "mirror": "x",
                           "repeat": {"count": 3, "step": 8, "dir": "v"},
                           "items": [{"d": 10, "x": {"ref": "left", "value": 40}, "y": {"ref": "top", "value": 30}}]}]
    res = resolve(data, lib)
    for g in res["glasses"]:
        th = 12.0
        ops = layout_dims(g["dims"], (0, 0, g["w"], g["h"]), th * 3, th, th * 0.8)
        boxes = []
        for op in ops:
            if op[0] != "text":
                continue
            (x, y), text, ang, al_ = op[1], op[2], op[3], op[5]
            w = text_w(text, op[4])
            if ang == 90:
                box = (x - th * 0.75, y - w / 2, x, y + w / 2)
            elif al_ == "left":
                box = (x, y, x + w, y + th * 0.75)
            elif al_ == "right":
                box = (x - w, y, x, y + th * 0.75)
            else:
                box = (x - w / 2, y, x + w / 2, y + th * 0.75)
            if op[3] in (0, 90):
                # текст размеров — снаружи стекла
                assert box[2] <= 0 + 1e-6 or box[0] >= g["w"] - 1e-6 or box[3] <= 0 + 1e-6 or box[1] >= g["h"] - 1e-6, (text, box)
            boxes.append((box, text))
        for i, (a, ta) in enumerate(boxes):
            for b, tb in boxes[i + 1:]:
                overlap = min(a[2], b[2]) - max(a[0], b[0]) > 0.5 and min(a[3], b[3]) - max(a[1], b[1]) > 0.5
                assert not overlap, (ta, a, tb, b)
        assert ops_extent(ops, th)


def _corner_lib():
    con = {"id": "con", "name": "21-062", "data": {"connection": "glass-glass", "sides": [
        {"key": "A", "label": "Стекло 1", "cutouts": [{"u": 0, "depth": 24, "h": 20, "r": 10}]},
        {"key": "B", "label": "Стекло 2", "edge_deduction": 12}]}}
    kit = {"id": "k", "items": [{"model_id": "con", "placement": "corner",
                                 "positions": [{"ref": "top", "offset": 150}, {"ref": "bottom", "offset": 150}]}]}
    return Library({"hardware": {"con": con}}), kit


def test_corner_connector_parametric_cutout_and_deduction():
    lib, kit = _corner_lib()
    data = tmpl("corner")
    data["measurement"]["depth"] = 900
    data = apply_kit(data, kit, lib)
    assert len(data["hardware"]) == 2
    data["settings"]["node_details"] = True
    res = resolve(data, lib)
    front = [g for g in res["glasses"] if g["plane"] == "front"][-1]
    side = [g for g in res["glasses"] if g["plane"] == "side"][0]
    assert side["w"] == pytest.approx(900 - 12)               # вычет стороны B на угловой кромке
    assert len(front["cut_boxes"]) == 2
    x0, y0, x1, y1 = front["cut_boxes"][0]
    assert (x1 - x0, y1 - y0) == (pytest.approx(24), pytest.approx(20))
    assert (y0 + y1) / 2 == pytest.approx(150)                 # центр выреза — на оси узла
    # полукруг R10 сохранён дугами (не ломаной): суммарно 180° на каждый вырез
    import math as _m
    sweep = sum(4 * _m.degrees(_m.atan(abs(v[2]))) for v in front["contour"] if abs(v[2]) > 1e-9)
    assert sweep == pytest.approx(360, abs=0.01)
    nodes = res["nodes"]
    assert len(nodes) == 1 and nodes[0]["qty"] == 2 and len(nodes[0]["positions"]) == 2
    texts = {d.get("text") for d in nodes[0]["views"][0]["dims"]}
    assert {"24", "20", "R10"} <= texts


def test_node_details_off_by_default():
    lib, kit = _corner_lib()
    data = apply_kit(tmpl("corner"), kit, lib)
    assert resolve(data, lib)["nodes"] == []


def test_notch_with_relief_ears_dims_to_edge_opening():
    """Вырез с круглыми «ушками» в углах: вдоль кромки размер — проём на кромке (63), а не габарит с ушками."""
    from shapely.geometry import Point as SP, box as sbox

    from app.engine.dims import glass_dims

    shape = sbox(460, 400, 510, 463).union(SP(465, 400).buffer(8, 64)).union(SP(465, 463).buffer(8, 64))
    pts = list(shape.exterior.coords)
    segs = [{"t": "line", "p1": list(a), "p2": list(b)} for a, b in zip(pts, pts[1:])]
    outline = [(0, 0), (500, 0), (500, 1000), (0, 1000)]
    r = build_contour(outline, segs)
    g = {"w": 500, "h": 1000, "outline": outline, "shape_type": "rect", **r}
    right = [d for d in glass_dims(g) if d["t"] == "lin" and d["side"] == "right" and d["level"] == 1]
    texts = [d["text"] for d in right]
    assert texts == ["400", "63", "537"]          # снизу: до проёма, проём на кромке, до верха
    top = [d["text"] for d in glass_dims(g) if d["t"] == "lin" and d["side"] == "top"]
    assert top == ["457", "43"]                   # глубина — до самой глубокой точки (с ушками)


def _ear_notch_segs():
    """Вырез на правой кромке x=500: проём y 400..464, «ушки» R10 с центрами на стенке x=459."""
    return [
        {"t": "line", "p1": [510, 464], "p2": [469, 464]},
        {"t": "arc", "c": [459, 464], "r": 10, "a0": 0, "a1": 270},
        {"t": "line", "p1": [459, 454], "p2": [459, 410]},
        {"t": "arc", "c": [459, 400], "r": 10, "a0": 90, "a1": 0},
        {"t": "line", "p1": [469, 400], "p2": [510, 400]},
        {"t": "line", "p1": [510, 400], "p2": [510, 464]},
    ]


def test_node_view_dimensions_the_cutout_itself():
    from app.engine.nodes import _view

    outline = [(0, 0), (500, 0), (500, 1000), (0, 1000)]
    r = build_contour(outline, _ear_notch_segs())
    g = {"w": 500, "h": 1000, "outline": outline, "shape_type": "rect", **r}
    v = _view(g, [449, 390, 500, 474], "right")
    texts = [d.get("text") for d in v["dims"]]
    assert "64" in texts            # проём на кромке
    assert "31" in texts and "41" in texts   # глубины от кромки: начало дуги, центр/стенка
    assert "44" in texts            # прямая стенка между дугами
    assert "R10" in texts
    perp = [d for d in v["dims"] if d["t"] == "lin" and d["side"] == "top"]
    assert all(min(d["p1"][0], d["p2"][0]) < 500 and max(d["p1"][0], d["p2"][0]) == 500 for d in perp)  # каждая — от кромки


def test_processing_on_wrong_glass_side_is_reported():
    """Сторона узла с перепутанной стороной стекла: вырез уходит наружу — должно быть понятное предупреждение."""
    segs = [{"t": "line", "p1": [500, 470], "p2": [520, 470]}, {"t": "line", "p1": [520, 470], "p2": [520, 530]},
            {"t": "line", "p1": [520, 530], "p2": [500, 530]}]  # вырез нарисован снаружи правой кромки
    r = build_contour([(0, 0), (500, 0), (500, 1000), (0, 1000)], segs)
    assert r["cut_boxes"] == []
    assert any("вне стекла" in w and "Где стекло относительно края" in w for w in r["warnings"])


def test_side_without_edge_line_infers_edge_and_glass_side_from_cutout():
    """Сторона B без указанного края: кромка — по концам открытого выреза, стекло — со стороны выреза."""
    prims_b = [{"id": "n", "segs": [{"t": "line", "p1": [100, 10], "p2": [120, 10]}, {"t": "line", "p1": [120, 10], "p2": [120, 72]},
                                    {"t": "line", "p1": [120, 72], "p2": [100, 72]}]}]   # вырез вправо от кромки x=100
    hw = {"id": "h", "name": "Петля", "data": {"connection": "glass-glass", "sides": [
        {"key": "A", "holes": [{"u": 0, "v": 25, "d": 16}]},
        {"key": "B", "dxf_id": "db", "roles": {}, "edge_pid": None, "glass_side": "left", "anchor": None}]}}
    lib = Library({"hardware": {"h": hw}}, {"db": {"data": {"primitives": prims_b}}})
    free = {k: {"kind": "free"} for k in ("left", "right", "top", "bottom")}
    panels = [{"id": f"p{i}", "name": n, "type": "fixed", "width": {"mode": "value", "value": 600},
               "height_override": 1000, "edges": dict(free)} for i, n in enumerate(("A", "B"))]
    res = resolve({"panels": panels, "hardware": [{"id": "i", "model_id": "h",
                   "targets": {"A": {"panel_id": "p0", "edge": "right"}, "B": {"panel_id": "p1", "edge": "left"}},
                   "pos": {"ref": "center", "offset": 0}}]}, lib)
    gb = res["glasses"][1]
    assert len(gb["cut_boxes"]) == 1
    x0, y0, x1, y1 = gb["cut_boxes"][0]
    assert (x0, x1) == (pytest.approx(0), pytest.approx(20))          # вырез на левой кромке стекла B, глубина 20
    assert (y0 + y1) / 2 == pytest.approx(500) and y1 - y0 == pytest.approx(62)


def test_side_with_edge_line_as_processing_and_auto_center():
    """Как у пользователя: вырез с «ушками», вдоль кромки нарисован отрезок с ролью «Обработка»,
    край не указан, точка привязки поставлена не в центр. Ожидаем: кромка и сторона стекла — по вырезу,
    точка привязки — центр выреза, линия кромки не режет стекло."""
    ear = [
        {"t": "line", "p1": [80, 73.5], "p2": [107, 73.5]},
        {"t": "arc", "c": [117, 66], "r": 12, "a0": 128.69, "a1": 321.06},   # верхнее «ушко» (дуга)
        {"t": "line", "p1": [126.33, 58.46], "p2": [126.33, 23.54]},
        {"t": "arc", "c": [117, 16], "r": 12, "a0": 38.94, "a1": 231.31},    # нижнее «ушко»
        {"t": "line", "p1": [107, 8.5], "p2": [80, 8.5]},
    ]
    from app.geometry.prims import seg_start, seg_end
    # стыкуем концы дуг с отрезками точно
    ear[0]["p2"] = list(seg_start(ear[1]))
    ear[2]["p1"] = list(seg_end(ear[1]))
    ear[2]["p2"] = list(seg_start(ear[3]))
    ear[4]["p1"] = list(seg_end(ear[3]))
    prims = [{"id": "n", "segs": ear}, {"id": "edge_as_op", "segs": [{"t": "line", "p1": [80, -20], "p2": [80, 100]}]}]
    hw = {"id": "h", "name": "Петля", "data": {"connection": "glass-glass", "sides": [
        {"key": "A", "holes": [{"u": 0, "v": 25, "d": 16}]},
        {"key": "B", "dxf_id": "db", "roles": {}, "edge_pid": None, "glass_side": "left", "anchor": [80, 41.0 + 30]}]}}
    lib = Library({"hardware": {"h": hw}}, {"db": {"data": {"primitives": prims}}})
    free = {k: {"kind": "free"} for k in ("left", "right", "top", "bottom")}
    panels = [{"id": f"p{i}", "name": n, "type": "fixed", "width": {"mode": "value", "value": 600},
               "height_override": 1000, "edges": dict(free)} for i, n in enumerate(("A", "B"))]
    res = resolve({"panels": panels, "hardware": [{"id": "i", "model_id": "h",
                   "targets": {"A": {"panel_id": "p0", "edge": "right"}, "B": {"panel_id": "p1", "edge": "left"}},
                   "pos": {"ref": "center", "offset": 0}}]}, lib)
    gb = res["glasses"][1]
    assert len(gb["cut_boxes"]) == 1, res["warnings"]
    opening = gb["cut_feats"][0]["open"]
    ys = sorted(p[1] for p in opening)
    assert ys[1] - ys[0] == pytest.approx(65)                      # проём 73.5 − 8.5
    assert (ys[0] + ys[1]) / 2 == pytest.approx(500)               # центр выреза — на оси узла (центр высоты)
    assert not res["warnings"]


@pytest.mark.parametrize("H,R,W,bottom", [(2500, 1857, 1245, 1088.24), (2500, 1250, 1245, None)])
def test_mirror_straight_plus_arc_shapes(H, R, W, bottom):
    from app.geometry.shapes import straight_plus_arc, polygon_with_arcs
    sp = straight_plus_arc(H, R, W)
    pts, arcs, edges = polygon_with_arcs(sp["points"], sp["arcs"])
    assert max(p[0] for p in pts) == pytest.approx(W, abs=0.01)
    assert max(p[1] for p in pts) == pytest.approx(H, abs=0.05)
    assert len(arcs) == 1 and arcs[0]["r"] == pytest.approx(R)
    if bottom:
        assert sp["points"][1][0] == pytest.approx(bottom, abs=0.01)


def test_mirror_with_light_and_cabinet_cutout():
    p = {"id": "m", "name": "Зеркало", "type": "mirror", "width": {"mode": "value", "value": 800}, "height_override": 2500,
         "edges": {k: {"kind": "free"} for k in ("left", "right", "top", "bottom")},
         "shape": {"type": "straight_arc", "H": 2500, "R": 1857, "W": 1245},
         "light": {"enabled": True, "edges": [1], "stripe_w": 20, "stripe_off": 30, "led_off": 30,
                   "sensor": {"enabled": True, "d": 30, "x": {"ref": "left", "value": 250}, "y": {"ref": "bottom", "value": 1300}}}}
    ops = [{"id": "c", "panel_id": "m", "type": "cutout", "w": 900, "h": 210, "r": 0, "anchor": {"x": "edge", "y": "edge"},
            "x": {"ref": "left", "value": 0}, "y": {"ref": "bottom", "value": 430}}]
    res = resolve({"panels": [p], "operations": ops}, Library())
    g = res["glasses"][0]
    assert not res["errors"]
    assert sum(1 for v in g["contour"] if abs(v[2]) > 1e-9) == 1        # дуга R1857 — одна настоящая дуга
    left = [d["text"] for d in g["dims"] if d["t"] == "lin" and d["side"] == "left" and d["level"] == 1]
    assert left == ["430", "210", "1860"]                                # как на чертеже
    L = g["light"]
    assert L["band"] and L["led"] and 2900 < L["led_length"] < 3100      # лента по дуге ≈ 3 м
    assert L["sensor"]["c"] == [250, 1300]
    raw = glass_dxf(g)
    doc = ezdxf.read(io.StringIO(raw.decode("utf-8")))
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert {"MATTE", "LED", "GLASS"} <= layers


def test_mirror_back_mounts_and_wire():
    p = {"id": "m", "name": "Зеркало", "type": "mirror", "width": {"mode": "value", "value": 800}, "height_override": 1200,
         "edges": {k: {"kind": "free"} for k in ("left", "right", "top", "bottom")},
         "back": {"mounts": [{"type": "bracket", "w": 60, "h": 20, "x": {"ref": "left", "value": 150}, "y": {"ref": "top", "value": 150}},
                             {"type": "bracket", "w": 60, "h": 20, "x": {"ref": "right", "value": 150}, "y": {"ref": "top", "value": 150}}],
                  "wire": {"enabled": True, "d": 10, "x": {"ref": "left", "value": 100}, "y": {"ref": "top", "value": 300}}}}
    res = resolve({"panels": [p]}, Library())
    g = res["glasses"][0]
    B = g["back"]
    assert not res["warnings"]
    # по виду сзади X=150 от левого края = с лица 800-150
    assert B["mounts"][0]["back_c"] == [150, 1050] and B["mounts"][0]["c"] == [650, 1050]
    assert B["wire"]["c"] == [700, 900]
    texts = [d["text"] for d in B["dims"]]
    assert {"100", "150", "900"} <= set(texts)  # X: 100 до провода, 150 до кронштейнов; Y снизу: 900 до провода
    doc = ezdxf.read(io.StringIO(glass_dxf(g).decode("utf-8")))
    assert "BACK" in {e.dxf.layer for e in doc.modelspace()}
    # крепёж вне фигурного стекла — предупреждение
    p2 = dict(p, height_override=2500, shape={"type": "straight_arc", "H": 2500, "R": 1857, "W": 1245})
    res2 = resolve({"panels": [p2]}, Library())
    assert any("вне стекла" in w for w in res2["warnings"])
