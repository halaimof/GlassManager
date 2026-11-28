// Панель свойств конструктора. Все производственные значения — точные числа.
import { h, field, numInput, textInput, selectInput, checkInput, segmented, fmt, uid, clone, promptDlg } from './ui.js';
import { api, invalidateLib } from './api.js';
import { profileSectionSvg, slidingSectionSvg } from './draw.js';

const EDGE_RU = { left: 'Лево', right: 'Право', top: 'Верх', bottom: 'Низ' };
const SIDE_KINDS = [['auto', 'Авто'], ['wall', 'Стена'], ['glass', 'Стекло'], ['free', 'Свободный']];
const TOP_KINDS = [['free', 'Свободный'], ['ceiling', 'Потолок']];
const BOTTOM_KINDS = [['floor', 'Пол'], ['free', 'Свободный']];
const X_REFS = [['left', 'от левого края'], ['right', 'от правого края'], ['center', 'от центра'], ['abs', 'вручную (X)']];
const Y_REFS = [['top', 'от верха'], ['bottom', 'от низа'], ['center', 'от центра'], ['axis', 'от оси'], ['abs', 'вручную (Y)']];
const POS_REFS = [['top', 'от верха стекла A'], ['bottom', 'от низа стекла A'], ['center', 'от центра'], ['axis', 'от оси']];
const POS_REFS_H = [['left', 'от левого края'], ['right', 'от правого края'], ['center', 'от центра']];

const sec = (title, ...children) => h('div.props-sec', title ? h('div.sec-title', title) : null, ...children);

export function renderProps(ctx) {
  const { sel } = ctx;
  if (!sel) return productProps(ctx);
  if (sel.type === 'glass') return glassProps(ctx, sel.id);
  if (sel.type === 'op') return opProps(ctx, sel.id);
  if (sel.type === 'hw') return hwProps(ctx, sel.id);
  if (sel.type === 'axis') return axisProps(ctx, sel.id);
  if (sel.type === 'extra') return extraProps(ctx, sel.id);
  return productProps(ctx);
}

function messages(res) {
  return [
    ...(res.errors || []).map((e) => h('div.msg.err', e)),
    ...(res.warnings || []).map((w) => h('div.msg.warn', w)),
  ];
}

// ------------------------------------------------------------------ изделие
function productProps(ctx) {
  const { data, res, change, lists } = ctx;
  const m = data.measurement, st = data.settings, gp = data.gaps;
  const mset = (k) => (v) => change((d) => { d.measurement[k] = v; });
  const sset = (k) => (v) => change((d) => { d.settings[k] = v; });
  const gset = (k) => (v) => change((d) => { d.gaps[k] = v ?? 0; });
  const hasSide = data.panels.some((p) => p.plane === 'side');
  const tmpl = lists.templates.find((t) => t.id === data.template_id);
  const kit = lists.kits.find((k) => k.id === data.kit_id);
  return h('div.props',
    h('h3', 'Изделие'),
    ...messages(res),
    res.opening && res.opening.W ? h('div.readout',
      h('span', 'Расчётный проём'), h('b', `${fmt(res.opening.W)} × ${fmt(res.opening.H)}`),
      ...res.planes.map((p) => [h('span', `${p.name}: доступно под стекла`), h('b', fmt(p.A))])) : null,
    data.panels.some((p) => p.type === 'sliding_door') ? slidingSection(ctx) : null,
    sec('Замер проёма, мм',
      h('div.grid3',
        field('Ш. сверху', numInput(m.width_top, mset('width_top'), { key: 'm.wt' })),
        field('Ш. центр', numInput(m.width_mid, mset('width_mid'), { key: 'm.wm' })),
        field('Ш. снизу', numInput(m.width_bottom, mset('width_bottom'), { key: 'm.wb' })),
        field('В. слева', numInput(m.height_left, mset('height_left'), { key: 'm.hl' })),
        field('В. справа', numInput(m.height_right, mset('height_right'), { key: 'm.hr' })),
        hasSide ? field('Глубина', numInput(m.depth, mset('depth'), { key: 'm.d' })) : h('span')),
      h('span.hint', 'Расчёт ведётся по минимальной ширине и высоте.')),
    sec('Высота стекол',
      segmented([['fixed', 'Задана'], ['opening', 'По проёму']], st.top_mode, sset('top_mode')),
      st.top_mode === 'fixed' ? field('Верх стекол от пола', numInput(st.top_height, sset('top_height'), { key: 's.th', unit: 'мм' })) :
        field('Зазор верх стекла ↔ верх проёма', numInput(gp.top, gset('top'), { key: 'g.top', unit: 'мм' })),
      checkInput(st.common_top, sset('common_top'), 'Общий верх стекол (перепады — снизу)')),
    sec('Технологические зазоры, мм',
      h('div.grid2',
        field('Стекло ↔ стекло', numInput(gp.glass_glass, gset('glass_glass'), { key: 'g.gg' })),
        field('Дверь ↔ пол', numInput(gp.door_floor, gset('door_floor'), { key: 'g.df' })),
        field('Глухарь ↔ пол', numInput(gp.fixed_floor, gset('fixed_floor'), { key: 'g.ff' }), 'без профиля'),
        field('Стекло ↔ стена', numInput(gp.wall, gset('wall'), { key: 'g.w' }), 'без профиля/петли')),
      h('span.hint', 'Профиль на кромке и зазор петли из базы имеют приоритет. Точное значение можно задать на кромке стекла.')),
    sec('Стекло по умолчанию',
      h('div.grid2',
        field('Толщина', numInput(st.thickness, sset('thickness'), { key: 's.t', unit: 'мм' })),
        field('Цвет', colorInput(st.color, sset('color'))),
        field('Тип стекла', textInput(st.glass_type, sset('glass_type'))),
        field('Обработка кромки', textInput(st.edge_work, sset('edge_work')))),
      checkInput(st.tempered, sset('tempered'), 'Закалка')),
    sec('Фурнитура и чертёж',
      field('Цвет фурнитуры', textInput(st.hardware_color, sset('hardware_color'))),
      field('Габарит высоты на чертеже', segmented([['auto', 'Авто'], ['left', 'Слева'], ['right', 'Справа']], st.dim_side, sset('dim_side')),
        'Авто — с противоположной стороны от основной фурнитуры'),
      checkInput(st.node_details, sset('node_details'), 'Чертежи узлов крупным планом (PDF для производства)'),
      st.node_details ? h('span.hint', `Будет листов узлов: ${(res.nodes || []).length}. Одинаковые узлы на одном стыке объединяются в один лист.`) : null),
    sec('Шаблон и комплект',
      h('div.readout', h('span', 'Конструкция'), h('b', tmpl ? tmpl.name : '—'), h('span', 'Комплект'), h('b', kit ? kit.name : '—')),
      h('div.row', h('button.btn.sm', { onclick: ctx.applyTemplateDlg }, 'Сменить конструкцию…'), h('button.btn.sm', { onclick: ctx.applyKitDlg }, 'Применить комплект…'))));
}

// ------------------------------------------------------------------ раздвижная система
const SL_DEF = { fixed_width: 'A / 2', overlap: 50, glass_gap: 35, fixed_bottom: 5, door_bottom: 10, door_top_drop: 0, track_y: 65, track_h: 30, track_t: 10,
  mount_d: 12, mount_edge: 100, mount_count: 0, roller_y: 40, roller_edge: 80, roller_d: 12, stop_y: 115, stop_d: 10, stop_count: 2, track_length: 'L',
  guide_len: 50.5, guide_w: 31, guide_h: 23, guide_slot: 14, guide_floor: 4, guide_offset: 0 };
function slidingSection(ctx) {
  const { data, res, change, lists } = ctx;
  const sl = data.sliding || {};
  const on = !!sl.enabled;
  const val = (k) => (sl[k] ?? SL_DEF[k]);
  const set = (k) => (v) => change((d) => { d.sliding = d.sliding || {}; d.sliding[k] = v; });
  const num = (k, label, hint) => field(label, numInput(val(k), set(k), { key: 'sl.' + k, unit: 'мм' }), hint);
  const info = res.sliding;
  const comp = sl.components || {};
  const compSel = (key, label, pool) => field(label, selectInput(pool.map((m) => [m.id, m.name]), comp[key], (v) => change((d) => {
    d.sliding = d.sliding || {}; d.sliding.components = { ...(d.sliding.components || {}), [key]: v };
  }), { empty: '— без модели (общее название) —' }));
  return sec('Раздвижная система (трек по неподвижному стеклу)',
    checkInput(on, (v) => change((d) => { d.sliding = { ...(d.sliding || {}), enabled: v }; }), 'Считать по системе: ширины, низ, отверстия, трек, спецификация'),
    !on ? h('span.hint', 'Выключено — ширины и положение по формулам стекол, отверстия вручную.') : [
      info ? h('div.readout',
        h('span', 'Трек'), h('b', `${fmt(info.track_length)} мм`),
        h('span', 'Перехлёст двери'), h('b', `${fmt(info.overlap)} мм`)) : null,
      info ? h('div.sl-section', slidingSectionSvg(info.section, { height: 300 })) : null,
      h('div.sec-title.small', 'Стекла'),
      h('div.grid2',
        field('Ширина неподвижного', textInput(val('fixed_width'), set('fixed_width'), { key: 'sl.fw' }), 'формула: A — доступно, L — проём'),
        num('overlap', 'Перехлёст двери'),
        num('glass_gap', 'Между стеклами', 'в плане, чистый'),
        num('fixed_bottom', 'Низ неподвижного от пола', 'опорный профиль (5)'),
        num('door_bottom', 'Низ двери от пола', 'направляющая (10)'),
        num('door_top_drop', 'Дверь ниже верха на')),
      h('div.sec-title.small', 'Трек и крепления (неподвижное стекло)'),
      h('div.grid2',
        num('track_y', 'Ось крепления от верха', '65'),
        num('mount_d', 'Ø отверстия крепления'),
        num('mount_edge', 'Крайние крепления от кромок'),
        field('Креплений', numInput(val('mount_count'), set('mount_count'), { key: 'sl.mc', placeholder: 'авто' }), '0 — авто: 2, шире 1000 мм — 3'),
        field('Длина трека', textInput(val('track_length'), set('track_length'), { key: 'sl.tl' }), 'формула: L — проём, Ws/Wd — ширины стекол'),
        num('track_h', 'Трек: высота'), num('track_t', 'Трек: толщина')),
      h('div.sec-title.small', 'Дверь: ролики и ограничители'),
      h('div.grid2',
        num('roller_y', 'Ось роликов от верха двери'), num('roller_edge', 'Ролики от кромок двери'),
        num('roller_d', 'Ø отверстия ролика'),
        num('stop_y', 'Ограничитель от верха двери'), num('stop_d', 'Ø отверстия ограничителя'),
        field('Ограничителей', numInput(val('stop_count'), set('stop_count'), { key: 'sl.sc' }))),
      h('div.sec-title.small', 'Направляющая напольная (по умолчанию BE-238)'),
      h('div.grid2',
        num('guide_len', 'Длина (вдоль двери)', '50,5'), num('guide_w', 'Ширина', '31'),
        num('guide_h', 'Высота', '23'), num('guide_slot', 'Паз', '14'),
        num('guide_floor', 'Дно паза', '4'),
        num('guide_offset', 'От края двери', 'край, который заходит на неподвижное стекло; 0 — вплотную')),
      h('div.sec-title.small', 'Модели из базы (для спецификации)'),
      compSel('track', 'Трек', [...lists.profiles, ...lists.hardware]),
      compSel('roller', 'Ролик', lists.hardware), compSel('stop', 'Ограничитель', lists.hardware),
      compSel('mount', 'Крепление трека', lists.hardware), compSel('guide', 'Направляющая', lists.hardware),
      h('span.hint', 'Низ неподвижного стекла можно задать и профилем на кромке «Низ» (например опорный 2756-5) — тогда берётся вычет профиля.'),
    ]);
}

const COLORS = ['Прозрачное', 'Осветлённое', 'Бронза', 'Графит', 'Матовое', 'Зеркало серебро', 'Зеркало бронза', 'Зеркало графит'];
function colorInput(value, onChange) {
  const id = 'colors-' + uid().slice(0, 6);
  const inp = textInput(value, onChange);
  inp.setAttribute('list', id);
  return h('span', inp, h('datalist', { id }, COLORS.map((c) => h('option', { value: c }))));
}

// ------------------------------------------------------------------ профили на кромках стекла
function profileCards(p, g, res, lists) {
  const used = [...new Set(Object.values(p.edges).map((e) => e.profile_id).filter(Boolean))];
  return used.map((pid) => {
    const pr = lists.profiles.find((x) => x.id === pid);
    if (!pr) return h('div.msg.err', 'Профиль удалён из библиотеки');
    const row = ((res.bom || {}).hardware || []).find((r) => r.kind === 'profile' && r.profile_id === pid);
    const mine = row ? row.pieces.filter((x) => x.glass_id === p.id) : [];
    const d = pr.data || {};
    const thick = g ? g.thickness : null;
    const bad = thick && ((d.slot && thick > d.slot) || (d.thickness_max && thick > d.thickness_max) || (d.thickness_min && thick < d.thickness_min));
    const bars = row && row.plan ? h('div.bars', row.plan.bars.map((b, i) => h('div.bar', { title: `Хлыст №${i + 1}` + (b.joined ? ' (стык)' : `, остаток ${fmt(b.rest)} мм`) },
      b.cuts.map((c) => h('span' + (c.part ? '.part' : '') + (c.glass_id === p.id ? '.mine' : ''), { style: { width: (100 * c.len / row.bar) + '%' }, title: `${fmt(c.len)} — ${c.label}` }, fmt(c.len)))))) : null;
    const sealBands = g ? (g.profile_bands || []).filter((b) => b.profile_id === pid && b.seal_info) : [];
    const si = sealBands.find((b) => b.seal_info.neighbor) || null;
    return h('div.prof-card',
      profileSectionSvg(d, thick, { height: 130, gap: si ? si.seal_info.gap : null }),
      d.kind === 'seal' ? h('div.small', si ? [`К стеклу «${si.seal_info.neighbor}»: зазор ${fmt(si.seal_info.gap)} мм, нахлёст лепестка ${fmt(si.seal_info.overlap)} мм`,
        si.seal_info.gap < si.seal_info.wall ? h('div', { style: { color: '#c0392b' } }, 'Зазор меньше стенки уплотнителя') : null,
        si.seal_info.overlap < 3 ? h('div', { style: { color: '#c0392b' } }, 'Лепесток не перекрывает зазор') : null]
        : (sealBands.length ? 'Соседнего стекла рядом нет — лепесток ни на что не ложится' : '')) : null,
      h('div.col', { style: { gap: '2px' } },
        h('b', pr.name),
        d.kind === 'magnet' ? h('span.small', `магнитный ${d.angle || 90}° · до оси/стыка ${fmt(d.to_axis)} · паз ${fmt(d.slot)}`) :
        d.kind === 'seal' ? h('span.small', `уплотнитель ${fmt(d.depth)}×${fmt(d.height)} · паз ${fmt(d.slot)} · лепесток ${fmt(d.flap)} · размеры стекол не меняет`)
          : h('span.small', `${fmt(d.depth)}×${fmt(d.height)} · паз ${fmt(d.slot || d.thickness_max)} · от стены до стекла ${d.wall_to_glass != null ? fmt(d.wall_to_glass) : '—'} · вычет ${fmt(pr.deduction)} мм`),
        bad ? h('span.small', { style: { color: '#c0392b' } }, `Стекло ${fmt(thick)} мм не подходит в паз этого профиля`) : null,
        h('span.small', 'Это стекло: ' + (mine.map((x) => `${x.label.split(': ').pop()} ${fmt(x.len)}`).join(', ') || '—')),
        row ? h('span.small.muted', row.plan ? `Всё изделие: ${row.pieces.length} отр. → ${row.qty} хл. по ${fmt(row.bar)} мм (отход ${fmt(row.plan.waste)} мм)`
          : 'Длина хлыста не задана в библиотеке — количество хлыстов не считается') : null,
        bars));
  });
}

// ------------------------------------------------------------------ стекло
function glassProps(ctx, id) {
  const { data, res, change, lists } = ctx;
  const p = data.panels.find((x) => x.id === id);
  const g = res.glasses.find((x) => x.id === id);
  if (!p) return productProps(ctx);
  const set = (fn) => change((d) => { fn(d.panels.find((x) => x.id === id), d); });
  const wm = p.width.mode;
  const others = data.panels.filter((x) => x.id !== id);
  const ops = data.operations.filter((o) => o.panel_id === id);
  const profOpts = lists.profiles.map((pr) => [pr.id, (pr.data || {}).kind === 'seal' ? `${pr.name} (уплотнитель)` : (pr.data || {}).kind === 'magnet' ? `${pr.name} (магнит ${(pr.data || {}).angle || 90}°)` : `${pr.name} (−${fmt(pr.deduction)})`]);
  const edgeRow = (side) => {
    const e = p.edges[side];
    const kinds = side === 'top' ? TOP_KINDS : side === 'bottom' ? BOTTOM_KINDS : SIDE_KINDS;
    return [
      h('span', EDGE_RU[side]),
      selectInput(kinds, e.kind, (v) => set((x) => { x.edges[side].kind = v; })),
      selectInput(profOpts, e.profile_id, (v) => set((x) => { x.edges[side].profile_id = v; }), { empty: '— без профиля —' }),
      numInput(e.override, (v) => set((x) => { x.edges[side].override = v; }), { placeholder: 'авто', key: `e.${side}` }),
    ];
  };
  return h('div.props',
    h('h3', h('span.dot.glass'), p.name),
    g ? h('div.readout',
      h('span', 'Размер стекла'), h('b', `${fmt(g.w)} × ${fmt(g.h)} × ${fmt(g.thickness)}`),
      h('span', 'Положение X / Y (низ)'), h('b', `${fmt(g.x)} / ${fmt(g.y)}`),
      h('span', 'Отверстий / вырезов'), h('b', `${g.holes.length} / ${g.cut_boxes.length + g.inner.length}`)) : null,
    ...(res.errors || []).filter((e) => e.startsWith(p.name)).map((e) => h('div.msg.err', e)),
    sec(null,
      h('div.grid2',
        field('Название', textInput(p.name, (v) => set((x) => { x.name = v || x.name; }), { key: 'p.name' })),
        field('Тип', selectInput(Object.entries(lists.meta.panel_types), p.type, (v) => set((x) => { x.type = v; })))),
      data.panels.some((x) => x.plane === 'side') || p.plane === 'side' ?
        field('Плоскость', segmented([['front', 'Фронт'], ['side', 'Боковая']], p.plane, (v) => set((x) => { x.plane = v; }))) : null),
    sec('Ширина',
      segmented([['auto', 'Авто'], ['value', 'Число'], ['formula', 'Формула']], wm, (v) => set((x) => { x.width.mode = v; if (v === 'value' && x.width.value == null && g) x.width.value = Math.round(g.w); })),
      wm === 'value' ? field('Ширина', numInput(p.width.value, (v) => set((x) => { x.width.value = v; }), { key: 'p.wv', unit: 'мм' })) : null,
      wm === 'formula' ? field('Формула ширины', textInput(p.width.formula, (v) => set((x) => { x.width.formula = v; }), { key: 'p.wf', placeholder: 'A / 2 + 30' }),
        'L — проём, A — доступно под стекла, H — высота, dl/dr — вычеты у стен, T — толщина') : null,
      wm === 'auto' ? h('span.hint', 'Остаток проёма после вычетов, зазоров и стекол с заданной шириной.') : null,
      field('Ручная корректировка ширины', numInput(p.width_override, (v) => set((x) => { x.width_override = v; }), { key: 'p.wo', placeholder: 'нет', unit: 'мм' }), 'Перекрывает расчёт'),
      field('Положение X (формула)', textInput(p.x_formula, (v) => set((x) => { x.x_formula = v; }), { key: 'p.xf', placeholder: 'по порядку' }),
        'Для раздвижных: L - dr - w. Пусто — по порядку с зазорами.')),
    sec('Высота',
      field('Ручная высота', numInput(p.height_override, (v) => set((x) => { x.height_override = v; }), { key: 'p.ho', placeholder: 'авто', unit: 'мм' }), 'Отсчёт сверху вниз — верх сохраняется'),
      field('Выровнять по верху с…', selectInput(others.map((o) => [o.id, o.name]), p.align_top_with, (v) => set((x) => { x.align_top_with = v; }), { empty: '— общий/свой верх —' })),
      field('Низ стекла от пола (вручную)', numInput(p.y_override, (v) => set((x) => { x.y_override = v; }), { key: 'p.yo', placeholder: 'авто', unit: 'мм' }))),
    sec('Кромки: тип, профиль, вычет',
      h('div.edge-table', h('span.eh', ''), h('span.eh', 'Примыкание'), h('span.eh', 'Профиль / уплотн.'), h('span.eh', 'Вычет'),
        ...['left', 'right', 'top', 'bottom'].flatMap(edgeRow)),
      h('span.hint', 'Вычет — точное значение зазора/посадки на эту кромку (мм). Пусто — по профилю, фурнитуре и правилам зазоров.'),
      ...profileCards(p, g, res, lists)),
    shapeSection(p, set),
    lightSection(p, g, set),
    p.type === 'door' ? sec('Открывание двери',
      field('Куда открывается', segmented([['auto', 'Авто'], ['out', 'Наружу'], ['in', 'Внутрь'], ['both', 'В обе стороны']], p.opening || 'auto', (v) => set((x) => { x.opening = v === 'auto' ? null : v; })),
        '«Авто»: маятниковые петли — в обе стороны, односторонние — наружу'),
      ...((res.plan && res.plan.items) || []).filter((it) => it.kind === 'swing' && it.id === p.id && it.clash)
        .map((it) => h('div.msg.err', `При открывании ${it.dir === 'in' ? 'внутрь' : 'наружу'} задевает: ${[...new Set(it.clash)].join(', ')}`)),
      field('Петли', segmented([['auto', 'Авто'], ['left', 'Слева'], ['right', 'Справа']], p.hinge_side || 'auto', (v) => set((x) => { x.hinge_side = v === 'auto' ? null : v; }))),
      h('span.hint', 'Петли «Авто» — по установленным петлям, иначе у соседнего стекла. Траектория и задевание — на виде «Сверху» и в PDF.')) : null,
    p.type === 'mirror' || (p.light && p.light.enabled) || p.back ? backSection(p, set) : null,
    sec('Стекло',
      h('div.grid2',
        field('Толщина', numInput(p.thickness, (v) => set((x) => { x.thickness = v; }), { placeholder: String(data.settings.thickness), key: 'p.t' })),
        field('Цвет', colorInput(p.color || '', (v) => set((x) => { x.color = v || null; }))),
        field('Тип стекла', textInput(p.glass_type || '', (v) => set((x) => { x.glass_type = v || null; }), { placeholder: data.settings.glass_type })),
        field('Кромка', textInput(p.edge_work || '', (v) => set((x) => { x.edge_work = v || null; }), { placeholder: data.settings.edge_work })),
        field('Количество', numInput(p.qty, (v) => set((x) => { x.qty = Math.max(1, Math.round(v || 1)); }), { key: 'p.q' }))),
      h('span.hint', 'Пустые поля — значения изделия.')),
    sec('Обработка стекла',
      h('div.row',
        h('button.btn.sm', { onclick: () => ctx.addOp('hole', id) }, '+ Отверстие'),
        h('button.btn.sm', { onclick: () => ctx.addOp('group', id) }, '+ Группа'),
        h('button.btn.sm', { onclick: () => ctx.addOp('cutout', id) }, '+ Вырез')),
      h('div.row',
        h('button.btn.sm', { onclick: () => ctx.applyOpTemplateDlg(id) }, 'Из шаблона…'),
        ops.length ? h('button.btn.sm', { onclick: async () => {
          const name = await promptDlg('Сохранить обработку как шаблон', `${p.name} — схема`);
          if (!name) return;
          const items = ops.map((o) => { const c = clone(o); delete c.id; delete c.panel_id; return c; });
          await api.post('/api/lib/op_templates', { name, data: { items, description: `Из стекла «${p.name}»` } });
          invalidateLib('op_templates'); await ctx.reloadLists();
        } }, 'Сохранить как шаблон') : null)),
    sec(null, h('div.row',
      h('button.btn.sm', { onclick: () => ctx.moveGlass(id, -1) }, '← Левее'),
      h('button.btn.sm', { onclick: () => ctx.moveGlass(id, 1) }, 'Правее →'),
      h('button.btn.sm', { onclick: () => ctx.duplicateGlass(id) }, 'Дублировать'),
      h('button.btn.sm', { onclick: () => ctx.downloadGlassDxf(id) }, 'DXF'),
      h('button.btn.sm.danger', { onclick: () => ctx.removeSel() }, 'Удалить'))));
}

function shapeSection(p, set) {
  const shape = p.shape || { type: 'rect' };
  const body = [segmented([['rect', 'Прямоугольник'], ['quad', '4-угольник'], ['straight_arc', 'Край + дуга'], ['polygon', 'Многоугольник']], shape.type, (v) => set((x) => {
    if (v === 'quad') x.shape = { type: 'quad', top: x.width.value || 700, bottom: x.width.value || 700, left: 2000, right: 2000, corner: 'tl', angle: 90 };
    else if (v === 'polygon') x.shape = { type: 'polygon', points: [[0, 0], [800, 0], [800, 1800], [0, 2000]], arcs: [] };
    else if (v === 'straight_arc') x.shape = { type: 'straight_arc', H: 2500, R: 1857, W: 1245, mirror: false };
    else x.shape = { type: 'rect' };
  }))];
  if (shape.type === 'quad') {
    const q = (k) => (v) => set((x) => { x.shape[k] = v; });
    body.push(h('div.grid2',
      field('Верх', numInput(shape.top, q('top'), { key: 'q.t', unit: 'мм' })),
      field('Низ', numInput(shape.bottom, q('bottom'), { key: 'q.b', unit: 'мм' })),
      field('Левая сторона', numInput(shape.left, q('left'), { key: 'q.l', unit: 'мм' })),
      field('Правая сторона', numInput(shape.right, q('right'), { key: 'q.r', unit: 'мм' })),
      field('Известный угол', selectInput([['tl', 'верхний левый'], ['tr', 'верхний правый'], ['bl', 'нижний левый'], ['br', 'нижний правый']], shape.corner, q('corner'))),
      field('Значение угла', numInput(shape.angle ?? 90, q('angle'), { key: 'q.a', unit: '°' }))),
      h('span.hint', 'Остальные вершины вычисляются. Невозможная геометрия — ошибка над панелью.'));
  } else if (shape.type === 'straight_arc') {
    const q = (k) => (v) => set((x) => { x.shape[k] = v; });
    body.push(h('div.grid3',
      field('Высота прямого края', numInput(shape.H, q('H'), { key: 'sa.h', unit: 'мм' })),
      field('Радиус дуги R', numInput(shape.R, q('R'), { key: 'sa.r', unit: 'мм' })),
      field('Наибольшая ширина', numInput(shape.W, q('W'), { key: 'sa.w', unit: 'мм' }))),
      checkInput(shape.mirror, (v) => set((x) => { x.shape.mirror = v; }), 'Прямой край справа (зеркально)'),
      h('span.hint', 'Как на чертеже: прямой край, дуга R и наибольшая ширина. Где дуга выходит на низ — вычисляется (или дуга возвращается на прямой край — полукруглое зеркало).'));
  } else if (shape.type === 'polygon') {
    const arcs = shape.arcs || [];
    const line = (pt, i) => { const a = arcs[i]; return pt.join('; ') + (a && a.r ? `; R${a.r}${a.dir === 'in' ? '; in' : ''}${a.big ? '; big' : ''}` : ''); };
    const ta = h('textarea', { rows: 6, 'data-key': 'poly' }, (shape.points || []).map(line).join('\n'));
    ta.addEventListener('change', () => {
      const pts = [], arcsOut = [];
      for (const ln of ta.value.split('\n')) {
        const parts = ln.split(/[;\t]+/).map((v) => v.trim()).filter(Boolean);
        if (parts.length < 2) continue;
        const x = parseFloat(parts[0].replace(',', '.')), y = parseFloat(parts[1].replace(',', '.'));
        if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
        pts.push([x, y]);
        const rTok = parts.find((t, i) => i >= 2 && /^r?\s*\d/i.test(t));
        const r = rTok ? parseFloat(rTok.replace(/^r/i, '').replace(',', '.')) : null;
        arcsOut.push(r ? { r, dir: parts.some((t) => /^in$|^внутр|^вогн/i.test(t)) ? 'in' : 'out', big: parts.some((t) => /^big$|^больш/i.test(t)) } : null);
      }
      set((xx) => { xx.shape.points = pts; xx.shape.arcs = arcsOut; });
    });
    body.push(field('Вершины: X; Y [; R радиус дуги к следующей вершине; in — вогнутая; big — больше полукруга]', ta,
      'По строке на вершину, против часовой стрелки. Пример: 0; 0 ⏎ 1088; 0; R1857 ⏎ 0; 2500 — низ, дуга R1857 вверх к верху, прямой край вниз.'));
  } else {
    body.push(h('span.hint', 'Ширина и высота — из расчёта проёма или вручную.'));
  }
  return sec('Форма', ...body);
}

const MOUNT_TYPES = [['bracket', 'Кронштейн'], ['hook', 'Крючок / петля'], ['pad', 'Клеевое крепление'], ['rail', 'Шина / профиль']];
function backSection(p, set) {
  const B = p.back || {};
  const mounts = B.mounts || [];
  const wire = B.wire || {};
  const upd = (fn) => set((x) => { x.back = { mounts: [], wire: { enabled: false, d: 10, x: { ref: 'center', value: 0 }, y: { ref: 'top', value: 100 }, note: '' }, note: '', ...(x.back || {}) }; fn(x.back); });
  const yRefs = Y_REFS.filter((r) => !['axis', 'abs'].includes(r[0]));
  const xRefs = X_REFS.filter((r) => r[0] !== 'abs');
  return sec('Крепёж и вывод провода (вид сзади)',
    h('span.hint', 'Положения — по виду сзади (как размечают на обороте): «от левого края» — левый край на виде сзади. Размеры до центров.'),
    ...mounts.map((m, i) => h('div.item-row',
      h('div.row', selectInput(MOUNT_TYPES, m.type || 'bracket', (v) => upd((b) => { b.mounts[i].type = v; })),
        h('button.icon-btn.right', { title: 'Удалить', onclick: () => upd((b) => { b.mounts.splice(i, 1); }) }, '×')),
      h('div.grid2',
        field('Ширина', numInput(m.w ?? 60, (v) => upd((b) => { b.mounts[i].w = v; }), { key: `bm${i}.w`, unit: 'мм' })),
        field('Высота', numInput(m.h ?? 20, (v) => upd((b) => { b.mounts[i].h = v; }), { key: `bm${i}.h`, unit: 'мм' }))),
      field('Центр по X', refEditor(m.x || { ref: 'left', value: 150 }, xRefs, (v) => upd((b) => { b.mounts[i].x = v; }), [], `bm${i}.x`)),
      field('Центр по Y', refEditor(m.y || { ref: 'top', value: 150 }, yRefs, (v) => upd((b) => { b.mounts[i].y = v; }), [], `bm${i}.y`)))),
    h('div.row',
      h('button.btn.sm', { onclick: () => upd((b) => { b.mounts.push({ type: 'bracket', w: 60, h: 20, x: { ref: 'left', value: 150 }, y: { ref: 'top', value: 150 } }); }) }, '+ Крепёж'),
      h('button.btn.sm', { onclick: () => upd((b) => { b.mounts = [
        { type: 'bracket', w: 60, h: 20, x: { ref: 'left', value: 150 }, y: { ref: 'top', value: 150 } },
        { type: 'bracket', w: 60, h: 20, x: { ref: 'right', value: 150 }, y: { ref: 'top', value: 150 } }]; }) }, 'Схема: 2 кронштейна сверху')),
    checkInput(wire.enabled, (v) => upd((b) => { b.wire = { ...(b.wire || {}), enabled: v }; }), 'Вывод провода'),
    wire.enabled ? h('div.col',
      field('Диаметр отверстия/зоны', numInput(wire.d ?? 10, (v) => upd((b) => { b.wire.d = v; }), { key: 'bw.d', unit: 'мм' })),
      field('Центр по X', refEditor(wire.x || { ref: 'center', value: 0 }, xRefs, (v) => upd((b) => { b.wire.x = v; }), [], 'bw.x')),
      field('Центр по Y', refEditor(wire.y || { ref: 'top', value: 100 }, yRefs, (v) => upd((b) => { b.wire.y = v; }), [], 'bw.y')),
      field('Примечание к проводу', textInput(wire.note, (v) => upd((b) => { b.wire.note = v; }), { placeholder: 'провод 1,5 м, вилка' }))) : null,
    field('Примечание к креплению', textInput(B.note, (v) => upd((b) => { b.note = v; }), { placeholder: 'крепёж в комплекте' })));
}

function lightSection(p, g, set) {
  const L = p.light || {};
  const on = !!L.enabled;
  const upd = (fn) => set((x) => { x.light = { enabled: false, edges: 'all', stripe_w: 20, stripe_off: 30, led_off: 30, sensor: { enabled: false, d: 30, x: { ref: 'center', value: 0 }, y: { ref: 'bottom', value: 300 } }, ...(x.light || {}) }; fn(x.light); });
  const names = (g && g.edge_names) || [];
  const all = L.edges === 'all' || !Array.isArray(L.edges);
  const sel = Array.isArray(L.edges) ? L.edges : [];
  const sen = L.sensor || {};
  const res = (g && g.light) || null;
  return sec('Подсветка зеркала',
    checkInput(on, (v) => upd((l) => { l.enabled = v; }), 'Зеркало с подсветкой'),
    on ? h('div.col',
      h('label.check', h('input', { type: 'checkbox', checked: all, onchange: (e) => upd((l) => { l.edges = e.target.checked ? 'all' : []; }) }), h('span', 'По периметру')),
      !all ? h('div.col', names.map((nm, i) => h('label.check', h('input', { type: 'checkbox', checked: sel.includes(i), onchange: (e) => upd((l) => {
        const cur = Array.isArray(l.edges) ? l.edges.slice() : [];
        l.edges = e.target.checked ? [...new Set([...cur, i])].sort() : cur.filter((k) => k !== i);
      }) }), h('span', nm)))) : null,
      h('div.grid3',
        field('Матовая полоса', numInput(L.stripe_w ?? 20, (v) => upd((l) => { l.stripe_w = v ?? 0; }), { key: 'l.sw', unit: 'мм' }), '0 — без полосы'),
        field('Отступ полосы', numInput(L.stripe_off ?? 30, (v) => upd((l) => { l.stripe_off = v ?? 0; }), { key: 'l.so', unit: 'мм' }), 'от края'),
        field('Отступ ленты', numInput(L.led_off ?? 30, (v) => upd((l) => { l.led_off = v ?? 0; }), { key: 'l.lo', unit: 'мм' }), 'сзади, ось')),
      checkInput(sen.enabled, (v) => upd((l) => { l.sensor = { ...(l.sensor || {}), enabled: v }; }), 'Сенсорная кнопка'),
      sen.enabled ? h('div.col',
        field('Диаметр сенсора', numInput(sen.d ?? 30, (v) => upd((l) => { l.sensor.d = v; }), { key: 'l.sd', unit: 'мм' })),
        field('Центр по X', refEditor(sen.x || { ref: 'center', value: 0 }, X_REFS, (v) => upd((l) => { l.sensor.x = v; }), [], 'l.sx')),
        field('Центр по Y', refEditor(sen.y || { ref: 'bottom', value: 300 }, Y_REFS.filter((r) => r[0] !== 'axis'), (v) => upd((l) => { l.sensor.y = v; }), [], 'l.sy'))) : null,
      field('Примечание (питание, датчик, цвет света)', textInput(L.note, (v) => upd((l) => { l.note = v; }), { placeholder: 'тёплый свет 3000K, вывод провода сверху' })),
      res ? h('div.readout', h('span', 'Длина ленты'), h('b', `${(res.led_length / 1000).toFixed(2).replace('.', ',')} м`)) : null,
      h('span.hint', 'В PDF для производства — лист «вид с лица» (полоса, сенсор) и лист «вид сзади» (лента, зеркально). В DXF — слои MATTE и LED.')) : null);
}

// ------------------------------------------------------------------ обработка
function refEditor(spec, refs, onChange, axes, key) {
  const cur = spec || {};
  return h('div.grid2',
    selectInput(refs, cur.ref, (v) => onChange({ ...cur, ref: v })),
    numInput(cur.value ?? 0, (v) => onChange({ ...cur, value: v ?? 0 }), { key, unit: 'мм' }),
    cur.ref === 'axis' ? selectInput(axes.map((a) => [a.id, a.name || 'Ось']), cur.axis_id, (v) => onChange({ ...cur, axis_id: v }), { empty: '— ось —' }) : null);
}

function opProps(ctx, id) {
  const { data, change } = ctx;
  const op = data.operations.find((o) => o.id === id);
  if (!op) return productProps(ctx);
  const set = (fn) => change((d) => { fn(d.operations.find((o) => o.id === id)); });
  const glassOpts = data.panels.map((p) => [p.id, p.name]);
  const axes = data.axes;
  const title = { hole: 'Отверстие', group: 'Группа отверстий', cutout: 'Вырез / паз' }[op.type] || 'Обработка';
  const common = [
    field('Название', textInput(op.name || '', (v) => set((o) => { o.name = v; }), { placeholder: title })),
    field('Стекло', selectInput(glassOpts, op.panel_id, (v) => set((o) => { o.panel_id = v; }))),
  ];
  let body;
  if (op.type === 'hole') {
    body = [
      field('Диаметр Ø', numInput(op.d, (v) => set((o) => { o.d = v; }), { key: 'o.d', unit: 'мм' })),
      field('Привязка X', refEditor(op.x, X_REFS, (v) => set((o) => { o.x = v; }), axes, 'o.x')),
      field('Привязка Y', refEditor(op.y, Y_REFS, (v) => set((o) => { o.y = v; }), axes, 'o.y')),
      h('span.hint', 'При изменении размера стекла отступ от выбранной кромки сохраняется.'),
    ];
  } else if (op.type === 'cutout') {
    body = [
      h('div.grid3',
        field('Ширина', numInput(op.w, (v) => set((o) => { o.w = v; }), { key: 'o.w' })),
        field('Высота', numInput(op.h, (v) => set((o) => { o.h = v; }), { key: 'o.h' })),
        field('Радиус', numInput(op.r, (v) => set((o) => { o.r = v; }), { key: 'o.r' }))),
      field('По X', refEditor(op.x, X_REFS, (v) => set((o) => { o.x = v; }), axes, 'o.x')),
      field('до', selectInput([['edge', 'края выреза (ближнего к базе)'], ['center', 'центра выреза']], (op.anchor || {}).x || 'center',
        (v) => set((o) => { o.anchor = { ...(o.anchor || {}), x: v }; }))),
      field('По Y', refEditor(op.y, Y_REFS, (v) => set((o) => { o.y = v; }), axes, 'o.y')),
      field('до', selectInput([['edge', 'края выреза (ближнего к базе)'], ['center', 'центра выреза']], (op.anchor || {}).y || 'center',
        (v) => set((o) => { o.anchor = { ...(o.anchor || {}), y: v }; }))),
      h('span.hint', 'Пример: «от верха 300 до края выреза» — верхний край выреза в 300 мм от верха стекла; «от правого края 0 до края» — вырез вплотную к правой кромке. Вырез, касающийся кромки, меняет контур стекла.'),
    ];
  } else {
    const rep = op.repeat || { count: 1, step: 0, dir: 'v' };
    body = [
      ...op.items.map((it, i) => h('div.item-row',
        h('div.row', h('b.small', `Отверстие ${i + 1}`), h('button.icon-btn.right', { title: 'Удалить', onclick: () => set((o) => { o.items.splice(i, 1); }) }, '×')),
        field('Ø', numInput(it.d, (v) => set((o) => { o.items[i].d = v; }), { key: `gi${i}.d`, unit: 'мм' })),
        field('X', refEditor(it.x, X_REFS.filter((r) => r[0] !== 'abs'), (v) => set((o) => { o.items[i].x = v; }), axes, `gi${i}.x`)),
        field('Y', refEditor(it.y, Y_REFS, (v) => set((o) => { o.items[i].y = v; }), axes, `gi${i}.y`)))),
      h('button.btn.sm', { onclick: () => set((o) => { o.items.push({ d: 10, x: { ref: 'left', value: 80 }, y: { ref: 'top', value: 60 } }); }) }, '+ Отверстие в группу'),
      h('div.grid3',
        field('Количество', numInput(rep.count, (v) => set((o) => { o.repeat = { ...rep, count: Math.max(1, Math.round(v || 1)) }; }), { key: 'r.c' })),
        field('Шаг', numInput(rep.step, (v) => set((o) => { o.repeat = { ...rep, step: v || 0 }; }), { key: 'r.s' })),
        field('Направление', selectInput([['v', 'вертикально'], ['h', 'горизонтально']], rep.dir, (v) => set((o) => { o.repeat = { ...rep, dir: v }; })))),
      field('Зеркально', selectInput([['none', 'нет'], ['x', 'на противоположной стороне (слева↔справа)'], ['y', 'сверху↔снизу'], ['xy', 'по обеим осям']], op.mirror || 'none', (v) => set((o) => { o.mirror = v; }))),
    ];
  }
  return h('div.props', h('h3', h('span.dot.op'), op.name || title),
    sec(null, ...common), sec('Параметры', ...body),
    sec(null, h('div.row',
      h('button.btn.sm', { onclick: () => ctx.duplicateSel() }, 'Дублировать'),
      h('button.btn.sm', { onclick: () => set((o) => { o.disabled = !o.disabled; }) }, op.disabled ? 'Включить' : 'Отключить'),
      h('button.btn.sm.danger', { onclick: () => ctx.removeSel() }, 'Удалить'))));
}

// ------------------------------------------------------------------ фурнитура
function hwProps(ctx, id) {
  const { data, change, lists } = ctx;
  const inst = data.hardware.find((x) => x.id === id);
  if (!inst) return productProps(ctx);
  const model = lists.hardware.find((m) => m.id === inst.model_id);
  const set = (fn) => change((d) => { fn(d.hardware.find((x) => x.id === id)); });
  const sides = model ? (model.data.sides || []) : [];
  const glassOpts = data.panels.map((p) => [p.id, p.name]);
  const edgeOpts = Object.entries(EDGE_RU).map(([k, v]) => [k, v]);
  const firstEdge = (inst.targets[(sides[0] || {}).key || 'A'] || {}).edge || 'right';
  const horiz = firstEdge === 'top' || firstEdge === 'bottom';
  const pos = inst.pos || { ref: 'top', offset: 0 };
  return h('div.props',
    h('h3', h('span.dot.hw'), model ? model.name : 'Модель удалена'),
    model ? h('div.readout', h('span', 'Соединение'), h('b', lists.meta.connection_types[model.data.connection] || '—'),
      h('span', 'Зазор узла'), h('b', model.data.joint_gap != null ? fmt(model.data.joint_gap) + ' мм' : '—')) : h('div.msg.err', 'Модель удалена из базы'),
    sec(null, field('Модель', selectInput(lists.hardware.map((m) => [m.id, m.name]), inst.model_id, (v) => set((x) => { x.model_id = v; })))),
    sec('Стороны узла',
      ...sides.map((sd) => {
        const t = inst.targets[sd.key] || {};
        return h('div.item-row', h('b.small', `Сторона ${sd.key}${sd.label ? ' — ' + sd.label : ''}`),
          h('div.grid2',
            selectInput(glassOpts, t.panel_id, (v) => set((x) => { x.targets[sd.key] = { ...(x.targets[sd.key] || { edge: 'right' }), panel_id: v }; }), { empty: '— не применять —' }),
            selectInput(edgeOpts, t.edge || 'right', (v) => set((x) => { x.targets[sd.key] = { ...(x.targets[sd.key] || {}), edge: v }; }))));
      }),
      sides.length >= 2 ? h('button.btn.sm', { onclick: () => set((x) => {
        const [a, b] = [sides[0].key, sides[1].key];
        const ta = x.targets[a], tb = x.targets[b];
        x.targets[a] = tb; x.targets[b] = ta;
      }) }, '⇄ Поменять стороны A/B') : null,
      !sides.length ? h('span.hint', 'У модели нет обработки — только позиция спецификации.') : null),
    sec('Положение',
      field('Привязка', selectInput(horiz ? POS_REFS_H : POS_REFS, pos.ref, (v) => set((x) => { x.pos = { ...pos, ref: v }; }))),
      field('Отступ', numInput(pos.offset, (v) => set((x) => { x.pos = { ...pos, offset: v ?? 0 }; }), { key: 'hw.off', unit: 'мм' }), 'До точки привязки модели (оси узла)'),
      pos.ref === 'axis' ? field('Ось', selectInput(data.axes.map((a) => [a.id, a.name]), pos.axis_id, (v) => set((x) => { x.pos = { ...pos, axis_id: v }; }), { empty: '— выберите ось —' })) : null,
      checkInput(inst.flip, (v) => set((x) => { x.flip = v; }), 'Развернуть вдоль кромки'),
      field('Количество в спецификации', numInput(inst.qty || 1, (v) => set((x) => { x.qty = Math.max(1, Math.round(v || 1)); }), { key: 'hw.q' }))),
    sec(null, h('div.row',
      h('button.btn.sm', { onclick: () => ctx.duplicateSel() }, 'Дублировать'),
      h('button.btn.sm', { onclick: () => { location.hash = '#/hardware/' + inst.model_id; } }, 'Открыть модель'),
      h('button.btn.sm.danger', { onclick: () => ctx.removeSel() }, 'Удалить'))));
}

// ------------------------------------------------------------------ ось
function axisProps(ctx, id) {
  const { data, change, res } = ctx;
  const a = data.axes.find((x) => x.id === id);
  if (!a) return productProps(ctx);
  const ra = res.axes.find((x) => x.id === id);
  const set = (fn) => change((d) => { fn(d.axes.find((x) => x.id === id)); });
  const used = [...data.hardware.filter((x) => (x.pos || {}).axis_id === id), ...data.operations.filter((o) => (o.y || {}).axis_id === id)].length;
  return h('div.props', h('h3', h('span.dot.axis'), a.name || 'Ось'),
    ra ? h('div.readout', h('span', 'Высота от пола'), h('b', fmt(ra.y) + ' мм'), h('span', 'Привязано объектов'), h('b', String(used))) : null,
    sec(null,
      field('Название', textInput(a.name, (v) => set((x) => { x.name = v; }), { key: 'a.n' })),
      field('Отсчёт', selectInput([['top', 'от верха'], ['bottom', 'от низа']], a.ref, (v) => set((x) => { x.ref = v; }))),
      field('Отступ', numInput(a.offset, (v) => set((x) => { x.offset = v ?? 0; }), { key: 'a.o', unit: 'мм' })),
      field('Базовое стекло', selectInput(data.panels.map((p) => [p.id, p.name]), a.panel_id, (v) => set((x) => { x.panel_id = v; }), { empty: '— общий верх / пол —' })),
      h('span.hint', 'Фурнитура и отверстия могут ссылаться на ось («от оси») — так обеспечивается соосность.')),
    sec(null, h('div.row', h('button.btn.sm', { onclick: () => ctx.duplicateSel() }, 'Дублировать'), h('button.btn.sm.danger', { onclick: () => ctx.removeSel() }, 'Удалить'))));
}

// ------------------------------------------------------------------ доп. позиции
function extraProps(ctx, id) {
  const { data, change, lists } = ctx;
  const it = data.extra_items.find((x) => x.id === id);
  if (!it) return productProps(ctx);
  const set = (fn) => change((d) => { fn(d.extra_items.find((x) => x.id === id)); });
  return h('div.props', h('h3', 'Позиция спецификации'),
    sec(null,
      field('Фурнитура из базы', selectInput(lists.hardware.map((m) => [m.id, m.name]), it.model_id, (v) => set((x) => { x.model_id = v; x.profile_id = null; }), { empty: '—' })),
      field('или профиль', selectInput(lists.profiles.map((m) => [m.id, m.name]), it.profile_id, (v) => set((x) => { x.profile_id = v; x.model_id = null; }), { empty: '—' })),
      field('или произвольное название', textInput(it.name, (v) => set((x) => { x.name = v; }))),
      h('div.grid2',
        field('Количество', numInput(it.qty, (v) => set((x) => { x.qty = v; }), { key: 'x.q' })),
        field('Длина (формула)', textInput(it.length_formula, (v) => set((x) => { x.length_formula = v; }), { placeholder: 'H_door' }))),
      h('span.hint', 'Переменные: W, H (проём), W_door, H_door, W_fixed, H_fixed, H_max, W_total'),
      field('Примечание', textInput(it.note, (v) => set((x) => { x.note = v; })))),
    sec(null, h('div.row', h('button.btn.sm', { onclick: () => ctx.duplicateSel() }, 'Дублировать'), h('button.btn.sm.danger', { onclick: () => ctx.removeSel() }, 'Удалить'))));
}

export { EDGE_RU };
