// Общие функции отрисовки геометрии (мм, ось Y вверх) в SVG.
// На экране Y инвертируется: sy = -y.

export const SVGNS = 'http://www.w3.org/2000/svg';

export function s(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c) el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
  return el;
}

const f = (v) => (Math.round(v * 1000) / 1000).toString();

// Контур с bulge → SVG path
export function contourPath(contour, dx = 0, dy = 0) {
  const n = contour.length;
  if (!n) return '';
  let d = `M${f(contour[0][0] + dx)},${f(-(contour[0][1] + dy))}`;
  for (let i = 0; i < n; i++) {
    const [x1, y1, b] = contour[i];
    const [x2, y2] = contour[(i + 1) % n];
    if (Math.abs(b) < 1e-9) d += `L${f(x2 + dx)},${f(-(y2 + dy))}`;
    else {
      const theta = 4 * Math.atan(b);
      const chord = Math.hypot(x2 - x1, y2 - y1);
      const r = chord / (2 * Math.sin(Math.abs(theta) / 2));
      const large = Math.abs(theta) > Math.PI ? 1 : 0;
      const sweep = b > 0 ? 0 : 1; // экран: Y вниз → CCW модели = против часовой на экране (sweep 0)
      d += `A${f(r)},${f(r)} 0 ${large} ${sweep} ${f(x2 + dx)},${f(-(y2 + dy))}`;
    }
  }
  return d + 'Z';
}

export function segPath(seg, dx = 0, dy = 0) {
  if (seg.t === 'line') return `M${f(seg.p1[0] + dx)},${f(-(seg.p1[1] + dy))}L${f(seg.p2[0] + dx)},${f(-(seg.p2[1] + dy))}`;
  if (seg.t === 'circle') {
    const [cx, cy] = seg.c; const r = seg.r;
    return `M${f(cx + r + dx)},${f(-(cy + dy))}A${f(r)},${f(r)} 0 1 0 ${f(cx - r + dx)},${f(-(cy + dy))}A${f(r)},${f(r)} 0 1 0 ${f(cx + r + dx)},${f(-(cy + dy))}`;
  }
  const a0 = seg.a0 * Math.PI / 180;
  let sw = ((seg.a1 - seg.a0) % 360 + 360) % 360; if (sw < 1e-9) sw = 360;
  if (sw >= 359.999) return segPath({ t: 'circle', c: seg.c, r: seg.r }, dx, dy);
  const a1 = a0 + sw * Math.PI / 180;
  const x0 = seg.c[0] + seg.r * Math.cos(a0), y0 = seg.c[1] + seg.r * Math.sin(a0);
  const x1 = seg.c[0] + seg.r * Math.cos(a1), y1 = seg.c[1] + seg.r * Math.sin(a1);
  return `M${f(x0 + dx)},${f(-(y0 + dy))}A${f(seg.r)},${f(seg.r)} 0 ${sw > 180 ? 1 : 0} 0 ${f(x1 + dx)},${f(-(y1 + dy))}`;
}

const SIDES = ['top', 'bottom', 'left', 'right'];
export const textW = (t, th) => t.length * th * 0.62;
const axisOf = (d) => { const a = d.dir === 'h' ? d.p1[0] : d.p1[1], b = d.dir === 'h' ? d.p2[0] : d.p2[1]; return a <= b ? [a, b] : [b, a]; };

// Порт export/dimlayout.py: размеры снаружи изделия, без наложений
export function layoutDims(dims, bbox, S, th, al) {
  const [minx, miny, maxx, maxy] = bbox;
  al = al || th * 0.8;
  const gap = th * 0.35, extGap = th * 0.4, over = th * 0.6, rowH = th * 1.35;
  const ops = [];
  const lins = dims.filter((d) => d.t === 'lin' && SIDES.includes(d.side) && Math.abs(axisOf(d)[1] - axisOf(d)[0]) > 1e-6);
  const dias = dims.filter((d) => d.t === 'dia');
  const pad = { top: 0, bottom: 0, left: 0, right: 0 };
  const midx = (minx + maxx) / 2;
  const diaSide = { left: [], right: [] };
  for (const d of dias) {
    const side = d.c[0] < midx ? 'left' : 'right';
    diaSide[side].push(d);
    pad[side] = Math.max(pad[side], th * 0.9 + textW(d.text, th) + th * 0.6);
  }
  const groups = new Map();
  for (const d of lins) { const k = `${d.side}|${d.level ?? 1}`; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(d); }
  const rowOf = new Map(), rows = {};
  for (const [key, ds] of groups) {
    const placed = [];
    for (const d of [...ds].sort((x, y) => (axisOf(x)[0] + axisOf(x)[1]) - (axisOf(y)[0] + axisOf(y)[1]))) {
      const [a, b] = axisOf(d), c = (a + b) / 2, w = textW(d.text, th);
      const iv = [c - w / 2 - th * 0.25, c + w / 2 + th * 0.25];
      let r = 0;
      for (;;) {
        if (r === placed.length) placed.push([]);
        if (placed[r].every(([x0, x1]) => iv[1] <= x0 || iv[0] >= x1)) { placed[r].push(iv); break; }
        r++;
      }
      rowOf.set(d, r);
    }
    rows[key] = placed.length;
  }
  const dist = {};
  for (const side of SIDES) {
    let cur = pad[side] + S;
    const levels = Object.keys(rows).filter((k) => k.startsWith(side + '|')).map((k) => +k.split('|')[1]).sort((a, b) => a - b);
    for (const lv of levels) { dist[`${side}|${lv}`] = cur; cur += rows[`${side}|${lv}`] * rowH + S * 0.55; }
  }
  for (const d of lins) {
    const side = d.side, lv = d.level ?? 1;
    const [a, b] = axisOf(d), r = rowOf.get(d), far = dist[`${side}|${lv}`];
    const short = (b - a) < al * 2.6;
    if (d.dir === 'h') {
      let yl, e0, sg, ty;
      if (side === 'top') { yl = maxy + far; e0 = maxy + extGap; sg = 1; ty = yl + gap + r * rowH; } else { yl = miny - far; e0 = miny - extGap; sg = -1; ty = yl - gap - th * 0.75 - r * rowH; }
      for (const x of [a, b]) ops.push(['line', [x, e0], [x, yl + sg * over]]);
      if (short) { ops.push(['line', [a - al * 1.6, yl], [b + al * 1.6, yl]], ['arrow', [a, yl], [1, 0]], ['arrow', [b, yl], [-1, 0]]); } else { ops.push(['line', [a, yl], [b, yl]], ['arrow', [a, yl], [-1, 0]], ['arrow', [b, yl], [1, 0]]); }
      ops.push(['text', [(a + b) / 2, ty], d.text, 0, th, 'center', d.overall]);
    } else {
      let xl, e0, sg, tx;
      if (side === 'left') { xl = minx - far; e0 = minx - extGap; sg = -1; tx = xl - gap - r * rowH; } else { xl = maxx + far; e0 = maxx + extGap; sg = 1; tx = xl + gap + th * 0.75 + r * rowH; }
      for (const y of [a, b]) ops.push(['line', [e0, y], [xl + sg * over, y]]);
      if (short) { ops.push(['line', [xl, a - al * 1.6], [xl, b + al * 1.6]], ['arrow', [xl, a], [0, 1]], ['arrow', [xl, b], [0, -1]]); } else { ops.push(['line', [xl, a], [xl, b]], ['arrow', [xl, a], [0, -1]], ['arrow', [xl, b], [0, 1]]); }
      ops.push(['text', [tx, (a + b) / 2], d.text, 90, th, 'center', d.overall]);
    }
  }
  for (const side of ['left', 'right']) {
    let last = Infinity;
    const edge = side === 'right' ? maxx : minx, sg = side === 'right' ? 1 : -1;
    for (const d of [...diaSide[side]].sort((x, y) => y.c[1] - x.c[1])) {
      const [cx, cy] = d.c, rr = d.r;
      const ly = Math.min(cy, last - rowH); last = ly;
      const pHole = [cx + sg * rr, cy], knee = [edge + sg * th * 0.5, cy], sh0 = [edge + sg * th * 0.9, ly];
      const sh1 = [sh0[0] + sg * (textW(d.text, th) + th * 0.3), ly];
      ops.push(['line', pHole, knee], ['line', knee, sh0], ['line', sh0, sh1], ['arrow', pHole, [-sg, 0]]);
      ops.push(['text', [sh0[0] + sg * th * 0.15, ly + th * 0.2], d.text, 0, th, side === 'right' ? 'left' : 'right']);
    }
  }
  for (const d of dims) if (d.t === 'note') ops.push(['text', [d.p[0], d.p[1] - th * 0.35], d.text, 0, th, 'center']);
  for (const d of dims) {
    if (d.t !== 'aligned') continue;
    const [x1, y1] = d.p1, [x2, y2] = d.p2;
    const ln = Math.hypot(x2 - x1, y2 - y1);
    if (ln < 1e-6) continue;
    const ux = (x2 - x1) / ln, uy = (y2 - y1) / ln;
    let ang = Math.atan2(uy, ux) * 180 / Math.PI;
    if (ang > 90 || ang < -90) ang += 180;
    ops.push(['text', [(x1 + x2) / 2 + uy * th * 1.4, (y1 + y2) / 2 - ux * th * 1.4], d.text, ang, th * 0.9, 'center']);
  }
  return ops;
}

export function renderDimOps(ops, k, dx = 0, dy = 0) {
  // k — мм на пиксель экрана; стрелки и линии постоянной экранной толщины
  const g = s('g');
  for (const op of ops) {
    if (op[0] === 'line') {
      g.appendChild(s('line', { class: 'dim', x1: op[1][0] + dx, y1: -(op[1][1] + dy), x2: op[2][0] + dx, y2: -(op[2][1] + dy), 'vector-effect': 'non-scaling-stroke', 'stroke-width': 0.8 }));
    } else if (op[0] === 'arrow') {
      const [tx, ty] = op[1], [ux, uy] = op[2];
      const al = 8 * k, aw = 2.2 * k;
      const bx = tx - ux * al, by = ty - uy * al;
      const pts = [[tx, ty], [bx - uy * aw, by + ux * aw], [bx + uy * aw, by - ux * aw]];
      g.appendChild(s('polygon', { class: 'dim-arrow', points: pts.map(([x, y]) => `${x + dx},${-(y + dy)}`).join(' ') }));
    } else if (op[0] === 'text') {
      const [, [x, y], text, ang, hh, align, bold] = op;
      const t = s('text', {
        class: 'dim-text', x: x + dx, y: -(y + dy), 'font-size': hh, 'stroke-width': hh * 0.22, 'text-anchor': align === 'center' ? 'middle' : align === 'right' ? 'end' : 'start',
        transform: ang ? `rotate(${-ang} ${x + dx} ${-(y + dy)})` : null, 'font-weight': bold ? 700 : null,
      }, text);
      g.appendChild(t);
    }
  }
  return g;
}

// Миниатюра изделия (карточки заказа, шаблоны)
export function thumbSvg(items) {
  const svg = s('svg', { viewBox: '0 0 100 100', preserveAspectRatio: 'xMidYMid meet' });
  if (!items || !items.length) return svg;
  let minx = Infinity, miny = Infinity, maxx = -Infinity, maxy = -Infinity;
  for (const it of items) for (const [x, y] of it.contour) {
    minx = Math.min(minx, x + it.x); maxx = Math.max(maxx, x + it.x);
    miny = Math.min(miny, y + it.y); maxy = Math.max(maxy, y + it.y);
  }
  const w = maxx - minx, hh = maxy - miny, pad = Math.max(w, hh) * 0.06;
  svg.setAttribute('viewBox', `${minx - pad} ${-maxy - pad} ${w + 2 * pad} ${hh + 2 * pad}`);
  for (const it of items) {
    svg.appendChild(s('path', { d: contourPath(it.contour, it.x, it.y), fill: '#dff0f6', stroke: '#24323c', 'stroke-width': 1.2, 'vector-effect': 'non-scaling-stroke' }));
    for (const ho of it.holes || []) svg.appendChild(s('circle', { cx: ho.c[0] + it.x, cy: -(ho.c[1] + it.y), r: ho.r, fill: '#fff', stroke: '#c0392b', 'stroke-width': 0.8, 'vector-effect': 'non-scaling-stroke' }));
  }
  return svg;
}

// ------------------------------------------------------------------ сечение профиля
const num = (v) => (v === null || v === undefined || v === '' ? null : Number(v));
const fm = (v) => String(Math.round(v * 10) / 10).replace('.', ',');

// Та же модель, что app/engine/profiles.py: section(): X — от стены, Y — поперёк стекла.
export function sealSection(pr, glassT, gap) {
  const B = num(pr.depth) || 36.5;
  const flap = num(pr.flap) || 25;
  const H = num(pr.height) || 11;
  const t = num(pr.wall) || 1.2;
  const slot = Math.min(num(pr.slot) || num(pr.thickness_max) || 8, H - 2 * t);
  const gt = num(glassT) || slot;
  const edge = flap + t;
  const outline = [[0, H - t], [flap, H - t], [flap, 0], [B, 0], [B, t], [edge, t], [edge, H - t], [B, H - t], [B, H], [0, H]];
  const gy = (H - gt) / 2;
  const ext = Math.max(10, B * 0.35);
  const g = num(gap) ?? t + 2;
  const nb = edge - g;
  return { seal: true, outline, glass: [[edge, gy], [B + ext, gy], [B + ext, gy + gt], [edge, gy + gt]],
    neighbor: nb > -ext ? [[-ext, gy], [nb, gy], [nb, gy + gt], [-ext, gy + gt]] : [],
    B, H, slot, flap, wall: t, glass_t: gt, gap: g, overlap: edge - g, wall_to_glass: t };
}

export function magnetSection(pr, glassT) {
  const e = num(pr.to_axis) || 10;
  const seat = num(pr.seat) || 10;
  const H = num(pr.height) || 10;
  const t = num(pr.wall) || 1.2;
  const slot = Math.min(num(pr.slot) || num(pr.thickness_max) || 8, H - 2 * t);
  const gt = num(glassT) || slot;
  const sh = (H - slot) / 2;
  const outline = [[0, 0], [e + seat, 0], [e + seat, sh], [e, sh], [e, H - sh], [e + seat, H - sh], [e + seat, H], [0, H]];
  const gy = (H - gt) / 2;
  const ext = Math.max(10, (e + seat) * 0.6);
  const mw = Math.min(e - t, t + Math.max(3, e * 0.45));
  return { magnet: true, angle: num(pr.angle) || 90, outline, glass: [[e, gy], [e + seat + ext, gy], [e + seat + ext, gy + gt], [e, gy + gt]],
    magnet_pts: [[t, t], [mw, t], [mw, H - t], [t, H - t]], B: e + seat, H, slot, wall: t, glass_t: gt, to_axis: e, seat, wall_to_glass: e };
}

export function profileSection(pr, glassT) {
  if (pr.kind === 'seal') return sealSection(pr, glassT);
  if (pr.kind === 'magnet') return magnetSection(pr, glassT);
  const B = num(pr.depth) || 20;
  const t = num(pr.wall) || 1.5;
  const H = num(pr.height) || ((num(pr.thickness_max) || 10) + 2 * t + 4);
  const back = num(pr.back) || Math.max(t, 2);
  const slot = Math.min(num(pr.slot) || num(pr.thickness_max) || 10, H - 2 * t);
  const gap = (H - slot) / 2;
  const w2g = num(pr.wall_to_glass) ?? Math.max(0, B - (num(pr.seat_depth) || 0));
  const gt = num(glassT) || Math.min(slot, num(pr.thickness_max) || slot);
  let outline = [[0, 0], [B, 0], [B, gap], [B - t, gap], [B - t, t], [back, t], [back, H - t], [B - t, H - t], [B - t, H - gap], [B, H - gap], [B, H], [0, H]];
  if (gap <= t) outline = [[0, 0], [B, 0], [B, t], [back, t], [back, H - t], [B, H - t], [B, H], [0, H]];
  const gy = (H - gt) / 2;
  const gx1 = B + Math.max(12, B * 0.5);
  return { outline, glass: [[w2g, gy], [gx1, gy], [gx1, gy + gt], [w2g, gy + gt]], B, H, slot, wall_to_glass: w2g, glass_t: gt, wall: t };
}

// SVG-эскиз сечения с размерами: ширина, высота, паз, от стены до стекла, стекло.
export function profileSectionSvg(pr, glassT, { height = 170, gap = null } = {}) {
  if (pr.kind === 'seal') return sealSectionSvg(pr, glassT, gap, height);
  if (pr.kind === 'magnet') return magnetSectionSvg(pr, glassT, height);
  const sc = profileSection(pr, glassT);
  const fs = Math.max(sc.H, sc.B) * 0.075;
  const gx1 = sc.glass[1][0];
  const pad = fs * 3.2;
  const vb = [-pad - 6, -sc.H - pad, gx1 + pad * 2 + 6, sc.H + pad * 2.3];
  const svg = s('svg', { viewBox: vb.join(' '), class: 'prof-sec', style: `width:100%;height:${height}px;display:block` });
  const P = (pts) => 'M' + pts.map(([x, y]) => `${x},${-y}`).join('L') + 'Z';
  const lw = fs * 0.09;
  svg.appendChild(s('rect', { x: -6, y: -sc.H - fs, width: 6, height: sc.H + 2 * fs, fill: '#e3e6e9' }));
  svg.appendChild(s('line', { x1: 0, y1: -sc.H - fs, x2: 0, y2: fs, stroke: '#7f8a93', 'stroke-width': lw }));
  svg.appendChild(s('path', { d: P(sc.glass), fill: '#e8f3f7', stroke: '#1f6f8b', 'stroke-width': lw * 1.4 }));
  svg.appendChild(s('path', { d: P(sc.outline), fill: '#aab4bc', stroke: '#24323c', 'stroke-width': lw * 1.4 }));
  const g = s('g', { stroke: '#2c3e50', 'stroke-width': lw, fill: '#2c3e50', 'font-size': fs, 'font-family': 'inherit' });
  const tick = fs * 0.35;
  const hd = (xa, xb, y, text, below = false) => {
    g.appendChild(s('line', { x1: xa, y1: -y, x2: xb, y2: -y }));
    g.appendChild(s('line', { x1: xa, y1: -y - tick, x2: xa, y2: -y + tick }));
    g.appendChild(s('line', { x1: xb, y1: -y - tick, x2: xb, y2: -y + tick }));
    g.appendChild(s('text', { x: (xa + xb) / 2, y: below ? -y + fs * 1.15 : -y - fs * 0.3, 'text-anchor': 'middle', stroke: 'none' }, text));
  };
  const vd = (x, ya, yb, text, left = false) => {
    g.appendChild(s('line', { x1: x, y1: -ya, x2: x, y2: -yb }));
    g.appendChild(s('line', { x1: x - tick, y1: -ya, x2: x + tick, y2: -ya }));
    g.appendChild(s('line', { x1: x - tick, y1: -yb, x2: x + tick, y2: -yb }));
    const tx = left ? x - fs * 0.4 : x + fs * 1.05;
    g.appendChild(s('text', { x: tx, y: -(ya + yb) / 2, 'text-anchor': 'middle', stroke: 'none', transform: `rotate(-90 ${tx} ${-(ya + yb) / 2})` }, text));
  };
  hd(0, sc.B, sc.H + fs * 0.9, fm(sc.B));
  vd(-6 - fs * 0.6, 0, sc.H, fm(sc.H), true);
  hd(0, sc.wall_to_glass, -fs * 1.0, fm(sc.wall_to_glass), true);
  vd(gx1 + fs * 0.4, sc.glass[0][1], sc.glass[2][1], 'стекло ' + fm(sc.glass_t));
  svg.appendChild(g);
  return svg;
}

function dimTools(g, fs) {
  const tick = fs * 0.35;
  const hd = (xa, xb, y, text, below = false) => {
    g.appendChild(s('line', { x1: xa, y1: -y, x2: xb, y2: -y }));
    g.appendChild(s('line', { x1: xa, y1: -y - tick, x2: xa, y2: -y + tick }));
    g.appendChild(s('line', { x1: xb, y1: -y - tick, x2: xb, y2: -y + tick }));
    g.appendChild(s('text', { x: (xa + xb) / 2, y: below ? -y + fs * 1.15 : -y - fs * 0.3, 'text-anchor': 'middle', stroke: 'none' }, text));
  };
  const vd = (x, ya, yb, text, left = false) => {
    g.appendChild(s('line', { x1: x, y1: -ya, x2: x, y2: -yb }));
    g.appendChild(s('line', { x1: x - tick, y1: -ya, x2: x + tick, y2: -ya }));
    g.appendChild(s('line', { x1: x - tick, y1: -yb, x2: x + tick, y2: -yb }));
    const tx = left ? x - fs * 0.4 : x + fs * 1.05;
    g.appendChild(s('text', { x: tx, y: -(ya + yb) / 2, 'text-anchor': 'middle', stroke: 'none', transform: `rotate(-90 ${tx} ${-(ya + yb) / 2})` }, text));
  };
  return { hd, vd };
}

// Уплотнитель с лепестком: паз на своём стекле, лепесток через зазор на соседнее.
function sealSectionSvg(pr, glassT, gap, height) {
  const sc = sealSection(pr, glassT, gap);
  const fs = Math.max(sc.H * 1.6, sc.B) * 0.065;
  const x0 = sc.neighbor.length ? sc.neighbor[0][0] : 0;
  const x1 = sc.glass[1][0];
  const pad = fs * 3;
  const svg = s('svg', { viewBox: [x0 - pad * 0.3, -sc.H - pad * 1.6, x1 - x0 + pad * 1.6, sc.H + pad * 3.4].join(' '), class: 'prof-sec', style: `width:100%;height:${height}px;display:block` });
  const P = (pts) => 'M' + pts.map(([x, y]) => `${x},${-y}`).join('L') + 'Z';
  const lw = fs * 0.09;
  if (sc.neighbor.length) svg.appendChild(s('path', { d: P(sc.neighbor), fill: '#eef4f6', stroke: '#7fa7b6', 'stroke-width': lw * 1.4, 'stroke-dasharray': `${fs * 0.4} ${fs * 0.25}` }));
  svg.appendChild(s('path', { d: P(sc.glass), fill: '#e8f3f7', stroke: '#1f6f8b', 'stroke-width': lw * 1.4 }));
  svg.appendChild(s('path', { d: P(sc.outline), fill: '#b9c4cc', stroke: '#24323c', 'stroke-width': lw * 1.4 }));
  const g = s('g', { stroke: '#2c3e50', 'stroke-width': lw, fill: '#2c3e50', 'font-size': fs, 'font-family': 'inherit' });
  const { hd, vd } = dimTools(g, fs);
  hd(0, sc.B, sc.H + fs * 1.9, fm(sc.B));
  hd(0, sc.flap, sc.H + fs * 0.6, 'лепесток ' + fm(sc.flap));
  vd(sc.B + fs * 0.6, 0, sc.H, fm(sc.H));
  vd(x1 + fs * 0.4, sc.glass[0][1], sc.glass[2][1], 'стекло ' + fm(sc.glass_t));
  if (sc.neighbor.length) {
    const nb = sc.neighbor[1][0];
    hd(nb, sc.flap + sc.wall, -fs * 0.9, 'зазор ' + fm(sc.gap), true);
    if (nb > 0) hd(0, nb, -fs * 2.6, 'нахлёст ' + fm(nb), true);
  }
  svg.appendChild(g);
  return svg;
}

// Магнитный уплотнитель: своя половина + ответная (пунктиром), повернутая на угол пары.
function magnetSectionSvg(pr, glassT, height) {
  const sc = magnetSection(pr, glassT);
  const ang = sc.angle;
  const fs = (sc.B + sc.H) * 0.06;
  const P = (pts) => 'M' + pts.map(([x, y]) => `${x},${-y}`).join('L') + 'Z';
  const lw = fs * 0.09;
  // ось своего стекла — y = H/2; ответная половина зеркальна относительно линии стыка (x = 0) и повернута
  const cy = sc.H / 2;
  const span = ang >= 179 ? [-sc.glass[1][0], sc.glass[1][0]] : [-sc.H, sc.glass[1][0]];
  const top = ang >= 179 ? sc.H : sc.H / 2 + sc.glass[1][0];
  const svg = s('svg', { viewBox: [span[0] - fs * 2, -top - fs * 2.5, span[1] - span[0] + fs * 4.5, top + fs * 5].join(' '), class: 'prof-sec', style: `width:100%;height:${height}px;display:block` });
  const half = (g, dashed) => {
    g.appendChild(s('path', { d: P(sc.glass), fill: dashed ? '#eef4f6' : '#e8f3f7', stroke: '#1f6f8b', 'stroke-width': lw * 1.4, 'stroke-dasharray': dashed ? `${fs * 0.4} ${fs * 0.25}` : null }));
    g.appendChild(s('path', { d: P(sc.outline), fill: '#b9c4cc', stroke: '#24323c', 'stroke-width': lw * 1.4, 'stroke-dasharray': dashed ? `${fs * 0.4} ${fs * 0.25}` : null }));
    g.appendChild(s('path', { d: P(sc.magnet_pts), fill: '#2d3436', stroke: 'none' }));
  };
  half(svg, false);
  // ответная: отражение x → −x, затем поворот вокруг точки стыка (0, H/2) на (180° − угол)
  const rot = ang >= 179 ? 0 : 180 - ang;
  const other = s('g', { transform: `rotate(${rot} 0 ${-cy}) scale(-1 1)` });
  half(other, true);
  svg.appendChild(other);
  const g = s('g', { stroke: '#2c3e50', 'stroke-width': lw, fill: '#2c3e50', 'font-size': fs, 'font-family': 'inherit' });
  const { hd, vd } = dimTools(g, fs);
  hd(0, sc.to_axis, -fs * 1.1, fm(sc.to_axis), true);
  vd(sc.glass[1][0] + fs * 0.4, sc.glass[0][1], sc.glass[2][1], 'стекло ' + fm(sc.glass_t));
  g.appendChild(s('text', { x: sc.B, y: -sc.H - fs * 0.6, 'text-anchor': 'middle', stroke: 'none' }, `${fm(ang)}°`));
  svg.appendChild(g);
  return svg;
}

// Вертикальное сечение раздвижной системы (схема с разрывом по высоте).
export function slidingSectionSvg(sec, { height = 300 } = {}) {
  const [x0, y0, x1, y1] = sec.bbox;
  const svg = s('svg', { viewBox: `${x0} ${-y1} ${x1 - x0} ${y1 - y0}`, class: 'prof-sec', style: `width:100%;height:${height}px;display:block` });
  const fs = (y1 - y0) * 0.032;
  const lw = fs * 0.08;
  const fill = { glass: '#e8f3f7', track: '#aab4bc', bolt: '#7f8a93', hw: '#5d6d7e', roller: '#d6dbdf', profile: '#aab4bc', guide: '#c8ced3', slot: '#ffffff' };
  const stroke = { glass: '#1f6f8b', roller: '#5d6d7e' };
  for (const it of sec.items) {
    if (it.t === 'rect') svg.appendChild(s('rect', { x: it.x0, y: -it.y1, width: it.x1 - it.x0, height: it.y1 - it.y0, fill: fill[it.cls] || '#ccc', stroke: stroke[it.cls] || '#24323c', 'stroke-width': lw * 1.3 }));
    else svg.appendChild(s('line', { x1: it.p1[0], y1: -it.p1[1], x2: it.p2[0], y2: -it.p2[1], stroke: it.cls === 'floor' ? '#24323c' : '#9aa5ad', 'stroke-width': it.cls === 'floor' ? lw * 3 : lw, 'stroke-dasharray': it.cls === 'break' ? `${fs * 0.5} ${fs * 0.3}` : null }));
  }
  const g = s('g', { stroke: '#c0392b', 'stroke-width': lw, fill: '#c0392b', 'font-size': fs, 'font-family': 'inherit' });
  const { hd, vd } = dimTools(g, fs);
  for (const d of sec.dims) {
    if (d.dir === 'v') vd(d.p1[0], d.p1[1], d.p2[1], d.text, d.p1[0] < 0);
    else hd(d.p1[0], d.p2[0], d.p1[1], d.text);
  }
  svg.appendChild(g);
  for (const l of sec.labels || []) svg.appendChild(s('text', { x: l.p[0], y: -l.p[1], 'font-size': fs * 0.8, fill: '#2c3e50', 'text-anchor': l.anchor || 'start' }, l.text));
  return svg;
}
