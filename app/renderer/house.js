/* ARIA renderer — House estimate (Stage 1 Final): form, editable assumptions, estimate view, chat cards,
   experience level, library import and lessons. All numbers shown come from the engine. */
'use strict';

const HOUSE = { facts: null, overrides: {}, assume: null, est: null, lessonDraft: {} };
const SRC_LABEL = { typical: 'TYPICAL — confirm with your engineer', given: 'given', edited: 'edited', lesson: 'lesson' };
const MONEY = (v) => (typeof v === 'number' ? v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : esc(v));
const QTY = (v) => (typeof v === 'number' ? v.toLocaleString('en-US', { maximumFractionDigits: 3 }) : esc(v));

// ------------------------------------------------------------------ form
function houseFormFacts() {
  const f = $('#house-form');
  const v = (n) => { const el = $(`[name=${n}]`, f); return el ? el.value.trim() : ''; };
  const lu = state.units === 'imperial' ? 'ft' : 'm';
  const facts = { country: v('country'), storeys: Number(v('storeys')), finish: v('finish'), furnished: v('furnished'),
    kitchen: v('kitchen'), roof_type: v('roof_type') };
  if (v('length')) facts.length = `${v('length')} ${lu}`;
  if (v('width')) facts.width = `${v('width')} ${lu}`;
  if (v('height')) facts.height = `${v('height')} ${lu}`;
  if (v('bedrooms') !== '') facts.bedrooms = Number(v('bedrooms'));
  if (v('toilets') !== '') facts.toilets = Number(v('toilets'));
  if (v('slope_deg') !== '') facts.slope_deg = Number(v('slope_deg'));
  if (v('overhang') !== '') facts.overhang = `${v('overhang')} ${lu}`;
  if (v('sewer') !== '') facts.sewer_available = v('sewer') === 'yes';
  if (v('foundation')) facts.foundation = v('foundation');
  if (v('system')) facts.system = v('system');
  if (state.unitsChosen) facts.units = state.units;
  Object.keys(facts).forEach((k) => { if (facts[k] === '' || Number.isNaN(facts[k])) delete facts[k]; });
  return facts;
}

async function renderHouseForm() {
  const box = $('#house-form');
  const cc = state.country || 'PH';
  let pb = null;
  try { pb = await api('/house/playbook/' + cc); } catch (e) { /* engine not ready */ }
  const lu = state.units === 'imperial' ? 'ft' : 'm';
  const sel = (n, label, opts, def) => `<div class="frow nounit"><label for="h-${n}">${esc(label)}</label><select id="h-${n}" name="${n}" data-testid="h-${n}">${opts.map((o) => `<option value="${esc(o[0])}" ${o[0] === def ? 'selected' : ''}>${esc(o[1])}</option>`).join('')}</select></div>`;
  const num = (n, label, unit, def = '', attrs = '') => `<div class="frow"><label for="h-${n}">${esc(label)}</label><input id="h-${n}" name="${n}" type="number" step="any" value="${def}" ${attrs} data-testid="h-${n}"><span class="unit">${esc(unit)}</span></div>`;
  const systems = pb ? Object.entries(pb.systems).map(([k, v]) => [k, v]) : [];
  box.innerHTML = `<h3>House estimate</h3>
    <div class="help">Enter the facts you know. ARIA fills the rest with typical values for the country and shows them before pricing.</div>
    ${sel('country', 'Country', [['PH', 'PH · Philippines'], ['AU', 'AU · Australia'], ['CA', 'CA · Canada'], ['US', 'US · United States'], ['AE', 'AE · UAE'], ['IT', 'IT · Italy']], cc)}
    ${sel('storeys', 'Building type', [['1', 'Bungalow (1 storey)'], ['2', 'Two-storey house']], '1')}
    ${num('length', 'Floor length', lu, '', 'min="0"')}${num('width', 'Floor width', lu, '', 'min="0"')}
    ${num('height', 'Floor-to-ceiling height', lu, '', 'placeholder="typical"')}
    ${num('bedrooms', 'Bedrooms', 'pcs', '', 'placeholder="typical" min="0" step="1"')}${num('toilets', 'Toilet and baths', 'pcs', '', 'placeholder="typical" min="0" step="1"')}
    ${sel('kitchen', 'Kitchen', [['', 'typical'], ['open', 'open'], ['closed', 'closed']], '')}
    ${sel('roof_type', 'Roof type', [['', `typical (${pb ? pb.defaults.roof.type : 'gable'})`], ['gable', 'gable'], ['hip', 'hip'], ['flat', 'flat']], '')}
    ${num('slope_deg', 'Roof slope', 'deg', '', 'placeholder="typical"')}${num('overhang', 'Roof overhang', lu, '', 'placeholder="typical"')}
    ${sel('finish', 'Finish level', [['economy', 'economy'], ['standard', 'standard'], ['premium', 'premium']], 'standard')}
    <div class="small muted" id="h-finish-help" data-testid="finish-help"></div>
    ${sel('furnished', 'Furnished', [['none', 'none'], ['basic', 'basic'], ['full', 'full']], 'none')}
    ${sel('sewer', 'Sewer available', [['', `typical (${pb && pb.defaults.sewer_available ? 'yes' : 'no'})`], ['yes', 'yes'], ['no', 'no (septic tank)']], '')}
    ${pb && pb.defaults.foundation ? sel('foundation', 'Foundation', [['', `typical (${pb.defaults.foundation})`], ['slab', 'slab on grade'], ['crawlspace', 'crawlspace'], ['basement', 'full basement']], '') : ''}
    ${systems.length > 1 ? sel('system', 'Construction system', [['', 'typical for the country'], ...systems], '') : ''}
    <div class="btns"><button class="primary" type="submit" data-testid="house-assume">Make assumptions</button></div>
    <div class="small muted">System: ${esc(pb ? pb.systems[pb.default_system] : '')}. Prices: SAMPLE — not market rates.</div>`;
  const help = () => { const t = pb && pb.tiers[$('#h-finish').value]; $('#h-finish-help').textContent = t ? t.includes.join(' · ') : ''; };
  $('#h-finish').onchange = help;
  help();
  $('#h-country').onchange = () => { setCountry($('#h-country').value); renderHouseForm(); };
}

async function houseAssume(ev) {
  if (ev) ev.preventDefault();
  HOUSE.facts = houseFormFacts();
  HOUSE.overrides = {};
  await refreshAssumptions();
}

async function refreshAssumptions() {
  const out = $('#house-out');
  try {
    HOUSE.assume = await api('/house/assume', { body: { facts: HOUSE.facts, overrides: HOUSE.overrides } });
    HOUSE.est = null;
    out.innerHTML = '';
    out.appendChild(assumptionsCard(HOUSE.assume, { editable: true }));
  } catch (e) { out.innerHTML = ''; out.appendChild(errorCard(e.message)); }
}

// ------------------------------------------------------------------ assumptions card (editable)
function assumptionsCard(res, opts = {}) {
  const d = document.createElement('div');
  d.className = 'rcard house';
  d.setAttribute('data-testid', 'house-assumptions');
  const a = res.assumptions;
  const exp = res.experience || {};
  const groups = {};
  (res.entries || []).forEach((e) => { (groups[e.group] = groups[e.group] || []).push(e); });
  const valTxt = (v) => (Array.isArray(v) ? v.join(' × ') : v);
  const rows = Object.entries(groups).map(([g, es]) => `<tr class="grp"><th colspan="5">${esc(g)}</th></tr>` + es.map((e) => {
    const editable = opts.editable && !['country', 'units'].includes(e.path);
    const isList = Array.isArray(e.value);
    const isBool = typeof e.value === 'boolean';
    let input = esc(valTxt(e.value));
    if (editable) {
      if (isBool) input = `<select data-path="${esc(e.path)}" data-kind="bool"><option value="true" ${e.value ? 'selected' : ''}>yes</option><option value="false" ${!e.value ? 'selected' : ''}>no</option></select>`;
      else if (typeof e.value === 'number') input = `<input data-path="${esc(e.path)}" data-kind="num" type="number" step="any" value="${e.value}" data-testid="as-${esc(e.path)}">`;
      else if (isList) input = `<input data-path="${esc(e.path)}" data-kind="list" value="${esc(e.value.join(' x '))}">`;
      else input = `<input data-path="${esc(e.path)}" data-kind="text" value="${esc(e.value)}">`;
    }
    const lessonBtn = editable && typeof e.value === 'number' ? `<button type="button" class="small" data-lesson="${esc(e.path)}" title="Save the edited value as a lesson for next time">Save as lesson</button>` : '';
    return `<tr data-row="${esc(e.path)}"><td>${esc(e.label)}</td><td class="num">${input}</td><td>${esc(e.unit)}</td><td><span class="src src-${esc(e.source)}">${esc(SRC_LABEL[e.source] || e.source)}</span></td><td class="small muted">${esc(e.note || '')} ${lessonBtn}</td></tr>`;
  }).join('')).join('');
  d.innerHTML = `<h4>Assumptions — ${esc(a.country)} · ${a.storeys === 1 ? 'bungalow' : 'two-storey house'} · ${esc(a.finish)} finish</h4>
    <div class="exp-line" data-testid="experience-line">${esc(exp.text || '')}</div>
    ${exp.warning ? `<div class="warnline" data-testid="experience-warning">⚠ ${esc(exp.warning)}</div>` : ''}
    <div class="warn-box small">Every value marked TYPICAL is an assumption — confirm with your engineer. Member sizes are typical, not designed. Pricing runs only after you click “Use these assumptions”.</div>
    ${(res.defaults_used || []).length ? `<div class="sec-title">What ARIA assumed</div><ul class="small">${res.defaults_used.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
    ${(res.conversions || []).length ? `<div class="sec-title">Unit conversions</div><ul class="small">${res.conversions.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
    ${(res.lessons_applied || []).map((x) => `<div class="lesson-line">${esc(x.text)}</div>`).join('')}
    <div class="table-wrap"><table class="grid assume" data-testid="assumption-table">${rows}</table></div>
    <div class="actions"></div>`;
  const act = $('.actions', d);
  if (opts.editable) {
    const upd = document.createElement('button');
    upd.className = 'small'; upd.textContent = 'Update assumptions'; upd.setAttribute('data-testid', 'house-update');
    upd.onclick = () => { collectEdits(d); refreshAssumptions(); };
    act.appendChild(upd);
  }
  const go = document.createElement('button');
  go.className = 'primary'; go.textContent = 'Use these assumptions'; go.setAttribute('data-testid', 'house-confirm');
  go.onclick = async () => {
    if (opts.editable) { collectEdits(d); await houseEstimate(); return; }
    if (opts.onConfirm) opts.onConfirm(go);
  };
  act.appendChild(go);
  if (opts.chat) {
    const ed = document.createElement('button');
    ed.className = 'small'; ed.textContent = 'Edit in House estimate page'; ed.setAttribute('data-testid', 'house-edit-page');
    ed.onclick = () => openHouseWith(opts.chat.facts, opts.chat.overrides);
    act.appendChild(ed);
  }
  $$('[data-lesson]', d).forEach((b) => { b.onclick = () => lessonPrompt(b, b.dataset.lesson, res.assumptions); });
  return d;
}

function collectEdits(card) {
  $$('[data-path]', card).forEach((inp) => {
    const p = inp.dataset.path;
    const entry = (HOUSE.assume.entries || []).find((e) => e.path === p);
    let v = inp.value;
    if (inp.dataset.kind === 'num') { if (v === '') return; v = Number(v); }
    if (inp.dataset.kind === 'bool') v = v === 'true';
    if (inp.dataset.kind === 'list') v = v.split(/\s*[x×,]\s*/).map(Number);
    const old = entry ? entry.value : undefined;
    if (JSON.stringify(old) !== JSON.stringify(v)) HOUSE.overrides[p] = v;
  });
}

function lessonPrompt(btn, path, a) {
  const row = btn.closest('tr');
  const inp = $('[data-path]', row);
  if ($('.lesson-form', row)) return;
  const f = document.createElement('div');
  f.className = 'lesson-form';
  f.innerHTML = `<input placeholder="Why is this value right? (reason)" data-testid="lesson-reason"><button type="button" class="small primary" data-testid="lesson-save">Save lesson</button>`;
  btn.after(f);
  $('button', f).onclick = async () => {
    const reason = $('input', f).value.trim();
    if (!reason) { toast('Please write the reason.', true); return; }
    try {
      await api('/lessons', { body: { kind: 'assumption', country: a.country, building_type: a.building_type, path, value: Number(inp.value), reason } });
      HOUSE.overrides[path] = Number(inp.value);
      toast('Lesson saved. ARIA will use it next time for ' + a.country + '.');
      f.remove();
      loadLessons();
    } catch (e) { toast(e.message, true); }
  };
}

// ------------------------------------------------------------------ estimate
async function houseEstimate() {
  const out = $('#house-out');
  try {
    HOUSE.est = await api('/house/estimate', { body: { facts: HOUSE.facts, overrides: HOUSE.overrides } });
    out.innerHTML = '';
    out.appendChild(estimateCard(HOUSE.est, { body: { facts: HOUSE.facts, overrides: HOUSE.overrides } }));
  } catch (e) { out.prepend(errorCard(e.message)); }
}

function estimateCard(r, opts = {}) {
  const d = document.createElement('div');
  d.className = 'rcard house';
  d.setAttribute('data-testid', 'house-estimate');
  const v = r.values; const cur = r.currency;
  const au = r.units === 'metric' ? 'm2' : 'ft2';
  const fa = v.floor_area_m2 != null ? v.floor_area_m2 : v.floor_area_ft2;
  const warn = r.warnings || [];
  const lines = r.boq.map((l) => `<tr data-testid="boq-row"><td>${esc(l.phase)}</td><td>${esc(l.desc)}${l.conversion ? `<div class="small muted">converted: ${esc(l.conversion)}</div>` : ''}</td><td class="num">${QTY(l.qty)}</td><td>${esc(l.unit)}</td><td class="num">${MONEY(l.unit_price)}</td><td class="num">${MONEY(l.amount)}</td><td class="num">${MONEY(l.materials_amount)}</td><td class="num">${MONEY(l.labor_amount)}</td><td class="num">${l.labor ? QTY(l.labor.crew_days) : ''}</td></tr>`).join('');
  const mk = r.markups.amounts;
  const tot = [['Direct cost', mk.direct_cost], ['General requirements ' + r.markups.rates.general_requirements_pct + '%', mk.general_requirements],
    ['Overhead and profit ' + r.markups.rates.overhead_profit_pct + '%', mk.overhead_profit], ['Contingency ' + r.markups.rates.contingency_pct + '%', mk.contingency],
    [r.markups.tax_name + ' ' + r.markups.rates.tax_pct + '%', mk.vat], ['CONSTRUCTION TOTAL', mk.construction_total]]
    .concat(r.fees.map((f) => [f.label + ' (final price)', f.amount])).concat([['Furniture (final price)', v.furniture], ['PROJECT TOTAL', v.project_total]]);
  const ratios = r.ratios.map((x) => `<tr class="${x.status === 'warn' ? 'bad' : ''}"><td>${esc(x.label)}</td><td class="num">${QTY(x.value)} ${esc(x.unit)}</td><td>${QTY(x.range[0])} – ${QTY(x.range[1])}</td><td>${x.status === 'warn' ? '⚠ ' + esc(x.reason) : 'OK'} ${esc(x.tuned || '')}</td></tr>`).join('');
  const codes = r.code_checks.map((c) => `<tr data-testid="code-check"><td>${esc(c.label)}</td><td>${esc(c.required)}</td><td>${esc(c.actual)}</td><td class="cc-${esc(c.status.replace(' ', '-'))}">${esc(c.status)}</td><td class="small">${esc(c.citation || c.message)}</td></tr>`).join('');
  const sc = r.schedule;
  d.innerHTML = `<h4>${esc(r.title)}</h4>
    <div class="exp-line">${esc(r.experience.text)}</div>
    ${r.experience.warning ? `<div class="warnline">⚠ ${esc(r.experience.warning)}</div>` : ''}
    <div class="small">System: ${esc(r.system.name)} · Finish: ${esc(r.finish.label)} (${esc(r.finish.includes.join('; '))}) · Furnished: ${esc(r.furnished.level)}</div>
    <div class="totals" data-testid="house-totals">
      <div><span>Construction total</span><b data-testid="construction-total">${cur} ${MONEY(v.construction_total)}</b></div>
      <div><span>Project total</span><b data-testid="project-total">${cur} ${MONEY(v.project_total)}</b></div>
      <div><span>Labor</span><b>${cur} ${MONEY(v.labor_total)} (${QTY(r.labor.share_pct)}%)</b></div>
      <div><span>Time</span><b>${sc.working_days} working days ≈ ${sc.weeks} weeks</b></div>
      <div><span>Floor area</span><b>${QTY(fa)} ${au}</b></div>
    </div>
    ${warn.length ? `<div class="warn-list" data-testid="house-warnings">${warn.map((w) => `<div class="warnline">⚠ ${esc(w)}</div>`).join('')}</div>` : '<div class="ok-line">All benchmark checks are inside their typical ranges.</div>'}
    ${(r.lessons_applied || []).map((x) => `<div class="lesson-line" data-testid="lesson-applied">${esc(x.text)}</div>`).join('')}
    <div class="sec-title">Scope, in the order of work</div>
    <ol class="small scope">${r.scope.map((s) => `<li><b>${esc(s.name)}:</b> ${esc(s.items.join('; '))}</li>`).join('')}</ol>
    <details open><summary>Bill of Quantities (${r.boq.length} items) <span class="tag sample">SAMPLE prices</span></summary>
      <div class="table-wrap"><table class="grid" data-testid="boq-table"><tr><th>Phase</th><th>Item</th><th>Qty</th><th>Unit</th><th>Unit price</th><th>Amount</th><th>Materials</th><th>Labor</th><th>Crew-days</th></tr>${lines}</table></div></details>
    <details open><summary>Markups, fees and totals</summary><table class="grid">${tot.map(([k, a]) => `<tr class="${/TOTAL/.test(k) ? 'total' : ''}"><td>${esc(k)}</td><td class="num">${cur} ${MONEY(a)}</td></tr>`).join('')}</table></details>
    <details><summary>Schedule and workers</summary><table class="grid"><tr><th>Phase</th><th>Crew-days</th><th>Crews</th><th>Working days</th></tr>${sc.phases.map((p) => `<tr><td>${esc(p.name)}</td><td class="num">${p.crew_days == null ? '' : QTY(p.crew_days)}</td><td class="num">${p.crews || ''}</td><td class="num">${p.working_days}</td></tr>`).join('')}</table><div class="small muted">${esc(sc.note)}</div></details>
    <details><summary>Materials (typical factors)</summary><table class="grid">${r.materials.map((m) => `<tr><td>${esc(m.name)}</td><td class="num">${QTY(m.value)}</td><td>${esc(m.unit)}</td><td class="small muted">${esc(m.formula)}</td></tr>`).join('')}</table></details>
    <details><summary>Benchmark checks</summary><table class="grid" data-testid="ratio-table"><tr><th>Check</th><th>Value</th><th>Typical range</th><th>Result</th></tr>${ratios}</table></details>
    <details open><summary>Code checks (${esc(r.country)} library only)</summary><table class="grid" data-testid="code-table"><tr><th>Check</th><th>Required</th><th>This house</th><th>Status</th><th>Citation</th></tr>${codes}</table><div class="small"><b>${esc(r.code_note)}</b></div></details>
    <details><summary>Risks a senior engineer would flag</summary><ul class="small">${r.risks.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></details>
    <div class="rounding">${esc(r.rounding)}</div>
    <div class="actions"></div>`;
  const act = $('.actions', d);
  const ex = document.createElement('button');
  ex.className = 'primary'; ex.textContent = 'Export Excel'; ex.setAttribute('data-testid', 'house-export');
  ex.onclick = async () => {
    try {
      const x = await api('/house/export', { body: Object.assign({ name: state.project ? state.project.name : '' }, opts.body || {}) });
      d.appendChild(fileCard({ path: x.file, sheets: x.sheets }));
      toast('Excel BOQ saved.');
    } catch (e) { toast(e.message, true); }
  };
  act.appendChild(ex);
  return d;
}

// ------------------------------------------------------------------ chat cards
window.houseCard = function houseCard(c) {
  if (c.type === 'house_assumptions') {
    return assumptionsCard(c.result, {
      chat: { facts: c.facts, overrides: c.overrides },
      onConfirm: async (btn) => {
        btn.disabled = true;
        await sendChat('use these assumptions');
      },
    });
  }
  if (c.type === 'house_estimate') return estimateCard(c.result, { body: { facts: c.facts, overrides: c.overrides } });
  return null;
};

function openHouseWith(facts, overrides) {
  HOUSE.facts = facts; HOUSE.overrides = Object.assign({}, overrides || {});
  $$('.nav').forEach((x) => x.classList.toggle('on', x.dataset.page === 'house'));
  $$('.page').forEach((p) => p.classList.toggle('on', p.id === 'page-house'));
  renderHouseForm().then(() => {
    const f = $('#house-form');
    const num = (s) => (s ? String(s).split(' ')[0] : '');
    if (facts.country) $('[name=country]', f).value = facts.country;
    ['length', 'width', 'height', 'overhang'].forEach((k) => { if (facts[k]) $(`[name=${k}]`, f).value = num(facts[k]); });
    ['bedrooms', 'toilets', 'slope_deg'].forEach((k) => { if (facts[k] != null) $(`[name=${k}]`, f).value = facts[k]; });
    if (facts.storeys) $('[name=storeys]', f).value = String(facts.storeys);
    ['finish', 'furnished', 'kitchen', 'roof_type'].forEach((k) => { if (facts[k]) $(`[name=${k}]`, f).value = facts[k]; });
    refreshAssumptions();
  });
}

// ------------------------------------------------------------------ experience badge
async function refreshExperience() {
  try {
    const e = await api('/experience');
    const c = e.countries[state.country];
    const b = $('#exp-badge');
    b.textContent = c ? `Experience level: ${c.level} of ${c.of} (${state.country})` : 'Experience level: choose a country';
    b.title = e.levels.map((l) => `Level ${l.level}: ${l.name}`).join('\n');
  } catch (err) { /* not ready */ }
}

// ------------------------------------------------------------------ library counts + first-run import
async function loadLibraryCounts() {
  try {
    const [counts, st] = await Promise.all([api('/kb/counts'), api('/setup/status')]);
    $('#lib-counts').innerHTML = Object.entries(counts).map(([c, n]) => `<span class="cnt ${n ? 'ok' : 'none'}" data-testid="lib-count-${c}">${c}: ${n}</span>`).join(' ');
    if (st.import_from && !$('#lib-import-path').value) $('#lib-import-path').value = st.import_from;
    $('#lib-import-status').textContent = st.indexing ? 'Import running…' : `${st.library_total} document(s) in the library. Library folder: ${st.knowledge_dir}`;
    return st;
  } catch (e) { return null; }
}

async function importLibrary(path, statusEl) {
  try {
    await api('/kb/import-library', { body: { path } });
  } catch (e) { toast(e.message, true); return false; }
  for (let i = 0; i < 2400; i++) { // up to 20 minutes for big PDFs
    await new Promise((r) => setTimeout(r, 500));
    const s = await api('/kb/status');
    const last = (s.log || []).slice(-1)[0] || '';
    if (statusEl) statusEl.textContent = 'Importing… ' + last;
    if (!s.indexing) break;
  }
  await loadLibraryCounts();
  return true;
}

async function firstRunCheck() {
  const st = await api('/setup/status').catch(() => null);
  if (!st || st.library_total > 0 || !st.import_from) return;
  const m = $('#import-modal');
  $('#import-path').value = st.import_from;
  m.classList.remove('hidden');
  $('#import-skip').onclick = () => m.classList.add('hidden');
  $('#import-go').onclick = async () => {
    $('#import-go').disabled = true;
    const ok = await importLibrary($('#import-path').value, $('#import-progress'));
    $('#import-go').disabled = false;
    if (ok) {
      const c = await api('/kb/counts');
      $('#import-progress').textContent = 'Done: ' + Object.entries(c).map(([k, n]) => `${k} ${n}`).join(', ');
      setTimeout(() => m.classList.add('hidden'), 2500);
    }
  };
}

// ------------------------------------------------------------------ lessons + benchmarks (Settings)
async function loadLessons() {
  try {
    const r = await api('/lessons');
    $('#lessons-list').innerHTML = r.lessons.length ? r.lessons.map((l) => `<div class="pitem" data-testid="lesson-item"><div><b>${esc(l.country)} · ${esc(l.building_type)}</b> — ${esc(l.reason)}<div class="small muted">${esc(l.kind)}: ${esc(l.path || l.code || (l.item && l.item.desc) || '')} ${l.value != null ? '= ' + esc(l.value) : ''}${l.unit_price ? ' = ' + esc(l.unit_price) : ''}</div></div><div><label class="small"><input type="checkbox" data-ls-on="${esc(l.id)}" ${l.enabled ? 'checked' : ''}> on</label> <button class="small danger" data-ls-del="${esc(l.id)}">Delete</button></div></div>`).join('') : '<p class="muted small">No lessons yet. Edit an assumption and click “Save as lesson”, or say “remember: … because …” in chat.</p>';
    $$('[data-ls-on]').forEach((c) => { c.onchange = () => api('/lessons/' + c.dataset.lsOn, { method: 'PUT', body: { enabled: c.checked } }).then(loadLessons); });
    $$('[data-ls-del]').forEach((b) => { b.onclick = () => api('/lessons/' + b.dataset.lsDel, { method: 'DELETE' }).then(loadLessons); });
    const bm = await api('/benchmarks');
    $('#bench-status').textContent = `${bm.projects.length} imported project(s). Saved in ${bm.file} (never uploaded).`;
  } catch (e) { /* not ready */ }
}

function bindHouse() {
  $('#house-form').addEventListener('submit', houseAssume);
  $('#lib-import-btn').onclick = async () => {
    const p = $('#lib-import-path').value.trim();
    if (!p) { toast('Type the folder with ph/au/ca/us/ae/it sub-folders.', true); return; }
    toast('Importing the library… large PDFs can take several minutes.');
    await importLibrary(p, $('#lib-import-status'));
    toast('Library import finished.');
  };
  $('#lib-import-browse').onclick = async () => { const p = window.aria && await window.aria.openFolder(); if (p) $('#lib-import-path').value = p; };
  $('#bench-import').onclick = async () => {
    const p = window.aria && await window.aria.openFile([{ name: 'CSV or Excel', extensions: ['csv', 'xlsx'] }]);
    if (!p) return;
    try { const r = await api('/benchmarks/import', { body: { path: p } }); toast(`Imported ${r.imported} project(s).` + (r.dropped_columns.length ? ' Dropped columns: ' + r.dropped_columns.join(', ') : '')); loadLessons(); } catch (e) { toast(e.message, true); }
  };
  $('#bench-clear').onclick = async () => { await api('/benchmarks', { method: 'DELETE' }); loadLessons(); };
}

window.ariaHouse = { renderHouseForm, refreshExperience, loadLibraryCounts, firstRunCheck, loadLessons, bindHouse, HOUSE };
bindHouse(); // this script loads after app.js, so the page elements already exist
