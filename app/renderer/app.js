/* ARIA renderer. All numbers shown come from the engine (HTTP API on localhost). */
'use strict';

const API = (window.aria && window.aria.apiBase) || 'http://127.0.0.1:8765';
const TOKEN = (window.aria && window.aria.token) || '';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
const state = { country: '', units: 'metric', sessionId: null, project: null, tools: [], calcTool: 'concrete_volume', profiles: {} };

// ------------------------------------------------------------------ helpers
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
async function api(path, opts = {}) {
  const init = { method: opts.method || (opts.body !== undefined ? 'POST' : 'GET'), headers: { 'X-ARIA-Token': TOKEN } };
  if (opts.form) { init.body = opts.form; init.method = 'POST'; }
  else if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  const r = await fetch(API + path, init);
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  if (!r.ok) throw new Error((data && (data.error || data.detail)) || `HTTP ${r.status}`);
  return data;
}
function toast(msg, bad = false) {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'toast on' + (bad ? ' bad' : '');
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { t.className = 'toast'; }, bad ? 6000 : 3000);
}
function fmtNum(v, unit) {
  if (typeof v !== 'number') return esc(v);
  if ((unit === 'pcs' || unit === '' || unit === '%') && Number.isInteger(v)) return v.toLocaleString('en-US');
  return v.toLocaleString('en-US', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
}
function fmtIn(v) { return typeof v === 'number' ? v.toLocaleString('en-US', { maximumFractionDigits: 6 }) : esc(v); }

// ------------------------------------------------------------------ cards
function resultCard(res, opts = {}) {
  const div = document.createElement('div');
  div.className = 'rcard';
  div.dataset.testid = 'result-card';
  div.setAttribute('data-testid', 'result-card');
  div.dataset.tool = res.tool;
  const ins = (res.inputs || []).map((i) => `<tr><td>${esc(niceLabel(String(i.name)))}</td><td class="num">${fmtIn(i.value)}</td><td>${esc(i.unit)}</td></tr>`).join('');
  const outs = (res.outputs || []).map((o) => `<tr><td>${esc(o.name)}</td><td class="num" data-testid="out-value">${fmtNum(o.value, o.unit)}</td><td>${esc(o.unit)}</td></tr>`).join('');
  const conv = (res.conversions || []).length ? `<div class="sec-title">Unit conversions</div><ul>${res.conversions.map((c) => `<li>${esc(c)}</li>`).join('')}</ul>` : '';
  const notes = (res.notes || []).length ? `<div class="sec-title">Notes</div><ul class="small">${res.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : '';
  let lines = '';
  if (res.tool === 'cost_estimate' && res.values && res.values.lines) {
    lines = `<div class="sec-title">Estimate lines <span class="tag sample">SAMPLE prices</span></div><table data-testid="estimate-lines"><tr><th>Item</th><th>Qty</th><th>Unit</th><th>Unit price</th><th>Amount</th></tr>` +
      res.values.lines.map((l) => `<tr><td>${esc(l.desc)}${l.conversion ? `<div class="small muted">converted: ${esc(l.conversion)}</div>` : ''}</td><td class="num">${fmtNum(l.qty, l.unit)}</td><td>${esc(l.unit)}</td><td class="num">${l.unit_price.toLocaleString('en-US', { minimumFractionDigits: 2 })}</td><td class="num">${l.amount.toLocaleString('en-US', { minimumFractionDigits: 2 })}</td></tr>`).join('') + '</table>';
  }
  div.innerHTML = `<h4>${esc(res.title)}</h4>
    <div class="formula" data-testid="formula">${esc(res.formula)}</div>
    <div class="sec-title">Inputs</div><table>${ins}</table>
    ${lines}
    <div class="sec-title">Results</div><table class="outputs">${outs}</table>
    ${conv}
    <details><summary>Show working (${(res.steps || []).length} steps)</summary><ol>${(res.steps || []).map((s) => `<li>${esc(s)}</li>`).join('')}</ol></details>
    ${notes}
    <div class="rounding">Rounding: ${esc(res.rounding || '')}</div>
    <div class="actions"></div>`;
  const act = $('.actions', div);
  if (opts.add !== false) {
    const b = document.createElement('button');
    b.className = 'small'; b.textContent = '＋ Add to project'; b.setAttribute('data-testid', 'add-to-project');
    b.onclick = () => addToProject(res);
    act.appendChild(b);
  }
  return div;
}
function errorCard(msg) {
  const d = document.createElement('div');
  d.className = 'rcard err'; d.setAttribute('data-testid', 'error-card');
  d.textContent = msg;
  return d;
}
function citationCard(search) {
  const d = document.createElement('div');
  d.className = 'rcard cite'; d.setAttribute('data-testid', 'citation-card');
  if (!search.found) {
    d.innerHTML = `<h4>Library search — ${esc(search.country)}</h4><div data-testid="not-in-library">Not in my library for ${esc(search.country)}.</div><div class="small muted">${search.documents_in_library} document(s) indexed for ${esc(search.country)}. Add documents in Library.</div>`;
    return d;
  }
  d.innerHTML = `<h4>Library sources — ${esc(search.country)}</h4>` + search.hits.map((h) => {
    const snip = esc(h.snippet).replace(/\[/g, '<mark>').replace(/\]/g, '</mark>');
    return `<div class="cite-hit"><div class="src" data-testid="citation">${esc(h.citation || `${h.document}, page ${h.page}`)}${h.section ? '' : ' <span class="small muted">(section not sure — check the page)</span>'}</div><div class="snip">${snip}</div></div>`;
  }).join('');
  return d;
}
function fileCard(f) {
  const d = document.createElement('div');
  d.className = 'rcard file'; d.setAttribute('data-testid', 'file-card');
  d.innerHTML = `<h4>📄 Excel report ready</h4><div class="small" data-testid="file-path">${esc(f.path || f.file)}</div>
    <div class="small muted">Sheets: ${esc((f.sheets || ['Summary', 'Inputs', 'Calculations', 'Estimate', 'Notes & Disclaimer']).join(', '))}</div>
    <div class="actions"><button class="small primary" data-act="open">Open in Excel</button><button class="small" data-act="folder">Show in folder</button></div>`;
  const p = f.path || f.file;
  $('[data-act=open]', d).onclick = () => window.aria && window.aria.openPath(p);
  $('[data-act=folder]', d).onclick = () => window.aria && window.aria.showInFolder(p);
  return d;
}
function renderCards(cards, container) {
  for (const c of cards || []) {
    if (c.type === 'calc') container.appendChild(resultCard(c.result));
    else if (c.type === 'citations') container.appendChild(citationCard(c.search));
    else if (c.type === 'file') container.appendChild(fileCard(c));
    else if (c.type === 'error') container.appendChild(errorCard(c.message));
    else if (c.type && c.type.startsWith('house_') && window.houseCard) { const el = window.houseCard(c); if (el) container.appendChild(el); }
  }
}

// ------------------------------------------------------------------ chat
function addMsg(who, text) {
  const m = document.createElement('div');
  m.className = 'msg ' + (who === 'You' ? 'user' : 'aria');
  m.innerHTML = `<div class="who">${esc(who)}</div><div class="bubble"></div>`;
  $('.bubble', m).textContent = text;
  $('#chat-log').appendChild(m);
  $('#chat-log').scrollTop = 1e9;
  return m;
}
// Single entry point for a user message (Stage 2 voice will call this too).
async function sendChat(text) {
  text = (text || '').trim();
  if (!text) return;
  addMsg('You', text);
  const m = addMsg('ARIA', 'Thinking…');
  m.setAttribute('data-testid', 'aria-reply-pending');
  $('.bubble', m).classList.add('thinking');
  $('#chat-send').disabled = true;
  try {
    const out = await api('/chat', { body: { session_id: state.sessionId, message: text, country: state.country || null, units: state.units, project_id: state.project && state.project.id } });
    state.sessionId = out.session_id;
    const b = $('.bubble', m);
    b.classList.remove('thinking');
    b.textContent = out.reply;
    m.setAttribute('data-testid', 'aria-reply');
    renderCards(out.cards, b);
    for (const w of out.warnings || []) { const x = document.createElement('div'); x.className = 'warnline'; x.textContent = '⚠ ' + w; b.appendChild(x); }
    const tag = document.createElement('div'); tag.className = 'brain-tag'; tag.textContent = `brain: ${out.brain || 'none'}`; b.appendChild(tag);
    if (out.country && out.country !== state.country) setCountry(out.country, false);
  } catch (e) {
    $('.bubble', m).textContent = `ARIA could not answer: ${e.message}. The calculators still work.`;
    m.setAttribute('data-testid', 'aria-reply');
  } finally {
    $('#chat-send').disabled = false;
    $('#chat-log').scrollTop = 1e9;
  }
}
window.ariaSend = sendChat;

// ------------------------------------------------------------------ country / units / theme
function setCountry(c, sync = true) {
  state.country = c || '';
  $('#country').value = state.country;
  $('#side-country').textContent = state.country || 'not set';
  if (window.ariaHouse) window.ariaHouse.refreshExperience();
  if (sync) api('/chat/session', { body: { session_id: state.sessionId, country: state.country } }).then((s) => { state.sessionId = s.session_id; }).catch(() => {});
}
function setUnits(u, sync = true) {
  state.units = u;
  $$('.seg button').forEach((b) => b.classList.toggle('on', b.dataset.units === u));
  $('#side-units').textContent = u;
  if (sync) api('/chat/session', { body: { session_id: state.sessionId, units: u } }).then((s) => { state.sessionId = s.session_id; }).catch(() => {});
  renderCalcForm();
}
function setTheme(t) { document.documentElement.dataset.theme = t; }

async function refreshBrain() {
  try {
    const s = await api('/brain/status');
    const b = $('#brain-badge');
    b.textContent = 'Brain: ' + (s.active === 'none' ? 'none' : s.active);
    b.className = 'badge ' + (s.active === 'none' ? 'bad' : 'ok');
    const lines = [
      `<div>Active brain: <b data-testid="active-brain">${esc(s.active)}</b></div>`,
      `<div>Claude: ${s.claude.key_present ? '<span class="status-ok">API key set</span>' : '<span class="status-bad">no API key</span>'} (model ${esc(s.claude.model)})</div>`,
      `<div>Ollama: ${s.ollama.reachable ? '<span class="status-ok">running</span>' : '<span class="status-bad">not running / not installed</span>'} at ${esc(s.ollama.url)}; model ${esc(s.ollama.model)} ${s.ollama.model_installed ? '<span class="status-ok">installed</span>' : '<span class="status-bad">not installed</span>'}</div>`];
    if (s.active === 'none') lines.push('<div class="warnline">No AI brain. Add a Claude API key, or install Ollama and run: <b>ollama pull llama3.1</b>. Calculators still work.</div>');
    $('#brain-status').innerHTML = lines.join('');
  } catch (e) { /* engine not ready */ }
}

// ------------------------------------------------------------------ calculators
const LEN_BIG = { metric: 'm', imperial: 'ft' };
const LEN_SMALL = { metric: 'mm', imperial: 'in' };
const LEN_UNITS = ['m', 'mm', 'cm', 'ft', 'in'];
const AREA_UNITS = ['m2', 'ft2'];
const ELEMENT_DIMS = {
  slab: ['length', 'width', 'thickness'], footing: ['length', 'width', 'thickness'], column: ['length', 'width', 'height'],
  beam: ['length', 'width', 'depth'], wall: ['length', 'height', 'thickness'],
};
const SMALL_DIMS = new Set(['thickness', 'depth_small', 'pipe_outer_diameter', 'bedding_thickness', 'pavement_thickness', 'base_course_thickness']);
const DEFAULTS = { // example values (Greenfield Heights sample project)
  concrete_volume: { element: 'slab', length: 6, width: 4, thickness: 150, height: 3, depth: 0.5, qty: 1, waste_pct: 5 },
  formwork_area: { element: 'slab', length: 6, width: 4, thickness: 150, height: 3, depth: 0.5, qty: 1 },
  trench: { length: 50, width: 0.9, depth: 1.5, pipe_outer_diameter: 600, bedding_thickness: 0 },
  pavement: { material: 'concrete', length: 100, width: 6, pavement_thickness: 200, base_course_thickness: 150 },
  curb_and_gutter: { road_length: 100, sides: 2 },
  earthworks_prismoidal: { length: 40, area_start: 12.5, area_mid: 15, area_end: 9.5 },
  unit_convert: { value: 120, from: 'm3', to: 'yd3' },
};
const TAB_LABELS = { concrete_volume: 'Concrete', earthworks_average_end_area: 'Earthworks (AEA)', earthworks_prismoidal: 'Earthworks (prismoidal)', trench: 'Trench', pavement: 'Pavement', curb_and_gutter: 'Curb & gutter', rebar_weight: 'Rebar', formwork_area: 'Formwork', unit_convert: 'Units', cost_estimate: 'Estimate', read_dxf: 'DXF drawing' };

function unitSelect(name, def, list = LEN_UNITS) {
  return `<select name="${name}__unit" data-testid="u-${name}">${list.map((u) => `<option ${u === def ? 'selected' : ''}>${u}</option>`).join('')}</select>`;
}
function dimRow(name, label, def, unitDef, list) {
  return `<div class="frow"><label for="f-${name}">${esc(label)}</label><input id="f-${name}" name="${name}" type="number" step="any" value="${def == null ? '' : def}" data-testid="f-${name}">${unitSelect(name, unitDef, list)}</div>`;
}
function numRow(name, label, def, attrs = '') {
  return `<div class="frow nounit"><label for="f-${name}">${esc(label)}</label><input id="f-${name}" name="${name}" type="number" step="any" value="${def == null ? '' : def}" ${attrs} data-testid="f-${name}"></div>`;
}
function selRow(name, label, options, def) {
  return `<div class="frow nounit"><label for="f-${name}">${esc(label)}</label><select id="f-${name}" name="${name}" data-testid="f-${name}">${options.map((o) => `<option value="${esc(o[0] !== undefined && Array.isArray(o) ? o[0] : o)}" ${((Array.isArray(o) ? o[0] : o) == def) ? 'selected' : ''}>${esc(Array.isArray(o) ? o[1] : o)}</option>`).join('')}</select></div>`;
}
function niceLabel(k) { return k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()); }

function renderCalcTabs() {
  const names = [...state.tools.map((t) => t.name), 'read_dxf'];
  $('#calc-tabs').innerHTML = names.map((n) => `<button data-tool="${n}" class="${n === state.calcTool ? 'on' : ''}" data-testid="tab-${n}">${esc(TAB_LABELS[n] || n)}</button>`).join('');
  $$('#calc-tabs button').forEach((b) => { b.onclick = () => { state.calcTool = b.dataset.tool; renderCalcTabs(); renderCalcForm(); }; });
}

function renderCalcForm(keep = {}) {
  const f = $('#calc-form');
  if (!f) return;
  const t = state.calcTool;
  const u = state.units;
  const big = LEN_BIG[u], small = LEN_SMALL[u];
  const d = { ...(DEFAULTS[t] || {}), ...keep };
  const imperialDefaults = u === 'imperial';
  let h = `<h3>${esc(TAB_LABELS[t] || t)}</h3>`;
  const tool = state.tools.find((x) => x.name === t);
  if (tool) h += `<div class="help">${esc(tool.description)}</div>`;
  if (imperialDefaults && DEFAULTS[t]) h += '<div class="help">Imperial mode: enter feet and inches. Results are in imperial units.</div>';

  if (t === 'concrete_volume' || t === 'formwork_area') {
    const el = d.element || 'slab';
    const els = t === 'concrete_volume' ? ['slab', 'footing', 'column', 'beam', 'wall'] : ['slab', 'beam', 'column', 'wall', 'footing'];
    h += selRow('element', 'Element', els, el);
    for (const dim of ELEMENT_DIMS[el]) {
      const isSmall = dim === 'thickness' && el !== 'wall' ? true : (dim === 'thickness' && el === 'wall');
      const unitDef = isSmall ? small : big;
      let val = d[dim];
      if (dim === 'thickness' && el === 'footing' && keep.thickness === undefined) val = 400;
      if (dim === 'thickness' && el === 'wall' && keep.thickness === undefined) val = 200;
      if (el === 'column' && keep.length === undefined) { if (dim === 'length' || dim === 'width') val = 0.4; }
      if (el === 'footing' && keep.length === undefined && (dim === 'length' || dim === 'width')) val = 1.5;
      if (dim === 'depth') val = d.depth;
      h += dimRow(dim, niceLabel(dim), imperialDefaults ? '' : val, unitDef);
    }
    h += numRow('qty', 'Quantity (pcs)', d.qty || 1, 'min="1" step="1"');
    if (t === 'concrete_volume') h += numRow('waste_pct', 'Waste %', d.waste_pct == null ? 0 : d.waste_pct, 'min="0"');
    else h += `<div class="frow nounit"><label for="f-include_edges">Include edges / sides</label><input id="f-include_edges" name="include_edges" type="checkbox" checked data-testid="f-include_edges"></div>`;
  } else if (t === 'trench') {
    h += dimRow('length', 'Length', imperialDefaults ? '' : d.length, big) + dimRow('width', 'Width', imperialDefaults ? '' : d.width, big) + dimRow('depth', 'Depth', imperialDefaults ? '' : d.depth, big);
    h += dimRow('pipe_outer_diameter', 'Pipe outer diameter', imperialDefaults ? '' : d.pipe_outer_diameter, small) + dimRow('bedding_thickness', 'Bedding thickness', imperialDefaults ? 0 : d.bedding_thickness, small);
  } else if (t === 'pavement') {
    h += selRow('material', 'Material', ['concrete', 'asphalt'], d.material);
    h += dimRow('length', 'Length', imperialDefaults ? '' : d.length, big) + dimRow('width', 'Width', imperialDefaults ? '' : d.width, big);
    h += dimRow('pavement_thickness', 'Pavement thickness', imperialDefaults ? '' : d.pavement_thickness, small) + dimRow('base_course_thickness', 'Base course thickness', imperialDefaults ? '' : d.base_course_thickness, small);
  } else if (t === 'curb_and_gutter') {
    h += dimRow('road_length', 'Road length', imperialDefaults ? '' : d.road_length, big) + selRow('sides', 'Sides', [[2, 'both sides'], [1, 'one side']], d.sides);
  } else if (t === 'earthworks_prismoidal') {
    const au = u === 'metric' ? 'm2' : 'ft2';
    h += dimRow('length', 'Length', imperialDefaults ? '' : d.length, big);
    h += dimRow('area_start', 'Area at start', imperialDefaults ? '' : d.area_start, au, AREA_UNITS) + dimRow('area_mid', 'Area at mid-length', imperialDefaults ? '' : d.area_mid, au, AREA_UNITS) + dimRow('area_end', 'Area at end', imperialDefaults ? '' : d.area_end, au, AREA_UNITS);
  } else if (t === 'earthworks_average_end_area') {
    h += selRow('station_unit', 'Station unit', ['m', 'ft'], u === 'metric' ? 'm' : 'ft') + selRow('area_unit', 'Area unit', ['m2', 'ft2'], u === 'metric' ? 'm2' : 'ft2');
    h += `<table class="mini-table" id="sections" data-testid="sections"><tr><th>Station</th><th>Cut area</th><th>Fill area</th><th></th></tr></table>
      <div class="btns"><button type="button" id="sec-add">Add row</button><button type="button" id="sec-csv" data-testid="sec-csv">Load CSV…</button><button type="button" id="sec-sample" data-testid="sec-sample">Load sample sections</button></div>`;
  } else if (t === 'rebar_weight') {
    h += `<table class="mini-table" id="bars" data-testid="bars"><tr><th>Bar (mm, #, M)</th><th>Count</th><th>Length</th><th>Unit</th><th></th></tr></table><div class="btns"><button type="button" id="bar-add">Add bar</button></div>`;
  } else if (t === 'unit_convert') {
    const all = ['m', 'mm', 'cm', 'km', 'ft', 'in', 'yd', 'm2', 'ft2', 'yd2', 'ha', 'm3', 'ft3', 'yd3', 'l', 'kg', 't', 'lb', 'kg/m', 'lb/ft'];
    h += numRow('value', 'Value', d.value) + selRow('from', 'From', all, d.from) + selRow('to', 'To', all, d.to);
  } else if (t === 'cost_estimate') {
    h += `<div class="help">Country: <b>${esc(state.country || 'not set — choose a country at the top')}</b>. Prices are SAMPLE values unless you edited them.</div>`;
    const prof = state.profiles[state.country];
    h += numRow('contingency_pct', 'Contingency %', 10, 'min="0"');
    h += `<div class="frow nounit"><label for="f-tax_name">Tax name</label><input id="f-tax_name" name="tax_name" value="${esc(prof ? prof.tax.name : 'VAT')}" data-testid="f-tax_name"></div>`;
    h += numRow('tax_pct', 'Tax %', prof ? prof.tax.rate_pct : 0, 'min="0"');
    h += `<table class="mini-table" id="items" data-testid="items"><tr><th>Item</th><th>Qty</th><th>Unit</th><th>Unit price</th><th></th></tr></table>
      <div class="btns"><button type="button" id="item-add">Add item</button><button type="button" id="item-csv">Load items CSV…</button><button type="button" id="item-prices" data-testid="item-prices">Add item from price list</button></div>`;
  } else if (t === 'read_dxf') {
    h += `<div class="help">Reads lines, polylines, arcs, circles and points by layer. Reports total length per layer, closed areas (lots) and point lists.</div>
      <div class="btns"><button type="button" id="dxf-open" class="primary">Open DXF…</button><button type="button" id="dxf-sample" data-testid="dxf-sample">Use sample DXF (Greenfield)</button></div>`;
    f.innerHTML = h;
    $('#dxf-open').onclick = async () => { const p = window.aria && await window.aria.openFile([{ name: 'DXF', extensions: ['dxf'] }]); if (p) runDxf(p); };
    $('#dxf-sample').onclick = async () => { const s = await api('/dxf/sample', { body: {} }); runDxf(s.path); };
    return;
  }
  h += `<div class="btns"><button class="primary" type="submit" data-testid="calc-run">Calculate</button><button type="button" id="calc-clear">Clear result</button></div>`;
  f.innerHTML = h;
  const elSel = $('select[name=element]', f);
  if (elSel) elSel.onchange = () => renderCalcForm({ element: elSel.value });
  $('#calc-clear').onclick = () => { $('#calc-out').innerHTML = ''; };
  if (t === 'earthworks_average_end_area') setupSections();
  if (t === 'rebar_weight') setupBars();
  if (t === 'cost_estimate') setupItems();
}

function rowInput(v, type = 'number', cls = '') { return `<input type="${type}" step="any" value="${esc(v)}" class="${cls}">`; }
function delBtn() { return '<button type="button" class="small danger" title="Remove">✕</button>'; }
function bindDel(tr) { $('button.danger', tr).onclick = () => tr.remove(); }

function setupSections(rows) {
  const tb = $('#sections');
  const add = (r) => { const tr = document.createElement('tr'); tr.innerHTML = `<td>${rowInput(r[0])}</td><td>${rowInput(r[1])}</td><td>${rowInput(r[2])}</td><td>${delBtn()}</td>`; bindDel(tr); tb.appendChild(tr); };
  (rows || [[0, 12.5, 0], [20, 15, 2], [40, 9.5, 4], [60, 0, 6.5]]).forEach(add);
  $('#sec-add').onclick = () => add(['', '', '']);
  const load = async (path) => {
    const r = await api('/csv/cross-sections', { body: { path, units: state.units } });
    $$('#sections tr').slice(1).forEach((x) => x.remove());
    const v = r.values;
    const st = r.inputs[0].value.split(', ').map(Number);
    const cut = r.inputs[1].value.split(', ').map(Number);
    const fill = r.inputs[2].value.split(', ').map(Number);
    st.forEach((s, i) => add([s, cut[i], fill[i]]));
    showCalc(r);
    return v;
  };
  $('#sec-csv').onclick = async () => { const p = window.aria && await window.aria.openFile([{ name: 'CSV', extensions: ['csv'] }]); if (p) load(p).catch((e) => toast(e.message, true)); };
  $('#sec-sample').onclick = async () => {
    const r = await fetch(API + '/sample/cross_sections_sample.csv', { headers: { 'X-ARIA-Token': TOKEN } });
    const text = await r.text();
    const res = await api('/csv/cross-sections', { body: { text, units: state.units } }).catch((e) => { toast(e.message, true); });
    if (!res) return;
    $$('#sections tr').slice(1).forEach((x) => x.remove());
    text.trim().split(/\r?\n/).slice(1).forEach((ln) => { const c = ln.split(','); add([c[1], c[2], c[3]]); });
    showCalc(res);
  };
}
function setupBars() {
  const tb = $('#bars');
  const lu = state.units === 'metric' ? 'm' : 'ft';
  const add = (r) => { const tr = document.createElement('tr'); tr.innerHTML = `<td>${rowInput(r[0], 'text')}</td><td>${rowInput(r[1])}</td><td>${rowInput(r[2])}</td><td><select>${['m', 'ft', 'mm'].map((u) => `<option ${u === (r[3] || lu) ? 'selected' : ''}>${u}</option>`).join('')}</select></td><td>${delBtn()}</td>`; bindDel(tr); tb.appendChild(tr); };
  (state.units === 'metric' ? [['12', 50, 6], ['16', 30, 6]] : [['#4', 50, 20], ['#5', 30, 20]]).forEach(add);
  $('#bar-add').onclick = () => add(['', '', '']);
}
function setupItems() {
  const tb = $('#items');
  const add = (r) => { const tr = document.createElement('tr'); tr.innerHTML = `<td>${rowInput(r.desc, 'text')}</td><td>${rowInput(r.qty)}</td><td>${rowInput(r.unit, 'text')}</td><td>${rowInput(r.unit_price)}</td><td>${delBtn()}</td>`; tr.dataset.priceUnit = r.price_unit || ''; tr.dataset.code = r.price_code || ''; bindDel(tr); tb.appendChild(tr); };
  add({ desc: '', qty: '', unit: state.units === 'metric' ? 'm3' : 'yd3', unit_price: '' });
  $('#item-add').onclick = () => add({ desc: '', qty: '', unit: '', unit_price: '' });
  $('#item-csv').onclick = async () => {
    const p = window.aria && await window.aria.openFile([{ name: 'CSV', extensions: ['csv'] }]);
    if (!p) return;
    try {
      const items = await api('/csv/items', { body: { path: p } });
      const prices = state.country ? await api('/prices/' + state.country) : [];
      $$('#items tr').slice(1).forEach((x) => x.remove());
      for (const it of items) {
        const pr = prices.find((x) => x.item_code === it.price_code);
        add({ ...it, unit_price: it.unit_price != null ? it.unit_price : (pr ? pr.unit_price : ''), price_unit: pr ? pr.unit : '' });
      }
    } catch (e) { toast(e.message, true); }
  };
  $('#item-prices').onclick = async () => {
    if (!state.country) { toast('Choose a country first.', true); return; }
    const prices = await api('/prices/' + state.country);
    const pick = document.createElement('select');
    pick.innerHTML = '<option value="">— pick a price item —</option>' + prices.map((p) => `<option value="${esc(p.item_code)}">${esc(p.item_code)} · ${esc(p.description)} · ${p.unit_price} / ${esc(p.unit)}</option>`).join('');
    pick.setAttribute('data-testid', 'price-picker');
    pick.onchange = () => { const p = prices.find((x) => x.item_code === pick.value); if (p) add({ desc: p.description, qty: '', unit: p.unit, unit_price: p.unit_price, price_unit: p.unit, price_code: p.item_code }); pick.remove(); };
    $('#items').after(pick);
  };
}

function collectForm() {
  const t = state.calcTool;
  const f = $('#calc-form');
  const body = { units: state.units };
  for (const inp of $$('input[name], select[name]', f)) {
    const n = inp.name;
    if (n.endsWith('__unit')) continue;
    if (inp.type === 'checkbox') { body[n] = inp.checked; continue; }
    const unitSel = $(`select[name="${n}__unit"]`, f);
    if (unitSel) { if (inp.value !== '') body[n] = `${inp.value} ${unitSel.value}`; }
    else if (inp.value !== '') body[n] = inp.type === 'number' ? Number(inp.value) : inp.value;
  }
  if (t === 'unit_convert') { delete body.units; }
  if (t === 'curb_and_gutter') body.sides = Number(body.sides);
  if (t === 'earthworks_average_end_area') {
    const rows = $$('#sections tr').slice(1).map((tr) => $$('input', tr).map((i) => i.value));
    body.stations = rows.map((r) => Number(r[0]));
    body.cut_areas = rows.map((r) => Number(r[1] || 0));
    body.fill_areas = rows.map((r) => Number(r[2] || 0));
  }
  if (t === 'rebar_weight') {
    body.bars = $$('#bars tr').slice(1).map((tr) => {
      const [s, c, l] = $$('input', tr).map((i) => i.value.trim());
      const lu = $('select', tr).value;
      const bar = { count: Number(c) };
      bar['length_' + lu] = Number(l);
      const t = s.replace(/\s+/g, '');
      if (/^#\d+$/.test(t) || /^\d+M$/i.test(t)) bar.bar_size = t.toUpperCase();
      else bar.diameter_mm = Number(t.replace(/mm$/i, ''));
      return bar;
    });
  }
  if (t === 'cost_estimate') {
    body.country = state.country;
    body.items = $$('#items tr').slice(1).map((tr) => {
      const [desc, qty, unit, price] = $$('input', tr).map((i) => i.value.trim());
      const it = { desc, qty: qty === '' ? null : Number(qty), unit, unit_price: price === '' ? null : Number(price) };
      if (tr.dataset.priceUnit) it.price_unit = tr.dataset.priceUnit;
      if (tr.dataset.code) it.price_code = tr.dataset.code;
      return it;
    }).filter((it) => it.desc || it.qty !== null);
  }
  return body;
}
function showCalc(res) {
  const out = $('#calc-out');
  out.innerHTML = '';
  out.appendChild(resultCard(res));
}
async function runCalc(ev) {
  ev.preventDefault();
  const out = $('#calc-out');
  try {
    const res = await api('/calc/' + state.calcTool, { body: collectForm() });
    showCalc(res);
  } catch (e) {
    out.innerHTML = '';
    out.appendChild(errorCard(e.message));
  }
}
async function runDxf(path) {
  try { showCalc(await api('/dxf/read', { body: { path } })); } catch (e) { $('#calc-out').innerHTML = ''; $('#calc-out').appendChild(errorCard(e.message)); }
}

// ------------------------------------------------------------------ projects
async function addToProject(res) {
  if (!state.project) { toast('Open or create a project first (Projects page).', true); return; }
  try {
    state.project = await api(`/projects/${state.project.id}/results`, { body: res });
    toast(`Added to project "${state.project.name}".`);
    if ($('#page-projects').classList.contains('on')) renderProject();
  } catch (e) { toast(e.message, true); }
}
async function loadProjects() {
  const list = await api('/projects');
  $('#project-list').innerHTML = list.length ? `<div class="plist">${list.map((p) => `<div class="pitem ${state.project && state.project.id === p.id ? 'current' : ''}" data-testid="project-item"><div><b>${esc(p.name)}</b><div class="small muted">${esc(p.country)} · ${esc(p.units)} · updated ${esc(p.updated.replace('T', ' '))}</div></div><div><button class="small primary" data-open="${p.id}" data-testid="project-open">Open</button> <button class="small danger" data-del="${p.id}" title="Delete project">Delete</button></div></div>`).join('')}</div>` : '<p class="muted">No projects yet.</p>';
  $$('[data-open]').forEach((b) => { b.onclick = () => openProject(b.dataset.open); });
  $$('[data-del]').forEach((b) => {
    b.onclick = async () => {
      if (b.dataset.confirm !== '1') { b.dataset.confirm = '1'; b.textContent = 'Click again to delete'; return; }
      await api('/projects/' + b.dataset.del, { method: 'DELETE' });
      if (state.project && state.project.id === b.dataset.del) { state.project = null; $('#project-pill').textContent = 'No project'; $('#project-detail').innerHTML = '<p class="muted">Project deleted.</p>'; }
      loadProjects();
    };
  });
}
async function openProject(id) {
  state.project = await api('/projects/' + id);
  $('#project-pill').textContent = '📁 ' + state.project.name;
  setCountry(state.project.country);
  setUnits(state.project.units);
  api('/chat/session', { body: { session_id: state.sessionId, project_name: state.project.name } }).then((s) => { state.sessionId = s.session_id; }).catch(() => {});
  renderProject();
  loadProjects();
}
async function renderProject() {
  const p = state.project;
  const det = $('#project-detail');
  if (!p) return;
  const prof = state.profiles[p.country] || { tax: { name: 'Tax', rate_pct: 0 } };
  const est = p.data.estimate || {};
  const results = p.data.results || [];
  det.innerHTML = `<h3 data-testid="project-title">${esc(p.name)}</h3>
    <div class="row-form"><label class="field-inline">Country <select id="pd-country">${['PH', 'AU', 'CA', 'US', 'AE', 'IT'].map((c) => `<option ${c === p.country ? 'selected' : ''}>${c}</option>`).join('')}</select></label>
    <label class="field-inline">Units <select id="pd-units">${['metric', 'imperial'].map((u) => `<option ${u === p.units ? 'selected' : ''}>${u}</option>`).join('')}</select></label>
    <button id="pd-save" class="small">Save</button></div>
    <div class="sec-title">Calculations in this project (${results.length})</div>
    <div class="plist" data-testid="project-results">${results.map((r) => `<div class="pitem"><div><b>${esc(r.title)}</b><div class="small muted">${esc((r.outputs || []).slice(0, 4).map((o) => `${o.name} = ${typeof o.value === 'number' ? fmtNum(o.value, o.unit) : o.value} ${o.unit}`).join(' · '))}</div></div><button class="small danger" data-rm="${esc(r.id)}">Remove</button></div>`).join('') || '<p class="muted">Nothing yet. Use “＋ Add to project” on any result.</p>'}</div>
    <h4>Estimate</h4>
    <div class="row-form">
      <label class="field-inline">Contingency % <input id="pe-cont" type="number" step="any" value="${est.contingency_pct != null ? est.contingency_pct : 10}" style="width:80px" data-testid="pe-cont"></label>
      <label class="field-inline">Tax <input id="pe-taxname" value="${esc(est.tax_name || prof.tax.name)}" style="width:90px"></label>
      <label class="field-inline">% <input id="pe-tax" type="number" step="any" value="${est.tax_pct != null ? est.tax_pct : prof.tax.rate_pct}" style="width:70px" data-testid="pe-tax"></label>
      <button id="pe-run" class="primary" data-testid="pe-run">Make estimate</button>
      <button id="pe-export" data-testid="pe-export">Export Excel</button>
    </div>
    <div id="pe-out" data-testid="project-estimate"></div>`;
  $('#pd-save').onclick = async () => { state.project = await api('/projects/' + p.id, { method: 'PUT', body: { country: $('#pd-country').value, units: $('#pd-units').value } }); setCountry(state.project.country); setUnits(state.project.units); renderProject(); loadProjects(); toast('Project saved.'); };
  $$('[data-rm]').forEach((b) => { b.onclick = async () => { state.project = await api(`/projects/${p.id}/results/${b.dataset.rm}`, { method: 'DELETE' }); renderProject(); }; });
  const estBody = () => ({ contingency_pct: Number($('#pe-cont').value), tax_pct: Number($('#pe-tax').value), tax_name: $('#pe-taxname').value });
  $('#pe-run').onclick = async () => {
    const out = $('#pe-out');
    out.innerHTML = '';
    try { const r = await api(`/projects/${p.id}/estimate`, { body: estBody() }); out.appendChild(resultCard(r, { add: false })); state.project = await api('/projects/' + p.id); } catch (e) { out.appendChild(errorCard(e.message)); }
  };
  $('#pe-export').onclick = async () => {
    const out = $('#pe-out');
    try { const r = await api(`/projects/${p.id}/export`, { body: estBody() }); out.prepend(fileCard({ path: r.file })); toast('Excel report saved.'); } catch (e) { out.prepend(errorCard(e.message)); }
  };
  if (est.last) $('#pe-out').appendChild(resultCard(est.last, { add: false }));
}

// ------------------------------------------------------------------ prices
async function loadPrices() {
  const c = $('#price-country').value;
  const rows = await api('/prices/' + c);
  const t = $('#price-table');
  t.innerHTML = '<tr><th>Code</th><th>Description</th><th>Unit</th><th>Unit price</th><th>Currency</th><th>Note</th><th></th></tr>' + rows.map((r) => priceRow(r)).join('');
  bindPriceRows();
}
function priceRow(r, isNew = false) {
  return `<tr data-code="${esc(r.item_code)}" data-testid="price-row"><td>${isNew ? '<input class="p-code" placeholder="CODE-01">' : esc(r.item_code)}</td><td><input class="p-desc" value="${esc(r.description)}"></td><td><input class="p-unit" value="${esc(r.unit)}" style="width:70px"></td><td><input class="p-price" type="number" step="any" value="${r.unit_price}" style="width:110px" data-testid="price-input"></td><td>${esc(r.currency || '')}</td><td class="small muted">${esc(r.note || '')}</td><td><button class="small primary p-save" data-testid="price-save">Save</button> <button class="small danger p-del">✕</button></td></tr>`;
}
function bindPriceRows() {
  const c = $('#price-country').value;
  $$('#price-table tr[data-code]').forEach((tr) => {
    $('.p-save', tr).onclick = async () => {
      const code = tr.dataset.code || ($('.p-code', tr) && $('.p-code', tr).value);
      try {
        await api('/prices/' + c, { method: 'PUT', body: { item_code: code, description: $('.p-desc', tr).value, unit: $('.p-unit', tr).value, unit_price: $('.p-price', tr).value } });
        toast('Price saved.'); loadPrices();
      } catch (e) { toast(e.message, true); }
    };
    $('.p-del', tr).onclick = async () => { if (tr.dataset.code) await api(`/prices/${c}/${encodeURIComponent(tr.dataset.code)}`, { method: 'DELETE' }); tr.remove(); };
  });
}

// ------------------------------------------------------------------ library
async function loadLibrary() {
  const docs = await api('/kb/documents');
  const by = {};
  docs.forEach((d) => { (by[d.country] = by[d.country] || []).push(d); });
  $('#lib-docs').innerHTML = ['PH', 'AU', 'CA', 'US', 'AE', 'IT'].map((c) => `<div class="pitem" data-testid="lib-country-${c}"><div><b>${c}</b> — ${(by[c] || []).length} document(s)<div class="small muted">${(by[c] || []).map((d) => `${esc(d.name)} (${d.pages} pages)`).join('<br>') || 'none — answers will say “Not in my library for ' + c + '”.'}</div></div></div>`).join('');
  const src = await api('/kb/sources');
  $('#lib-sources').innerHTML = '<table class="grid"><tr><th>Country</th><th>Document</th><th>Free?</th><th>Status</th></tr>' + (src.sources || []).map((s) => {
    const st = s.status || '';
    const cls = st === 'downloaded' ? 'status-ok' : (st.includes('failed') || st.includes('manual')) ? 'status-bad' : 'status-info';
    const link = s.page_url || s.url;
    return `<tr><td>${esc(s.country)}</td><td>${esc(s.name)}${link ? `<div class="small"><a href="#" data-url="${esc(link)}">${esc(link)}</a></div>` : ''}</td><td>${esc(s.free)}</td><td class="${cls}">${esc(st)}</td></tr>`;
  }).join('') + '</table>';
  $$('#lib-sources a[data-url]').forEach((a) => { a.onclick = (e) => { e.preventDefault(); window.aria && window.aria.openExternal(a.dataset.url); }; });
}

// ------------------------------------------------------------------ settings
async function loadSettings() {
  const s = await api('/settings');
  $('#def-country').value = s.default_country || '';
  $('#def-units').value = s.default_units || 'metric';
  $('#def-theme').value = s.theme || 'light';
  $('#brain-pref').value = s.brain || 'auto';
  $('#api-key').placeholder = s.api_key_present ? 'key is set (hidden) — type a new one to replace' : 'sk-ant-…';
  return s;
}

// ------------------------------------------------------------------ wiring
function bind() {
  $$('.nav').forEach((b) => {
    b.onclick = () => {
      $$('.nav').forEach((x) => x.classList.toggle('on', x === b));
      $$('.page').forEach((p) => p.classList.toggle('on', p.id === 'page-' + b.dataset.page));
      const pg = b.dataset.page;
      if (pg === 'projects') { loadProjects(); renderProject(); }
      if (pg === 'prices') { $('#price-country').value = state.country || $('#price-country').value; loadPrices(); }
      if (pg === 'library') { $('#lib-country').value = state.country || $('#lib-country').value; loadLibrary(); }
      if (pg === 'settings') { loadSettings(); refreshBrain(); }
      if (pg === 'calc') renderCalcForm();
      if (pg === 'house' && window.ariaHouse) window.ariaHouse.renderHouseForm();
      if (pg === 'settings' && window.ariaHouse) { window.ariaHouse.loadLibraryCounts(); window.ariaHouse.loadLessons(); }
    };
  });
  $('#chat-send').onclick = () => { const v = $('#chat-input').value; $('#chat-input').value = ''; sendChat(v); };
  $('#chat-input').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('#chat-send').click(); } });
  $$('.chip').forEach((c) => { c.onclick = () => sendChat(c.dataset.ex); });
  $('#chat-new').onclick = () => { state.sessionId = null; $$('#chat-log .msg').slice(1).forEach((m) => m.remove()); setCountry(state.country); setUnits(state.units); };
  $('#chat-export').onclick = async () => {
    try { const r = await api('/chat/export', { body: { session_id: state.sessionId, title: state.project ? state.project.name : null } }); const m = addMsg('ARIA', 'Excel report saved.'); $('.bubble', m).appendChild(fileCard({ path: r.file, sheets: r.sheets })); } catch (e) { toast(e.message, true); }
  };
  $('#country').onchange = () => { setCountry($('#country').value); if (state.calcTool === 'cost_estimate') renderCalcForm(); };
  $$('.seg button').forEach((b) => { b.onclick = () => { state.unitsChosen = true; setUnits(b.dataset.units); if ($('#page-house').classList.contains('on') && window.ariaHouse) window.ariaHouse.renderHouseForm(); }; });
  $('#theme-btn').onclick = () => { const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; setTheme(t); api('/settings', { method: 'PUT', body: { theme: t } }).catch(() => {}); };
  $('#calc-form').addEventListener('submit', runCalc);
  $('#new-project').onsubmit = async (e) => {
    e.preventDefault();
    try {
      const p = await api('/projects', { body: { name: $('#np-name').value, country: $('#np-country').value, units: $('#np-units').value } });
      $('#np-name').value = '';
      await openProject(p.id);
      toast(`Project "${p.name}" created. It is now the current project.`);
    } catch (err) { toast(err.message, true); }
  };
  $('#price-country').onchange = loadPrices;
  $('#price-add').onclick = () => { $('#price-table').insertAdjacentHTML('beforeend', priceRow({ item_code: '', description: '', unit: 'm3', unit_price: 0, currency: (state.profiles[$('#price-country').value] || {}).currency }, true)); bindPriceRows(); };
  $('#price-reset').onclick = async () => {
    const b = $('#price-reset');
    if (b.dataset.confirm !== '1') { b.dataset.confirm = '1'; b.textContent = 'Click again to reset ALL prices'; return; }
    b.dataset.confirm = ''; b.textContent = 'Reset all to sample prices';
    await api('/prices/reset', { body: {} }); toast('Prices reset to the sample list.'); loadPrices();
  };
  $('#lib-add').onclick = async () => {
    const p = window.aria && await window.aria.openFile([{ name: 'Documents', extensions: ['pdf', 'txt', 'md'] }]);
    if (!p) return;
    const fd = new FormData(); fd.append('country', $('#lib-country').value); fd.append('path', p);
    toast('Indexing document… large PDFs can take a minute.');
    try { const d = await api('/kb/add', { form: fd }); toast(`Added: ${d.name} (${d.pages} pages)`); loadLibrary(); } catch (e) { toast(e.message, true); }
  };
  $('#lib-import').onclick = async () => {
    const p = window.aria && await window.aria.openFolder();
    if (!p) return;
    toast('Importing documents… this can take several minutes for large PDFs.');
    try { const r = await api('/kb/import-folder', { body: { path: p } }); toast(`Added ${r.added} document(s).`); loadLibrary(); } catch (e) { toast(e.message, true); }
  };
  $('#lib-search').onsubmit = async (e) => {
    e.preventDefault();
    const box = $('#lib-results');
    box.innerHTML = '';
    try { box.appendChild(citationCard(await api(`/kb/search?country=${$('#lib-country').value}&q=${encodeURIComponent($('#lib-q').value)}`))); } catch (err) { box.appendChild(errorCard(err.message)); }
  };
  $('#api-key-save').onclick = async () => {
    const k = $('#api-key').value.trim();
    if (!k) { toast('Paste a key first.', true); return; }
    await api('/settings', { method: 'PUT', body: { api_key: k } });
    $('#api-key').value = ''; toast('API key saved.'); loadSettings(); refreshBrain();
  };
  $('#brain-pref').onchange = async () => { await api('/settings', { method: 'PUT', body: { brain: $('#brain-pref').value } }); refreshBrain(); };
  $('#settings-save').onclick = async () => {
    try {
      const s = await api('/settings', { method: 'PUT', body: { default_country: $('#def-country').value, default_units: $('#def-units').value, theme: $('#def-theme').value } });
      setTheme(s.theme); toast('Settings saved.');
    } catch (e) { toast(e.message, true); }
  };
  $('#disclaimer-ok').onclick = () => { $('#disclaimer-modal').classList.add('hidden'); $('#chat-input').focus(); if (window.ariaHouse) window.ariaHouse.firstRunCheck(); };

}

function engineStatusText(s) {
  if (s.state === 'ready') return 'Engine ready.';
  if (s.state === 'failed') {
    return 'The ARIA engine did not start after 3 tries. Click "Try again". If it still fails, restart the PC or '
      + 'allow ARIA in your antivirus program. Details: engine.log in the ARIA user folder.';
  }
  let t = 'Starting ARIA engine…';
  if (s.firstStart) t += ' The first start after installing can take a few minutes while Windows checks the new program.';
  if (s.attempt > 1) t += ` Trying again (attempt ${s.attempt} of ${s.max}).`;
  if (s.seconds >= 5) t += ` ${s.seconds} s`;
  return t;
}

// Waits until the main process reports the engine ready. The main process waits, retries and reports progress.
function waitForEngine() {
  const bridge = window.aria;
  if (!bridge || !bridge.engineStatus) {  // no desktop shell (plain browser): ask the engine directly
    return (async () => {
      for (let i = 0; i < 360; i++) {
        try { const h = await api('/health'); if (h.ok) return h; } catch (e) { /* not yet */ }
        await new Promise((r) => setTimeout(r, 500));
      }
      throw new Error('engine did not start');
    })();
  }
  return new Promise((resolve) => {
    let done = false;
    const show = (s) => {
      if (done || !s) return;
      $('#engine-status').textContent = engineStatusText(s);
      $('#engine-retry').classList.toggle('hidden', s.state !== 'failed');
      if (s.state === 'ready') { done = true; resolve(s); }
    };
    bridge.onEngineStatus(show);
    bridge.engineStatus().then(show);
    $('#engine-retry').onclick = () => {
      $('#engine-retry').classList.add('hidden');
      $('#engine-status').textContent = 'Starting ARIA engine…';
      bridge.engineRetry();
    };
  });
}

async function init() {
  bind();
  try {
    await waitForEngine();
    $('#engine-status').textContent = 'Engine ready.';
    $('#disclaimer-ok').disabled = false;
  } catch (e) {
    $('#engine-status').textContent = 'The calculation engine did not start. See engine.log in the ARIA user folder.';
    return;
  }
  const [s, tools, profs] = await Promise.all([loadSettings(), api('/tools'), api('/countries')]);
  state.tools = tools;
  profs.forEach((p) => { state.profiles[p.code] = p; });
  setTheme(s.theme || 'light');
  setCountry(state.country || s.default_country || '', false); // keep a country the user picked while ARIA was starting
  setUnits(s.default_units || 'metric', false);
  renderCalcTabs();
  renderCalcForm();
  refreshBrain();
  setInterval(refreshBrain, 30000);
  if (window.ariaHouse) window.ariaHouse.refreshExperience();
  if (window.aria && window.aria.appInfo) {
    const info = await window.aria.appInfo();
    $('#app-info').textContent = `ARIA ${info.version}${info.packaged ? '' : ' (development)'} · data folder: ${info.userData}`;
  }
}
init();
