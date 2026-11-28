"""Серверная генерация PDF (reportlab, векторная графика).

Режимы: client — коммерческий документ; production — спецификации и лист
на каждое стекло; full — оба. Геометрия берётся из того же результата
resolve(), что и DXF.
"""
from __future__ import annotations

import io
import math
from datetime import date
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

from ..config import FONT_DIRS
from .dimlayout import dims_extent, layout_dims
from ..geometry.prims import transform_seg

INK = colors.HexColor("#1d2329")
MUTED = colors.HexColor("#6b7680")
LINE = colors.HexColor("#c9d1d8")
ACCENT = colors.HexColor("#1f6f8b")
GLASS_FILL = colors.HexColor("#e8f3f7")
CUT = colors.HexColor("#c0392b")
DIMC = colors.HexColor("#2c3e50")
ZEBRA = colors.HexColor("#f5f7f9")
DIM_PT = 7.5      # размер шрифта размеров, пт
PT_MM = 0.3528    # мм в пункте
ARROW_MM = 2.2    # длина стрелки на листе, мм

_FONTS_OK = None


def _fonts() -> tuple[str, str]:
    global _FONTS_OK
    if _FONTS_OK:
        return _FONTS_OK
    for d in FONT_DIRS:
        reg, bold = Path(d) / "DejaVuSans.ttf", Path(d) / "DejaVuSans-Bold.ttf"
        if reg.exists() and bold.exists():
            pdfmetrics.registerFont(TTFont("GC", str(reg)))
            pdfmetrics.registerFont(TTFont("GC-Bold", str(bold)))
            _FONTS_OK = ("GC", "GC-Bold")
            return _FONTS_OK
    _FONTS_OK = ("Helvetica", "Helvetica-Bold")  # без кириллицы — установите fonts-dejavu-core
    return _FONTS_OK


def n(v) -> str:
    if v is None or v == "":
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if abs(f - round(f)) < 0.05:
        return str(int(round(f)))
    return f"{f:.1f}".replace(".", ",")


def fmt_date(s: str | None) -> str:
    if not s:
        return date.today().strftime("%d.%m.%Y")
    try:
        y, m, d = s[:10].split("-")
        return f"{d}.{m}.{y}"
    except ValueError:
        return s


class Doc:
    """Список страниц-функций → нумерация «Лист N из M» без второго прохода по данным."""

    def __init__(self, order: dict, company: dict):
        self.order = order
        self.company = company
        self.pages: list[tuple[tuple[float, float], callable]] = []
        self.F, self.FB = _fonts()

    def add(self, size, fn):
        self.pages.append((size, fn))

    def render(self) -> bytes:
        buf = io.BytesIO()
        c = rl_canvas.Canvas(buf, pagesize=A4)
        c.setTitle(f"Заказ {self.order.get('number') or ''}")
        c.setAuthor(self.company.get("name") or "GlassManager")
        c.setCreator("GlassManager · www.web82.ru")
        total = len(self.pages)
        for i, (size, fn) in enumerate(self.pages, 1):
            c.setPageSize(size)
            fn(c, size)
            self.footer(c, size, i, total)
            c.showPage()
        c.save()
        return buf.getvalue()

    # ---------------------------------------------------------------- оформление
    def footer(self, c, size, i, total):
        W, _H = size
        c.setStrokeColor(LINE)
        c.setLineWidth(0.5)
        c.line(15 * mm, 13 * mm, W - 15 * mm, 13 * mm)
        c.setFont(self.F, 7.5)
        c.setFillColor(MUTED)
        left = f"Заказ №{self.order.get('number') or '—'}   ·   Лист {i} из {total}"
        c.drawString(15 * mm, 9 * mm, left)
        contacts = "   ·   ".join(x for x in (self.company.get("phone"), self.company.get("email"),
                                              self.company.get("address")) if x)
        c.drawCentredString(W / 2, 9 * mm, contacts)
        c.drawRightString(W - 15 * mm, 9 * mm, f"GlassManager   ·   {fmt_date(self.order.get('date'))}")
        c.setFont(self.F, 6.5)
        c.drawCentredString(W / 2, 5 * mm, "сайт разработчика www.web82.ru")
        c.linkURL("https://www.web82.ru", (W / 2 - 25 * mm, 4 * mm, W / 2 + 25 * mm, 7.5 * mm), relative=0)

    def header(self, c, size, title: str, subtitle: str = ""):
        W, H = size
        top = H - 15 * mm
        logo = self.company.get("logo_path")
        x = 15 * mm
        if logo and Path(logo).exists():
            try:
                c.drawImage(logo, x, top - 12 * mm, width=30 * mm, height=12 * mm, preserveAspectRatio=True,
                            anchor="sw", mask="auto")
                x += 34 * mm
            except Exception:  # noqa: BLE001
                pass
        c.setFillColor(ACCENT)
        c.setFont(self.FB, 13)
        c.drawString(x, top - 5 * mm, self.company.get("name") or "GlassManager")
        c.setFillColor(MUTED)
        c.setFont(self.F, 7.5)
        c.drawString(x, top - 9.5 * mm, self.company.get("tagline") or "Стеклянные конструкции")
        c.setFillColor(INK)
        c.setFont(self.FB, 15)
        c.drawRightString(W - 15 * mm, top - 5 * mm, title)
        if subtitle:
            c.setFont(self.F, 9)
            c.setFillColor(MUTED)
            c.drawRightString(W - 15 * mm, top - 10 * mm, subtitle)
        c.setStrokeColor(INK)
        c.setLineWidth(1.2)
        c.line(15 * mm, top - 14 * mm, W - 15 * mm, top - 14 * mm)
        return top - 20 * mm

    def info_grid(self, c, x, y, items: list[tuple[str, str]], col_w: float, cols: int = 3, row_h=11 * mm):
        for i, (label, value) in enumerate(items):
            cx = x + (i % cols) * col_w
            cy = y - (i // cols) * row_h
            c.setFont(self.F, 7)
            c.setFillColor(MUTED)
            c.drawString(cx, cy, label.upper())
            c.setFont(self.FB, 10)
            c.setFillColor(INK)
            c.drawString(cx, cy - 4.8 * mm, _clip(c, value or "—", self.FB, 10, col_w - 4 * mm))
        rows = math.ceil(len(items) / cols)
        return y - rows * row_h

    def table(self, c, x, y, columns: list[tuple[str, float, str]], rows: list[list[str]], max_y: float,
              row_h=7.2 * mm) -> tuple[float, int]:
        """columns: (заголовок, ширина, выравнивание l|r|c). Возвращает (y, сколько строк влезло)."""
        total_w = sum(w for _, w, _ in columns)
        c.setFillColor(INK)
        c.rect(x, y - row_h, total_w, row_h, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont(self.FB, 7.5)
        cx = x
        for title, w, al in columns:
            self._cell(c, title, cx, y - row_h + 2.5 * mm, w, al, self.FB, 7.5)
            cx += w
        y -= row_h
        drawn = 0
        for ri, row in enumerate(rows):
            if y - row_h < max_y:
                break
            if ri % 2:
                c.setFillColor(ZEBRA)
                c.rect(x, y - row_h, total_w, row_h, stroke=0, fill=1)
            c.setFillColor(INK)
            cx = x
            for (title, w, al), val in zip(columns, row):
                self._cell(c, str(val), cx, y - row_h + 2.5 * mm, w, al, self.F, 8)
                cx += w
            c.setStrokeColor(LINE)
            c.setLineWidth(0.3)
            c.line(x, y - row_h, x + total_w, y - row_h)
            y -= row_h
            drawn += 1
        return y, drawn

    def _cell(self, c, text, x, y, w, al, font, size):
        c.setFont(font, size)
        text = _clip(c, text, font, size, w - 3 * mm)
        if al == "r":
            c.drawRightString(x + w - 1.5 * mm, y, text)
        elif al == "c":
            c.drawCentredString(x + w / 2, y, text)
        else:
            c.drawString(x + 1.5 * mm, y, text)


def _clip(c, text: str, font: str, size: float, width: float) -> str:
    text = str(text)
    if pdfmetrics.stringWidth(text, font, size) <= width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > width:
        text = text[:-1]
    return text + "…"


# ------------------------------------------------------------------ чертежи
class View:
    """Преобразование мм модели → точки листа."""

    def __init__(self, extent, box):
        minx, miny, maxx, maxy = extent
        bx, by, bw, bh = box
        self.s = min(bw / max(maxx - minx, 1e-6), bh / max(maxy - miny, 1e-6))
        self.ox = bx + (bw - (maxx - minx) * self.s) / 2 - minx * self.s
        self.oy = by + (bh - (maxy - miny) * self.s) / 2 - miny * self.s

    def p(self, x, y):
        return self.ox + x * self.s, self.oy + y * self.s


def _draw_contour(c, v: View, contour, dx=0.0, dy=0.0, fill=True, lw=0.9):
    path = c.beginPath()
    nn = len(contour)
    for i in range(nn):
        x1, y1, b = contour[i]
        x2, y2, _ = contour[(i + 1) % nn]
        p1 = v.p(x1 + dx, y1 + dy)
        if i == 0:
            path.moveTo(*p1)
        if abs(b) < 1e-9:
            path.lineTo(*v.p(x2 + dx, y2 + dy))
        else:
            for px, py in _bulge_pts((x1, y1), (x2, y2), b)[1:]:
                path.lineTo(*v.p(px + dx, py + dy))
    path.close()
    c.setLineWidth(lw)
    c.setStrokeColor(INK)
    c.setFillColor(GLASS_FILL)
    c.drawPath(path, stroke=1, fill=1 if fill else 0)


def _bulge_pts(p1, p2, b, steps=None):
    theta = 4 * math.atan(b)
    chord = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    r = chord / (2 * math.sin(abs(theta) / 2))
    mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
    h = r * math.cos(abs(theta) / 2)
    dx, dy = (p2[0] - p1[0]) / chord, (p2[1] - p1[1]) / chord
    sg = 1 if b > 0 else -1
    cx, cy = mx - sg * dy * h, my + sg * dx * h
    a0 = math.atan2(p1[1] - cy, p1[0] - cx)
    steps = steps or max(8, int(abs(theta) / math.radians(3)))
    return [(cx + r * math.cos(a0 + theta * i / steps), cy + r * math.sin(a0 + theta * i / steps)) for i in range(steps + 1)]


def _draw_seg(c, v: View, s, dx=0.0, dy=0.0):
    if s["t"] == "line":
        c.line(*v.p(s["p1"][0] + dx, s["p1"][1] + dy), *v.p(s["p2"][0] + dx, s["p2"][1] + dy))
    elif s["t"] == "circle":
        x, y = v.p(s["c"][0] + dx, s["c"][1] + dy)
        c.circle(x, y, s["r"] * v.s, stroke=1, fill=0)
    else:
        sw = (s["a1"] - s["a0"]) % 360 or 360
        steps = max(8, int(sw / 3))
        pts = [v.p(s["c"][0] + dx + s["r"] * math.cos(math.radians(s["a0"] + sw * i / steps)),
                   s["c"][1] + dy + s["r"] * math.sin(math.radians(s["a0"] + sw * i / steps))) for i in range(steps + 1)]
        for a, b in zip(pts, pts[1:]):
            c.line(*a, *b)


def draw_glass_details(c, v: View, g, dx=0.0, dy=0.0, lw=0.6):
    c.setStrokeColor(CUT)
    c.setLineWidth(lw)
    c.setFillColor(colors.white)
    for h in g.get("holes", []):
        x, y = v.p(h["c"][0] + dx, h["c"][1] + dy)
        c.circle(x, y, max(h["r"] * v.s, 0.6), stroke=1, fill=1)
    for chain in g.get("inner", []) + g.get("open", []):
        for s in chain:
            _draw_seg(c, v, s, dx, dy)


def draw_dims(c, v: View, ops, font, size=7.5):
    c.setStrokeColor(DIMC)
    c.setFillColor(DIMC)
    c.setLineWidth(0.35)
    for op in ops:
        if op[0] == "line":
            c.line(*v.p(*op[1]), *v.p(*op[2]))
        elif op[0] == "arrow":
            (tx, ty), (ux, uy) = op[1], op[2]
            px, py = v.p(tx, ty)
            al, aw = ARROW_MM * mm, 0.5 * mm
            bx, by = px - ux * al, py - uy * al
            path = c.beginPath()
            path.moveTo(px, py)
            path.lineTo(bx - uy * aw, by + ux * aw)
            path.lineTo(bx + uy * aw, by - ux * aw)
            path.close()
            c.drawPath(path, stroke=0, fill=1)
        elif op[0] == "text":
            _, (x, y), text, ang, _h, align = op
            px, py = v.p(x, y)
            c.saveState()
            c.translate(px, py)
            c.rotate(ang)
            c.setFont(font, size)
            if align == "center":
                c.drawCentredString(0, 0, text)
            elif align == "right":
                c.drawRightString(0, 0, text)
            else:
                c.drawString(0, 0, text)
            c.restoreState()


# ------------------------------------------------------------------ страницы
def _hw_rows(bom, hw=None):
    rows = []
    for i, r in enumerate(hw if hw is not None else bom["hardware"], 1):
        note = r["note"] or ""
        qty = n(r["qty"])
        if r.get("kind") == "profile":
            cuts = " + ".join(n(p["len"]) for p in r["pieces"])
            if r.get("plan"):
                qty = f"{r['qty']} хл."
                note = f"отрезки {cuts}; раскрой — лист «Профили»"
            else:
                qty, note = "м.п.", f"длина хлыста не задана; отрезки {cuts}"
        rows.append([str(i), r["manufacturer"] or "—", r["article"] or "—", r["name"], r["color"] or "—",
                     qty, n(r["length"]) if r.get("length") else "—", note])
    return rows


def _section_drawing(c, doc, sec, x0, y0, w, h):
    """Сечение профиля со стеклом в рамке w×h (точки), размеры в мм."""
    gx = [p[0] for p in sec["glass"]] + [p[0] for p in sec.get("neighbor") or []]
    x_min = min(gx + [0.0])
    span_x = max(gx) + 4 - x_min
    span_y = sec["H"]
    k = min((w - 18 * mm) / span_x, (h - 26 * mm) / span_y)
    ox, oy = x0 + 12 * mm - x_min * k, y0 + 14 * mm + (h - 26 * mm - span_y * k) / 2
    P = lambda x, y: (ox + x * k, oy + y * k)  # noqa: E731
    seal = sec.get("seal")
    magnet = sec.get("magnet")
    if not seal and not magnet:  # стена
        c.setFillColor(colors.HexColor("#e3e6e9"))
        c.setStrokeColor(MUTED)
        c.setLineWidth(0.4)
        c.rect(ox - 5 * mm, oy - 3 * mm, 5 * mm, sec["H"] * k + 6 * mm, stroke=0, fill=1)
        c.line(ox, oy - 3 * mm, ox, oy + sec["H"] * k + 3 * mm)
    elif sec.get("neighbor"):  # соседнее стекло
        c.setFillColor(colors.HexColor("#f1f6f8"))
        c.setStrokeColor(colors.HexColor("#7fa7b6"))
        c.setLineWidth(0.5)
        c.setDash(2, 1.5)
        nb = sec["neighbor"]
        c.rect(P(*nb[0])[0], P(*nb[0])[1], (nb[1][0] - nb[0][0]) * k, (nb[2][1] - nb[0][1]) * k, stroke=1, fill=1)
        c.setDash()
    # стекло
    g = sec["glass"]
    c.setFillColor(GLASS_FILL)
    c.setStrokeColor(ACCENT)
    c.setLineWidth(0.6)
    gp = c.beginPath()
    gp.moveTo(*P(*g[0]))
    for pt in g[1:]:
        gp.lineTo(*P(*pt))
    gp.close()
    c.drawPath(gp, stroke=1, fill=1)
    # профиль
    c.setFillColor(colors.HexColor("#aab4bc"))
    c.setStrokeColor(INK)
    c.setLineWidth(0.7)
    pp = c.beginPath()
    pp.moveTo(*P(*sec["outline"][0]))
    for pt in sec["outline"][1:]:
        pp.lineTo(*P(*pt))
    pp.close()
    c.drawPath(pp, stroke=1, fill=1)
    c.setFillColor(DIMC)
    c.setStrokeColor(DIMC)
    c.setLineWidth(0.35)
    c.setFont(doc.F, 7.5)

    def hdim(xa, xb, y, text):
        (ax, ay), (bx, _) = P(xa, y), P(xb, y)
        c.line(ax, ay, bx, ay)
        c.line(ax, ay - 1.2 * mm, ax, ay + 1.2 * mm)
        c.line(bx, ay - 1.2 * mm, bx, ay + 1.2 * mm)
        c.drawCentredString((ax + bx) / 2, ay + 1.2 * mm, text)

    def vdim(x, ya, yb, text, right=True):
        (ax, ay), (_, by) = P(x, ya), P(x, yb)
        c.line(ax, ay, ax, by)
        c.line(ax - 1.2 * mm, ay, ax + 1.2 * mm, ay)
        c.line(ax - 1.2 * mm, by, ax + 1.2 * mm, by)
        c.saveState()
        c.translate(ax + (2.6 * mm if right else -1.2 * mm), (ay + by) / 2)
        c.rotate(90)
        c.drawCentredString(0, 0, text)
        c.restoreState()

    hdim(0, sec["B"], sec["H"] + (8 if seal else 4) * mm / k, n(sec["B"]))
    if seal:
        hdim(0, sec["flap"], sec["H"] + 3 * mm / k, f"лепесток {n(sec['flap'])}")
        vdim(sec["B"] + 2.5 * mm / k, 0, sec["H"], n(sec["H"]))
    else:
        vdim(-7 * mm / k, 0, sec["H"], n(sec["H"]), right=False)
    gy0, gy1 = sec["glass"][0][1], sec["glass"][2][1]
    vdim(max(gx) + 1.5, gy0, gy1, f"стекло {n(sec['glass_t'])}")
    c.setFont(doc.F, 7)
    if magnet:
        c.setFillColor(colors.HexColor("#2d3436"))
        mp = c.beginPath()
        mp.moveTo(*P(*sec["magnet_pts"][0]))
        for pt in sec["magnet_pts"][1:]:
            mp.lineTo(*P(*pt))
        mp.close()
        c.drawPath(mp, stroke=0, fill=1)
        c.setFillColor(DIMC)
        hdim(0, sec["to_axis"], -4.5 * mm / k, n(sec["to_axis"]))
        c.setFillColor(MUTED)
        c.drawString(x0 + 2 * mm, y0 + 1.5 * mm, f"магнитный {n(sec['angle'])}° · до оси/стыка {n(sec['to_axis'])} · паз {n(sec['slot'])}")
        return
    if seal:
        c.setFillColor(MUTED)
        c.drawString(x0 + 2 * mm, y0 + 1.5 * mm, f"уплотнитель · паз {n(sec['slot'])} · стенка {n(sec['wall'])} · лепесток на соседнее стекло")
        return
    hdim(0, sec["wall_to_glass"], -4.5 * mm / k, n(sec["wall_to_glass"]))
    c.setFillColor(MUTED)
    c.drawString(x0 + 2 * mm, y0 + 1.5 * mm, f"паз {n(sec['slot'])} · стенка {n(sec['wall'])} · от стены до стекла {n(sec['wall_to_glass'])}")


def profiles_sheet(doc: Doc, rows: list[dict], subtitle: str):
    """Лист «Профили»: сечение каждого профиля и раскрой отрезков по хлыстам."""
    from ..engine.profiles import section
    size = landscape(A4)
    W, H = size
    block = 58 * mm
    per = 2
    for ci in range(0, len(rows), per):
        chunk = rows[ci:ci + per]

        def page(c, sz, chunk=chunk, ci=ci):
            y = doc.header(c, sz, "Профили: сечение и раскрой" + (" (продолжение)" if ci else ""), subtitle)
            for r in chunk:
                pr = r.get("profile") or {}
                top = y - 2 * mm
                c.setStrokeColor(LINE)
                c.setLineWidth(0.4)
                c.rect(15 * mm, top - block, W - 30 * mm, block, stroke=1, fill=0)
                _section_drawing(c, doc, section(pr, r.get("glass_t")), 15 * mm, top - block, 80 * mm, block)
                tx = 100 * mm
                c.setFillColor(INK)
                c.setFont(doc.FB, 10.5)
                c.drawString(tx, top - 6 * mm, _clip(c, f"{r['name']}" + (f" · {r['article']}" if r['article'] else ""), doc.FB, 10.5, W - tx - 20 * mm))
                c.setFont(doc.F, 8.5)
                c.setFillColor(MUTED)
                bar = r.get("bar") or 0
                info = [f"хлыст {n(bar)} мм" if bar else "длина хлыста не задана",
                        f"запас на рез {n(r.get('kerf'))} мм", f"цвет: {r['color'] or '—'}"]
                if r.get("plan"):
                    info.append(f"нужно: {r['qty']} хл. ({n(r['qty'] * bar / 1000)} м), отрезки {n(r['plan']['total'] / 1000)} м, отход {n(r['plan']['waste'])} мм")
                c.drawString(tx, top - 11 * mm, _clip(c, " · ".join(info), doc.F, 8.5, W - tx - 20 * mm))
                plan = r.get("plan")
                if not plan:
                    c.drawString(tx, top - 17 * mm, _clip(c, "Отрезки: " + ", ".join(f"{n(p['len'])} ({p['label']})" for p in r["pieces"]), doc.F, 8, W - tx - 20 * mm))
                    continue
                bw = W - 15 * mm - tx - 5 * mm
                sc = bw / bar
                bh = 5.2 * mm
                by = top - 16 * mm
                max_bars = int((block - 18 * mm) // (bh + 1.6 * mm))
                for bi, b in enumerate(plan["bars"][:max_bars]):
                    yy = by - bi * (bh + 1.6 * mm) - bh
                    c.setFillColor(colors.HexColor("#f1f3f5"))
                    c.setStrokeColor(MUTED)
                    c.setLineWidth(0.3)
                    c.rect(tx, yy, bw, bh, stroke=1, fill=1)
                    xx = tx
                    for cut in b["cuts"]:
                        cw = cut["len"] * sc
                        c.setFillColor(colors.HexColor("#cfe5ee") if not cut.get("part") else colors.HexColor("#f6d7a7"))
                        c.setStrokeColor(ACCENT)
                        c.rect(xx, yy, cw, bh, stroke=1, fill=1)
                        c.setFillColor(INK)
                        c.setFont(doc.F, 6.8)
                        c.drawCentredString(xx + cw / 2, yy + 1.7 * mm, _clip(c, f"{n(cut['len'])} · {cut['label']}", doc.F, 6.8, cw - 1.5 * mm))
                        xx += cw + (r.get("kerf") or 0) * sc
                    c.setFillColor(MUTED)
                    c.setFont(doc.F, 6.8)
                    c.drawRightString(tx - 1.5 * mm, yy + 1.7 * mm, f"№{bi + 1}")
                    if not b["joined"] and b["rest"] > 0:
                        c.drawRightString(tx + bw - 1 * mm, yy + 1.7 * mm, f"ост. {n(b['rest'])}")
                if len(plan["bars"]) > max_bars:
                    c.setFillColor(MUTED)
                    c.drawString(tx, top - block + 2 * mm, f"… и ещё {len(plan['bars']) - max_bars} хл.")
                y = top - block - 4 * mm
        doc.add(size, page)


HW_COLS = [("№", 8 * mm, "c"), ("Производитель", 34 * mm, "l"), ("Артикул", 22 * mm, "l"),
           ("Наименование", 72 * mm, "l"), ("Цвет / покрытие", 26 * mm, "l"), ("Кол.", 11 * mm, "r"),
           ("Длина", 17 * mm, "r"), ("Примечание", 77 * mm, "l")]

GLASS_COLS = [("Поз.", 11 * mm, "c"), ("Наименование", 42 * mm, "l"), ("Тип", 26 * mm, "l"),
              ("Ширина", 18 * mm, "r"), ("Высота", 18 * mm, "r"), ("Толщ.", 13 * mm, "r"),
              ("Цвет", 28 * mm, "l"), ("Тип стекла", 30 * mm, "l"), ("Обработка кромки", 45 * mm, "l"),
              ("Отв./выр.", 18 * mm, "c"), ("Кол.", 12 * mm, "r"), ]


def _glass_rows(bom, prefix=""):
    rows = []
    for r in bom["glass"]:
        name = r["name"] + (" (фигурное)" if r["shape"] != "прямоугольное" else "")
        rows.append([f"{prefix}{r['pos']}", name, r["type"], n(r["w"]), n(r["h"]), n(r["thickness"]),
                     r["color"] or "—", (r["glass_type"] or "—") + (", закалка" if r["tempered"] and "кал" not in (r["glass_type"] or "") else ""),
                     r["edge_work"] or "—", f"{r['holes']} / {r['cutouts']}", str(r["qty"])])
    return rows


def _paged_table(doc: Doc, title, subtitle, columns, rows, empty_text):
    size = landscape(A4)
    chunks = []
    per_first, per = 19, 21
    if not rows:
        chunks = [[]]
    else:
        i = 0
        first = True
        while i < len(rows):
            k = per_first if first else per
            chunks.append(rows[i:i + k])
            i += k
            first = False
    for ci, chunk in enumerate(chunks):
        def page(c, sz, chunk=chunk, ci=ci):
            y = doc.header(c, sz, title + (" (продолжение)" if ci else ""), subtitle)
            if not chunk:
                c.setFont(doc.F, 10)
                c.setFillColor(MUTED)
                c.drawString(15 * mm, y - 10 * mm, empty_text)
                return
            doc.table(c, 15 * mm, y - 2 * mm, columns, chunk, 18 * mm)
        doc.add(size, page)


def overview_page(doc: Doc, product: dict, res: dict):
    size = landscape(A4)
    data = product.get("data") or {}
    s = data.get("settings") or {}

    def page(c, sz):
        W, H = sz
        y = doc.header(c, sz, product.get("name") or "Изделие", "Общий вид · согласование")
        o = doc.order
        glasses = res["glasses"]
        gtype = ", ".join(sorted({g["glass_type"] or "" for g in glasses} - {""})) or "—"
        gcolor = ", ".join(sorted({g["color"] or "" for g in glasses} - {""})) or "—"
        thick = ", ".join(sorted({n(g["thickness"]) + " мм" for g in glasses})) or "—"
        tmpl = product.get("template_name") or "—"
        meas = res.get("opening") or {}
        items = [
            ("Заказ", f"№{o.get('number') or '—'}"), ("Клиент", o.get("client") or "—"),
            ("Дата", fmt_date(o.get("date"))), ("Конструкция", tmpl),
            ("Проём (Ш × В)", f"{n(meas.get('W'))} × {n(meas.get('H'))} мм" if meas.get("W") else "—"),
            ("Цвет фурнитуры", s.get("hardware_color") or "—"),
            ("Стекло", f"{gcolor}, {thick}"), ("Тип стекла", gtype),
            ("Комплект", product.get("kit_name") or "—"),
        ]
        panel_w = 78 * mm
        bottom = doc.info_grid(c, W - 15 * mm - panel_w, y - 4 * mm, items, panel_w, cols=1, row_h=12.5 * mm)
        # Главные размеры стекол
        c.setFont(doc.FB, 8)
        c.setFillColor(INK)
        yy = bottom - 2 * mm
        c.drawString(W - 15 * mm - panel_w, yy, "СТЕКЛА")
        yy -= 5 * mm
        c.setFont(doc.F, 8.5)
        for g in glasses[:10]:
            c.setFillColor(INK)
            c.drawString(W - 15 * mm - panel_w, yy, _clip(c, f"{g['pos']}. {g['name']}", doc.F, 8.5, 45 * mm))
            c.drawRightString(W - 15 * mm, yy, f"{n(g['w'])} × {n(g['h'])} × {n(g['thickness'])}")
            yy -= 4.6 * mm
        # Чертёж
        box = (15 * mm, 20 * mm, W - 30 * mm - panel_w - 10 * mm, y - 24 * mm)
        _draw_product(c, doc, res, box)
        c.setStrokeColor(LINE)
        c.setLineWidth(0.5)
        c.line(W - 15 * mm - panel_w - 6 * mm, 20 * mm, W - 15 * mm - panel_w - 6 * mm, y - 2 * mm)

    doc.add(size, page)


def _draw_product(c, doc: Doc, res: dict, box):
    planes = {p["key"]: p for p in res.get("planes", [])}
    glasses = res["glasses"]
    if not glasses:
        return
    maxx = max(pl["dx"] + pl["L"] for pl in planes.values()) if planes else max(g["x"] + g["w"] for g in glasses)
    maxx = max(maxx, max(g["x"] + planes[g["plane"]]["dx"] + g["w"] for g in glasses))
    maxy = max([g["y"] + g["h"] for g in glasses] + [res["opening"].get("H") or 0])
    bbox = (0, 0, maxx, maxy)
    # подбор масштаба с учётом размеров: S в мм модели ≈ 9 мм листа
    tmp = View(bbox, box)
    for _ in range(4):
        S, th, al = 8 * mm / tmp.s, DIM_PT * PT_MM * mm / tmp.s, ARROW_MM * mm / tmp.s
        tmp = View(dims_extent(bbox, res.get("dims", []), S, th, al), box)
    v = tmp
    S, th, al = 8 * mm / v.s, DIM_PT * PT_MM * mm / v.s, ARROW_MM * mm / v.s
    # проём
    for pl in planes.values():
        outline = res["opening"].get("outline") if pl["key"] == "front" else None
        if outline:
            c.setStrokeColor(MUTED)
            c.setDash(3, 2)
            c.setLineWidth(0.6)
            pts = [v.p(x + pl["dx"], y) for x, y in outline]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                c.line(*a, *b)
            c.setDash()
        c.setStrokeColor(INK)
        c.setLineWidth(1.4)
        c.line(*v.p(pl["dx"] - 80, 0), *v.p(pl["dx"] + pl["L"] + 80, 0))
        if len(planes) > 1:
            c.setFont(doc.FB, 8)
            c.setFillColor(MUTED)
            x, y = v.p(pl["dx"] + pl["L"] / 2, maxy)
            c.drawCentredString(x, y + 4 * mm, pl["name"].upper())
    for g in glasses:
        dx = g["x"] + planes[g["plane"]]["dx"]
        _draw_contour(c, v, g["contour"], dx, g["y"], lw=1.0)
        draw_glass_details(c, v, g, dx, g["y"], lw=0.5)
        cx, cy = v.p(dx + g["w"] / 2, g["y"] + g["h"] * 0.62)
        c.setFillColor(ACCENT)
        c.setFont(doc.FB, 9)
        c.drawCentredString(cx, cy, g["name"])
    draw_dims(c, v, layout_dims(res.get("dims", []), bbox, S, th, al), doc.F, DIM_PT)


PLAN_FILL = {"wall": colors.HexColor("#d9dde1"), "glass": colors.HexColor("#bfe3ee"), "profile": colors.HexColor("#8a96a0"),
             "seal": colors.HexColor("#a29bfe"), "magnet": colors.HexColor("#fdcb6e"), "clash": colors.HexColor("#f5b7b1")}


def plan_page(doc: Doc, product: dict, res: dict):
    """Вид сверху: стены, стекла в толщину, открывание дверей, профили/уплотнители, размеры."""
    from ..engine.plan import arc_points
    plan = res.get("plan")
    if not plan or not plan.get("items"):
        return
    size = landscape(A4)

    def page(c, sz):
        W, H = sz
        y = doc.header(c, sz, "Вид сверху", product.get("name") or "")
        box = (20 * mm, 22 * mm, W - 40 * mm, y - 30 * mm)
        bbox = tuple(plan["bbox"])
        tmp = View(bbox, box)
        for _ in range(4):
            S, th, al = 8 * mm / tmp.s, DIM_PT * PT_MM * mm / tmp.s, ARROW_MM * mm / tmp.s
            tmp = View(dims_extent(bbox, plan["dims"], S, th, al), box)
        v = tmp
        S, th, al = 8 * mm / v.s, DIM_PT * PT_MM * mm / v.s, ARROW_MM * mm / v.s
        order = {"wall": 0, "swing": 1, "arrow": 1, "glass": 2, "profile": 3, "seal": 3, "magnet": 3, "clash": 4}
        for it in sorted(plan["items"], key=lambda i: order.get(i["kind"], 5)):
            if "pts" in it:
                path = c.beginPath()
                path.moveTo(*v.p(*it["pts"][0]))
                for pt in it["pts"][1:]:
                    path.lineTo(*v.p(*pt))
                path.close()
                c.setFillColor(PLAN_FILL.get(it["kind"], LINE))
                c.setStrokeColor(ACCENT if it["kind"] == "glass" else (CUT if it["kind"] == "clash" else MUTED))
                c.setLineWidth(0.6)
                c.drawPath(path, stroke=1, fill=1)
                if it["kind"] == "glass":
                    xs = [p[0] for p in it["pts"]]
                    ys = [p[1] for p in it["pts"]]
                    cx, cy = v.p((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
                    c.setFillColor(ACCENT)
                    c.setFont(doc.FB, 8)
                    c.saveState()
                    c.translate(cx, cy)
                    if it["plane"] == "side":
                        c.rotate(90)
                    c.drawCentredString(0, 2.2 * mm, it["name"])
                    c.restoreState()
            elif it["kind"] == "swing":
                c.setStrokeColor(CUT if it.get("clash") else MUTED)
                c.setLineWidth(0.5)
                c.setDash(3, 2)
                pts = [v.p(*p) for p in (it.get("arc") or arc_points(it))]
                for a, b in zip(pts, pts[1:]):
                    c.line(*a, *b)
                c.line(*v.p(*it["hinge"]), *v.p(*it["to"]))
                c.setDash()
            elif it["kind"] == "arrow":
                c.setStrokeColor(MUTED)
                c.setLineWidth(0.8)
                (x1, y1), (x2, y2) = v.p(*it["p1"]), v.p(*it["p2"])
                c.line(x1, y1, x2, y2)
                d = 1 if x2 > x1 else -1
                c.line(x2, y2, x2 - d * 2.5 * mm, y2 + 1.2 * mm)
                c.line(x2, y2, x2 - d * 2.5 * mm, y2 - 1.2 * mm)
        draw_dims(c, v, layout_dims(plan["dims"], bbox, S, th, al), doc.F, DIM_PT)
        c.setFont(doc.F, 7.5)
        c.setFillColor(MUTED)
        c.drawString(20 * mm, 16 * mm, "Фронт внизу. Стекла — в толщину; пунктир — открывание дверей; серым — профили, фиолетовым — уплотнители, жёлтым — магнитные уплотнители, красным — задевание двери при открывании.")

    doc.add(size, page)


SL_FILL = {"glass": GLASS_FILL, "track": colors.HexColor("#aab4bc"), "bolt": colors.HexColor("#7f8a93"),
           "hw": colors.HexColor("#5d6d7e"), "roller": colors.HexColor("#d6dbdf"), "profile": colors.HexColor("#aab4bc"),
           "guide": colors.HexColor("#c8ced3"), "slot": colors.white}


def sliding_page(doc: Doc, product: dict, res: dict):
    """Раздвижная система: вертикальное сечение (схема) и параметры монтажа."""
    sl = res.get("sliding")
    if not sl:
        return
    size = landscape(A4)
    sec, P = sl["section"], sl["params"]

    def page(c, sz):
        W, H = sz
        y = doc.header(c, sz, "Раздвижная система: сечение", product.get("name") or "")
        v = View(tuple(sec["bbox"]), (20 * mm, 20 * mm, 120 * mm, y - 26 * mm))
        for it in sec["items"]:
            if it["t"] == "rect":
                x0, y0 = v.p(it["x0"], it["y0"])
                x1, y1 = v.p(it["x1"], it["y1"])
                c.setFillColor(SL_FILL.get(it["cls"], LINE))
                c.setStrokeColor(ACCENT if it["cls"] == "glass" else INK)
                c.setLineWidth(0.5)
                c.rect(x0, y0, x1 - x0, y1 - y0, stroke=1, fill=1)
            else:
                c.setStrokeColor(INK if it["cls"] == "floor" else MUTED)
                c.setLineWidth(1.2 if it["cls"] == "floor" else 0.4)
                if it["cls"] == "break":
                    c.setDash(3, 2)
                c.line(*v.p(*it["p1"]), *v.p(*it["p2"]))
                c.setDash()
        c.setStrokeColor(CUT)
        c.setFillColor(CUT)
        c.setLineWidth(0.4)
        c.setFont(doc.F, 7.5)
        for d in sec["dims"]:
            (ax, ay), (bx, by) = v.p(*d["p1"]), v.p(*d["p2"])
            c.line(ax, ay, bx, by)
            if d["dir"] == "v":
                c.line(ax - 1.2 * mm, ay, ax + 1.2 * mm, ay)
                c.line(bx - 1.2 * mm, by, bx + 1.2 * mm, by)
                c.saveState()
                c.translate(ax - 1.3 * mm if d["p1"][0] < 0 else ax + 3 * mm, (ay + by) / 2)
                c.rotate(90)
                c.drawCentredString(0, 0, d["text"])
                c.restoreState()
            else:
                c.line(ax, ay - 1.2 * mm, ax, ay + 1.2 * mm)
                c.line(bx, by - 1.2 * mm, bx, by + 1.2 * mm)
                c.drawCentredString((ax + bx) / 2, ay + 1.3 * mm, d["text"])
        c.setFillColor(INK)
        c.setFont(doc.F, 7)
        for lb in sec.get("labels") or []:
            (c.drawRightString if lb.get("anchor") == "end" else c.drawString)(*v.p(*lb["p"]), lb["text"])
        rows = [("Трек, длина", f"{n(sl['track_length'])} мм"), ("Перехлёст двери", f"{n(sl['overlap'])} мм"),
                ("Между стеклами", f"{n(P['glass_gap'])} мм"),
                ("Низ неподвижного / двери от пола", f"{n(P['fixed_bottom'])} / {n(P['door_bottom'])} мм"),
                ("Крепления трека: ось от верха / Ø / от кромок", f"{n(P['track_y'])} / {n(P['mount_d'])} / {n(P['mount_edge'])} мм"),
                ("Ролики: ось от верха двери / Ø / от кромок", f"{n(P['roller_y'])} / {n(P['roller_d'])} / {n(P['roller_edge'])} мм"),
                ("Ограничители: от верха / Ø / шт", f"{n(P['stop_y'])} / {n(P['stop_d'])} / {n(P['stop_count'])}")]
        ty = y - 6 * mm
        for label, val in rows:
            c.setFont(doc.F, 9)
            c.setFillColor(MUTED)
            c.drawString(150 * mm, ty, label)
            c.setFont(doc.FB, 9.5)
            c.setFillColor(INK)
            c.drawRightString(W - 15 * mm, ty, val)
            ty -= 7.5 * mm
        c.setFont(doc.F, 7.5)
        c.setFillColor(MUTED)
        c.drawString(150 * mm, ty - 2 * mm, "Схема не в масштабе по высоте (разрыв). Отверстия — на листах стекол.")

    doc.add(size, page)


def glass_sheet(doc: Doc, product: dict, res: dict, g: dict, part_no: str):
    size = landscape(A4)

    def page(c, sz):
        W, H = sz
        y = doc.header(c, sz, f"Деталь {part_no} — {g['name']}", f"{product.get('name') or ''} · производственный чертёж")
        tb_w = 82 * mm
        box = (15 * mm, 22 * mm, W - 30 * mm - tb_w - 8 * mm, y - 26 * mm)
        bbox = (0, 0, g["w"], g["h"])
        v = View(bbox, box)
        for _ in range(4):
            S, th, al = 8 * mm / v.s, DIM_PT * PT_MM * mm / v.s, ARROW_MM * mm / v.s
            v = View(dims_extent(bbox, g.get("dims", []) + _light_dims(g), S, th, al), box)
        S, th, al = 8 * mm / v.s, DIM_PT * PT_MM * mm / v.s, ARROW_MM * mm / v.s
        _draw_contour(c, v, g["contour"], lw=1.1)
        draw_glass_details(c, v, g, lw=0.7)
        # оси
        c.setStrokeColor(colors.HexColor("#3a8fb7"))
        c.setDash([6, 2, 1, 2])
        c.setLineWidth(0.35)
        for a in res.get("axes", []):
            ly = a["y"] - g["y"]
            if -1 < ly < g["h"] + 1:
                c.line(*v.p(-S * 0.3, ly), *v.p(g["w"] + S * 0.3, ly))
        c.setDash()
        if g.get("light"):
            draw_light_front(c, v, g["light"])
        draw_dims(c, v, layout_dims(g.get("dims", []) + _light_dims(g), bbox, S, th, al), doc.F, DIM_PT)
        if g.get("light"):
            c.setFont(doc.F, 7.5)
            c.setFillColor(INK)
            c.drawString(15 * mm, 14.6 * mm, _clip(c, light_note(g["light"]), doc.F, 7.5, W - 30 * mm))
        # Штамп
        x0 = W - 15 * mm - tb_w
        c.setStrokeColor(INK)
        c.setLineWidth(0.8)
        c.rect(x0, 22 * mm, tb_w, y - 26 * mm, stroke=1, fill=0)
        rows = [
            ("Заказ", f"№{doc.order.get('number') or '—'}"), ("Деталь", part_no),
            ("Наименование", g["name"]), ("Тип", g["type_name"]),
            ("Размер, мм", f"{n(g['w'])} × {n(g['h'])}"), ("Толщина", f"{n(g['thickness'])} мм"),
            ("Цвет", g["color"] or "—"), ("Тип стекла", g["glass_type"] or "—"),
            ("Закалка", "да" if g["tempered"] else "нет"), ("Кромка", g["edge_work"] or "—"),
            ("Отверстия", str(len(g.get("holes", [])))), ("Вырезы", str(len(g.get("cut_boxes", [])) + len(g.get("inner", [])))),
            ("Форма", "фигурная" if g.get("shape_type") not in (None, "rect") else "прямоугольник"),
            ("Количество", f"{g['qty']} шт"), ("Масштаб", f"1:{max(1, round(1 / (v.s / mm))):d}"),
        ]
        yy = y - 8 * mm
        for label, val in rows:
            c.setFont(doc.F, 6.8)
            c.setFillColor(MUTED)
            c.drawString(x0 + 4 * mm, yy, label.upper())
            c.setFont(doc.FB, 9.5)
            c.setFillColor(INK)
            c.drawString(x0 + 4 * mm, yy - 4.2 * mm, _clip(c, val, doc.FB, 9.5, tb_w - 8 * mm))
            yy -= 9.6 * mm
            if yy < 30 * mm:
                break
        # отверстия: сводка диаметров
        diam: dict[str, int] = {}
        for h in g.get("holes", []):
            k = "Ø" + n(h["r"] * 2)
            diam[k] = diam.get(k, 0) + 1
        if diam:
            c.setFont(doc.F, 7.5)
            c.setFillColor(INK)
            c.drawString(15 * mm, 18 * mm, "Отверстия: " + ", ".join(f"{k} — {v_} шт" for k, v_ in sorted(diam.items())))

    doc.add(size, page)


# ------------------------------------------------------------------ подсветка зеркала
BAND_FILL = colors.HexColor("#fbeec2")
BAND_LINE = colors.HexColor("#b8901c")
LED_LINE = colors.HexColor("#d35400")


def _light_dims(g: dict) -> list:
    return (g.get("light") or {}).get("dims") or []


def light_note(L: dict) -> str:
    parts = [f"Подсветка: {L['where']}"]
    if L.get("stripe_w"):
        parts.append(f"матовая полоса с лица {n(L['stripe_w'])} мм, отступ от края {n(L['stripe_off'])} мм")
    parts.append(f"лента сзади: отступ {n(L['led_off'])} мм, длина ≈ {L['led_length'] / 1000:.2f} м".replace(".", ","))
    if L.get("sensor"):
        parts.append(f"сенсор Ø{n(L['sensor']['r'] * 2)}")
    if L.get("note"):
        parts.append(L["note"])
    return "; ".join(parts)


def _ring_path(c, v, rings, mirror_w=None):
    path = c.beginPath()
    for ring in rings:
        for i, (x, y) in enumerate(ring):
            xx = mirror_w - x if mirror_w is not None else x
            if i == 0:
                path.moveTo(*v.p(xx, y))
            else:
                path.lineTo(*v.p(xx, y))
        path.close()
    return path


def draw_light_front(c, v, L, mirror_w=None):
    if L.get("band"):
        c.setFillColor(BAND_FILL)
        c.setStrokeColor(BAND_LINE)
        c.setLineWidth(0.4)
        c.drawPath(_ring_path(c, v, L["band"], mirror_w), stroke=1, fill=1, fillMode=1)
    if L.get("sensor") and mirror_w is None:
        (sx, sy), r = L["sensor"]["c"], L["sensor"]["r"]
        c.setStrokeColor(BAND_LINE)
        c.setDash(2, 1.5)
        c.setLineWidth(0.6)
        c.circle(*v.p(sx, sy), max(r * v.s, 1), stroke=1, fill=0)
        c.setDash()


MOUNT_FILL = colors.HexColor("#5d6d7e")
WIRE_COL = colors.HexColor("#8e44ad")


def glass_back_sheet(doc: "Doc", product: dict, res: dict, g: dict, part_no: str):
    """Вид сзади (зеркально): контур, вырезы, лента, зона матирования, крепёж, вывод провода."""
    size = landscape(A4)
    w = g["w"]
    L = g.get("light")
    B = g.get("back")

    def page(c, sz):
        W, H = sz
        y = doc.header(c, sz, f"Деталь {part_no} — вид сзади", f"{product.get('name') or ''} · зеркально, обратная сторона")
        box = (15 * mm, 30 * mm, W - 30 * mm, y - 34 * mm)
        bbox = (0, 0, g["w"], g["h"])
        dims = [{"t": "lin", "dir": "h", "p1": [0, 0], "p2": [w, 0], "side": "bottom", "level": 1, "text": n(w), "overall": True},
                {"t": "lin", "dir": "v", "p1": [0, 0], "p2": [0, g["h"]], "side": "left", "level": 1, "text": n(g["h"]), "overall": True}]
        dims += (B or {}).get("dims") or []
        v = View(bbox, box)
        for _ in range(4):
            S, th, al = 8 * mm / v.s, DIM_PT * PT_MM * mm / v.s, ARROW_MM * mm / v.s
            v = View(dims_extent(bbox, dims, S, th, al), box)
        S, th, al = 8 * mm / v.s, DIM_PT * PT_MM * mm / v.s, ARROW_MM * mm / v.s
        mc = [[w - x, yy, -b] for x, yy, b in g["contour"]]
        _draw_contour(c, v, mc, lw=1.1)
        mg = dict(g)
        mg["holes"] = [{"c": [w - h_["c"][0], h_["c"][1]], "r": h_["r"]} for h_ in g.get("holes", [])]
        mg["inner"] = [[transform_seg(sg, lambda p: (w - p[0], p[1]), True) for sg in ch] for ch in g.get("inner", [])]
        mg["open"] = []
        draw_glass_details(c, v, mg, lw=0.7)
        if L:
            draw_light_front(c, v, L, mirror_w=w)
            c.setStrokeColor(LED_LINE)
            c.setLineWidth(1.6)
            c.setDash(5, 2)
            for pl in L.get("led") or []:
                pts = [v.p(w - x, yy) for x, yy in pl]
                for a, b in zip(pts, pts[1:]):
                    c.line(*a, *b)
            c.setDash()
        if B:
            for m in B["mounts"]:
                (bx, by), mw, mh = m["back_c"], m["w"], m["h"]
                x0, y0 = v.p(bx - mw / 2, by - mh / 2)
                c.setFillColor(MOUNT_FILL)
                c.setStrokeColor(INK)
                c.setLineWidth(0.5)
                c.rect(x0, y0, max(mw * v.s, 1.5), max(mh * v.s, 1.5), stroke=1, fill=1)
            if B.get("wire"):
                (wx, wy), wr = B["wire"]["back_c"], B["wire"]["r"]
                px, py = v.p(wx, wy)
                c.setStrokeColor(WIRE_COL)
                c.setLineWidth(1)
                c.circle(px, py, max(wr * v.s, 2), stroke=1, fill=0)
                c.line(px - 3 * mm, py, px + 3 * mm, py)
                c.line(px, py - 3 * mm, px, py + 3 * mm)
                c.setFillColor(WIRE_COL)
                c.setFont(doc.F, 7)
                c.drawRightString(px - 3.5 * mm, py + 1.5 * mm, "вывод провода")
        draw_dims(c, v, layout_dims(dims, bbox, S, th, al), doc.F, DIM_PT)
        # легенда
        c.setFont(doc.F, 8)
        yy = 24 * mm
        if L:
            c.setStrokeColor(LED_LINE)
            c.setLineWidth(1.6)
            c.setDash(5, 2)
            c.line(15 * mm, yy + 1, 25 * mm, yy + 1)
            c.setDash()
            c.setFillColor(INK)
            c.drawString(27 * mm, yy, f"светодиодная лента: {L['where']}, отступ оси от края {n(L['led_off'])} мм, длина ≈ "
                         + f"{L['led_length'] / 1000:.2f} м".replace(".", ","))
            if L.get("band"):
                c.setFillColor(BAND_FILL)
                c.setStrokeColor(BAND_LINE)
                c.rect(160 * mm, yy - 0.5, 8 * mm, 3 * mm, stroke=1, fill=1)
                c.setFillColor(INK)
                c.drawString(170 * mm, yy, f"зона полосы с лица ({n(L['stripe_w'])} мм) — снятие амальгамы / матирование")
            yy -= 4.5 * mm
        if B:
            parts = []
            kinds: dict[str, list] = {}
            for m in B["mounts"]:
                kinds.setdefault(m["type_name"], []).append(m)
            for name, ms in kinds.items():
                parts.append(f"{name} {n(ms[0]['w'])}×{n(ms[0]['h'])} — {len(ms)} шт")
            if B.get("wire"):
                parts.append(f"вывод провода Ø{n(B['wire']['r'] * 2)}" + (f" ({B['wire']['note']})" if B["wire"].get("note") else ""))
            if B.get("note"):
                parts.append(B["note"])
            c.setFillColor(MOUNT_FILL)
            c.rect(15 * mm, yy - 0.5, 8 * mm, 3 * mm, stroke=0, fill=1)
            c.setFillColor(INK)
            c.drawString(27 * mm, yy, _clip(c, "Крепёж: " + "; ".join(parts) + ". Размеры — до центров, по виду сзади.", doc.F, 8, W - 45 * mm))
            yy -= 4.5 * mm
        c.setFillColor(MUTED)
        c.drawString(15 * mm, yy, "Вид сзади зеркальный: левая сторона на этом листе — правая сторона изделия с лица.")

    doc.add(size, page)


def _scale_text(ratio: float) -> str:
    """ratio — мм листа на мм изделия."""
    if ratio >= 1:
        return f"{ratio:.1f}:1".replace(".0:", ":").replace(".", ",")
    return f"1:{max(1, round(1 / ratio))}"


def node_sheet(doc: Doc, product: dict, res: dict, node: dict, prefix: str):
    """Лист узла: фрагменты стекол вокруг фурнитуры крупным планом."""
    size = landscape(A4)
    glasses = {g["id"]: g for g in res["glasses"]}

    def page(c, sz):
        W, H = sz
        y = doc.header(c, sz, f"Узел: {node['name']}", f"{product.get('name') or ''} · крупный план")
        views = node["views"]
        nv = len(views)
        gap_x = 10 * mm
        area_x0, area_x1 = 15 * mm, W - 15 * mm
        area_y0, area_y1 = 40 * mm, y - 12 * mm
        bw = (area_x1 - area_x0 - gap_x * (nv - 1)) / nv
        for i, vw in enumerate(views):
            g = glasses.get(vw["glass_id"])
            if not g:
                continue
            bx = area_x0 + i * (bw + gap_x)
            box = (bx, area_y0, bw, area_y1 - area_y0)
            win = vw["window"]
            v = View(win, box)
            for _ in range(4):
                S, th, al = 7 * mm / v.s, DIM_PT * PT_MM * mm / v.s, ARROW_MM * mm / v.s
                v = View(dims_extent(tuple(win), vw["dims"], S, th, al), box)
            S, th, al = 7 * mm / v.s, DIM_PT * PT_MM * mm / v.s, ARROW_MM * mm / v.s
            # заголовок фрагмента
            c.setFillColor(INK)
            c.setFont(doc.FB, 9.5)
            title = f"{prefix}-{vw['glass_pos']} · {vw['glass_name']}"
            c.drawString(bx, area_y1 + 4 * mm, _clip(c, title, doc.FB, 9.5, bw))
            c.setFont(doc.F, 7.5)
            c.setFillColor(MUTED)
            sub = f"Сторона {vw['side']}{(' — ' + vw['side_label']) if vw['side_label'] else ''} · {vw['edge_name']} · М {_scale_text(v.s / mm)}"
            c.drawString(bx, area_y1, _clip(c, sub, doc.F, 7.5, bw))
            # фрагмент стекла с обрезкой по окну
            x0p, y0p = v.p(win[0], win[1])
            x1p, y1p = v.p(win[2], win[3])
            c.saveState()
            clip = c.beginPath()
            clip.rect(x0p, y0p, x1p - x0p, y1p - y0p)
            c.clipPath(clip, stroke=0, fill=0)
            _draw_contour(c, v, g["contour"], lw=1.2)
            draw_glass_details(c, v, g, lw=0.8)
            c.restoreState()
            c.setStrokeColor(LINE)
            c.setDash(4, 3)
            c.setLineWidth(0.5)
            c.rect(x0p, y0p, x1p - x0p, y1p - y0p, stroke=1, fill=0)
            c.setDash()
            draw_dims(c, v, layout_dims(vw["dims"], tuple(win), S, th, al), doc.F, DIM_PT)
        # примечания
        c.setFillColor(INK)
        c.setFont(doc.FB, 9)
        yy = 32 * mm
        c.drawString(15 * mm, yy, f"Количество узлов: {node['qty']}" + (f"   ·   артикул {node['article']}" if node["article"] else "")
                     + (f"   ·   зазор узла {n(node['joint_gap'])} мм" if node.get("joint_gap") not in (None, "") else ""))
        c.setFont(doc.F, 8.5)
        c.drawString(15 * mm, yy - 5 * mm, _clip(c, "Положение: " + "; ".join(node["positions"]), doc.F, 8.5, W - 30 * mm))
        c.setFillColor(MUTED)
        c.drawString(15 * mm, yy - 10 * mm, "Размеры в мм. Фрагмент стекла показан в рамке; размеры — от кромки узла и между элементами обработки.")

    doc.add(size, page)


def build_pdf(order: dict, products: list[dict], resolved: dict[str, dict], company: dict, mode: str = "full") -> bytes:
    doc = Doc(order, company)
    client = mode in ("client", "full")
    prod = mode in ("production", "full")
    multi = len(products) > 1
    if client:
        for pi, p in enumerate(products, 1):
            res = resolved[p["id"]]
            overview_page(doc, p, res)
            if any(g.get("type") != "mirror" for g in res.get("glasses") or []):
                plan_page(doc, p, res)
            sliding_page(doc, p, res)
            pre = f"{pi}." if multi else ""
            _paged_table(doc, "Спецификация стекол", p.get("name") or "", GLASS_COLS, _glass_rows(res["bom"], pre),
                         "Стекла не заданы")
            _paged_table(doc, "Фурнитура и комплектующие", p.get("name") or "", HW_COLS, _hw_rows(res["bom"]),
                         "Фурнитура не добавлена")
    if prod:
        from ..engine.bom import merge_profiles
        all_glass = []
        hw_items = []
        for pi, p in enumerate(products, 1):
            res = resolved[p["id"]]
            pre = f"{pi}." if multi else ""
            all_glass += _glass_rows(res["bom"], pre)
            hw_items += [r for r in res["bom"]["hardware"] if r.get("kind") != "profile"]
        # профиль режется на весь заказ сразу: отрезки всех изделий — в общие хлысты
        prefixes = [f"{pi}. " if multi else "" for pi in range(1, len(products) + 1)]
        prof_rows = merge_profiles([resolved[p["id"]]["bom"] for p in products], prefixes)
        all_hw = _hw_rows(None, hw_items + prof_rows)
        _paged_table(doc, "Производство: стекла", f"Заказ №{order.get('number') or '—'}", GLASS_COLS, all_glass,
                     "Стекла не заданы")
        _paged_table(doc, "Производство: фурнитура", f"Заказ №{order.get('number') or '—'}", HW_COLS, all_hw,
                     "Фурнитура не добавлена")
        if prof_rows:
            profiles_sheet(doc, prof_rows, f"Заказ №{order.get('number') or '—'}")
        for pi, p in enumerate(products, 1):
            res = resolved[p["id"]]
            if not client:
                sliding_page(doc, p, res)
            for g in res["glasses"]:
                part = f"{order.get('number') or '0'}-{pi}-{g['pos']}"
                glass_sheet(doc, p, res, g, part)
                if g.get("light") or g.get("back"):
                    glass_back_sheet(doc, p, res, g, part)
            # узлы крупным планом — только у изделий с включённой галочкой
            if ((p.get("data") or {}).get("settings") or {}).get("node_details"):
                for node in res.get("nodes") or []:
                    node_sheet(doc, p, res, node, f"{order.get('number') or '0'}-{pi}")
    return doc.render()
