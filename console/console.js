const $ = id => document.getElementById(id);
function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids.flat().filter(k => k != null));
  return e;
}
const words = s => (s || '').replaceAll('_', ' ');
const DOMAIN = {authentication_permissions_connectivity: 'Authentication, permissions or connectivity', api_failure_rate_limit_dependency: 'API failure, rate limit or dependency'}; // the official class names, made readable
const domain = d => DOMAIN[d] || cap(words(d));
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : '';
const fit = (s, n) => s.length > n ? s.slice(0, n - 1).trimEnd() + '\u2026' : s;
const close = (a, b) => { const [x, y] = [a, b].map(Number); return x > 0 && y > 0 && Math.abs(x - y) / Math.max(x, y) < 0.2; }; // ordinary run-to-run difference
const clock = t => (t || '').slice(11, 19);
const dot = s => /[.!?]$/.test(s.trim()) ? s : `${s.trim()}.`;
const VERDICT = {real_incident: 'Root cause found', false_alarm: 'False alarm: nothing is broken', inconclusive: 'Inconclusive: not enough evidence'};
const DOING = {
  search_logs: 'logs', get_job_history: 'job history', run_sql: 'query', get_schema: 'schema', list_files: 'files', read_file: 'read',
  search_code: 'code search', list_changes: 'changes', show_change: 'change', get_lineage: 'lineage', replay: 'replay', fix_test: 'sandbox test'};
const SOURCES = { // which part of the company each read-only tool looks at
  Logs: ['search_logs'], Database: ['run_sql', 'get_schema'], Commits: ['list_changes', 'show_change'], Code: ['list_files', 'read_file', 'search_code'],
  'Job history': ['get_job_history'], Lineage: ['get_lineage'], Sandbox: ['replay', 'fix_test']};

// ---- one investigation: events in, sections of the page out -------------------------------------------
class Case {
  constructor() {
    this.checked = {}; this.looking = null; this.lookedAt = 0;
    this.evidence = {}; this.calls = 0; this.doubts = 0; this.tokens = 0; this.max = null; this.start = null; this.seconds = null;
    this.lineage = []; this.signal = null; this.live = null; this.liveAt = 0; this.group = null; this.replay = null; this.final = null;
    this.top = el('div'); this.steps = el('div'); this.root = el('div', '', this.top, this.steps);
  }
  step(title, at, cls = '') {
    this.steps.querySelector('.now')?.classList.remove('now');
    const s = el('div', `step ${cls}`, el('h3', '', title, at ? el('time', '', clock(at)) : null));
    this.steps.append(s); this.group = null;
    return s;
  }
  cite(id, quote) { const b = el('button', 'cite', id); b.title = 'Open the evidence'; b.onclick = () => this.open(id, quote); return b; }
  cites(list) { const seen = new Set(); return (list || []).filter(c => !seen.has(c.id) && seen.add(c.id)).map(c => this.cite(c.id, c.quote)); }
  text(s) { // evidence IDs in running text become links
    return s.split(/\b(E\d+)\b/).map((p, i) => i % 2 && this.evidence[p] ? this.cite(p) : p);
  }
  open(id, quote) {
    const e = this.evidence[id]; if (!e) return;
    const d = $('evidence'), pre = d.querySelector('pre');
    d.querySelector('h2').textContent = `${id}: ${DOING[e.tool] || e.tool}`;
    d.querySelector('p').textContent = `${e.tool} ${Object.entries(e.args).map(([k, v]) => `${k}=${v}`).join(', ')} at ${clock(e.at)} UTC${e.ok ? '' : '. This request failed.'}`;
    pre.replaceChildren(e.content);
    if (quote) { // mark the cited words, allowing for different spacing
      const m = e.content.match(new RegExp(quote.trim().split(/\s+/).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+')));
      if (m) { const k = el('mark', '', m[0]); pre.replaceChildren(e.content.slice(0, m.index), k, e.content.slice(m.index + m[0].length)); }
    }
    d.showModal(); (pre.querySelector('mark') || pre).scrollIntoView({block: 'center'});
  }
  gather(who, at) {
    if (this.group && this.group.who === who) return this.group.box;
    const s = this.step({doubter: 'Doubter is testing the diagnosis', planner: 'Preparing the repair'}[who] || 'Gathering evidence', at, 'now');
    this.group = {who, box: s}; return s;
  }
  add(e) { this[`on_${e.type}`]?.(e); }

  on_status(e) { if (e.limits) this.max = e.limits; }
  on_signal(e) {
    this.start = Date.parse(e.at); this.signal = e.signal;
    const g = e.signal, s = this.step('Signal', g.detected_at || e.at, 'hit');
    const place = g.entity || g.component || g.service;
    s.append(el('p', '', el('b', '', (place ? `${place}: ` : '') + (g.symptom || 'see the alert'))));
    if (g.observed) s.append(el('p', 'quote', g.observed + (g.usual ? `, usually ${g.usual}` : '')));
    for (const o of g.also_seen || []) s.append(el('p', 'soft', `Also ${o.entity}: ${o.symptom}`));
  }
  on_sources(e) { this.lineage = e.lineage || []; }
  on_model_end(e) { this.tokens = e.total_tokens; this.live = null; }
  on_thought(e) {
    this.line = el('div', 'find', el('p', '', e.text), el('div', 'chips'));
    this.gather(e.who || 'investigator', e.at).append(this.line);
  }
  on_triage(e) {
    const s = this.step('Triage', e.at);
    s.append(el('p', '', el('b', '', `${cap(words(e.assessment))}, severity ${e.severity}, ${domain(e.domain)}`)), el('p', 'soft', this.text(e.reason)));
  }
  guesses(list) {
    return el('ul', 'guess', list.map(h => el('li', '', el('span', `tag ${h.status}`, cap(h.status)), el('span', '', h.statement, (h.evidence_ids || []).map(i => this.cite(i))))));
  }
  on_hypotheses(e) {
    this.box = this.step('Hypotheses', e.at); this.box.append(this.guesses(e.hypotheses));
  }
  look(tool) { // counts only what really happened, from the recorded events
    const name = Object.keys(SOURCES).find(k => SOURCES[k].includes(tool)); if (!name) return;
    this.checked[name] = (this.checked[name] || 0) + 1; this.looking = name; this.lookedAt = Date.now();
  }
  on_tool_call(e) {
    this.look(e.tool);
    if (e.who === 'doubter') this.doubts = e.number; else if (e.who !== 'planner') this.calls = e.number;
    const box = this.gather(e.who || 'investigator', e.at);
    if (!this.line || !box.contains(this.line)) { this.line = el('div', 'find', el('div', 'chips')); box.append(this.line); }
    const a = e.args, hint = a.change || a.path || a.name || a.job || a.pattern || a.query || a.service || '';
    this.chip = el('button', 'chip', el('b', '', '...'), el('span', '', `${DOING[e.tool] || e.tool} ${fit(String(hint).replace(/\s+/g, ' '), 46)}`));
    this.line.querySelector('.chips').append(this.chip);
  }
  on_evidence(e) {
    this.evidence[e.id] = e; if (!this.chip) return;
    const chip = this.chip; this.chip = null;
    chip.querySelector('b').textContent = e.id; if (!e.ok) chip.classList.add('bad');
    chip.title = 'Open the evidence'; chip.onclick = () => this.open(e.id);
  }
  on_proposed(e) {
    const s = this.step('Diagnosis proposed', e.at);
    s.append(el('p', '', el('b', '', e.root_cause.statement), this.cites(e.root_cause.evidence)), el('p', 'soft', 'Every quoted citation was found in the collected evidence.'));
    if (this.box) this.box.querySelector('.guess').replaceWith(this.guesses(e.hypotheses));
  }
  on_evidence_check(e) {
    if (e.passed) return;
    const s = this.step('Evidence check sent the diagnosis back', e.at);
    s.append(el('ul', 'bullets', e.problems.map(p => el('li', 'soft', p))));
  }
  on_doubter_start(e) { this.gather('doubter', e.at); }
  on_doubter_result(e) {
    const ok = e.outcome === 'survived';
    const s = this.step(ok ? 'Doubter could not disprove it' : e.outcome === 'disproved' ? 'Doubter disproved it' : 'Doubter did not finish', e.at, ok ? 'good' : 'hit');
    s.append(el('p', '', this.text(e.reason), this.cites(e.evidence)));
    if (e.tested) s.append(el('ul', 'points', e.tested.map(t => el('li', '', el('b', '', t.point), el('span', 'soft', this.text(t.result))))));
    if (e.strongest_objection) s.append(el('p', 'soft', 'Strongest remaining objection: ', this.text(e.strongest_objection)));
  }
  on_reopened(e) { this.step('Investigation reopened', e.at, 'hit').append(el('p', '', this.text(e.reason.split('\n')[0]))); }
  on_replay_start(e) { this.look('replay'); this.replay = this.step('Replay in the sandbox', e.at, 'now'); this.replay.append(el('p', '', `Running a private copy with and without ${e.change}`)); }
  on_replay_step(e) { this.replay?.append(el('p', 'soft', e.message)); }
  on_replay_result(e) {
    const good = e.outcome === 'confirmed';
    if (!e.comparison.length) { this.step('Replay', e.at).append(el('p', 'soft', cap(e.outcome))); return; }
    const s = this.step({confirmed: 'Replay confirmed the cause', refuted: 'Replay refuted the cause'}[e.outcome] || `Replay: ${e.outcome}`, e.at, good ? 'good' : 'hit');
    s.append(this.compare(e));
  }
  compare(e) {
    return el('table', 'compare', el('thead', '', el('tr', '', el('th', '', 'In the sandbox'), el('th', '', 'With the change'), el('th', '', 'Without it'))),
      el('tbody', '', e.comparison.filter(r => r.with_change !== r.without_change).map(r => el('tr', close(r.with_change, r.without_change) ? 'same' : '', el('td', '', r.what), el('td', 'was', String(r.with_change)), el('td', 'now', String(r.without_change))))));
  }
  on_remediation_start(e) { this.gather('planner', e.at); }
  on_remediation_check(e) {
    if (e.passed) return;
    this.step('The recommendation was incomplete, sent back', e.at).append(el('ul', 'bullets', e.problems.map(p => el('li', 'soft', p))));
  }
  on_remediation_reopened(e) { this.step('Correcting the recommendation', e.at, 'hit').append(el('p', '', e.reason)); }
  on_fix_test_start(e) { this.look('fix_test'); this.trial = this.step('Testing the fix in the sandbox', e.at, 'now'); this.trial.append(el('p', '', e.message)); }
  on_fix_test_step(e) { this.trial?.append(el('p', 'soft', e.message)); }
  on_fix_test_result(e) {
    const good = e.outcome === 'works', s = this.step(good ? 'The fix worked on the copy' : e.outcome.startsWith('not tested') ? 'The fix was not tested' : `Sandbox test: the fix ${e.outcome}`.replace('the fix not reproduced', 'the problem did not show, so the fix is not proven'), e.at, good ? 'good' : 'hit');
    s.append(e.comparison.length ? this.trialTable(e) : el('p', 'soft', cap(e.error || e.outcome)));
    if (e.rollback) s.append(el('p', 'soft', `Rollback on the copy: ${e.rollback.outcome}.`));
  }
  trialTable(e) {
    return el('table', 'compare', el('thead', '', el('tr', '', ['On a private copy', 'Healthy', 'With the problem', 'With the fix'].map(t => el('th', '', t)))),
      el('tbody', '', e.comparison.map(r => el('tr', '', el('td', '', r.what), el('td', '', String(r.healthy)), el('td', 'was', r.problem), el('td', r.ok ? 'now' : 'was', r.fixed)))));
  }
  repair(f) { // the recommendation: changes, proof, risks, impact, validation and rollback
    const p = f.plan, t = f.test, box = el('div', 'repair', el('h2', '', 'Recommended repair'), el('p', 'lead', p.summary, this.cites(p.evidence)), el('p', 'soft', p.why_this_way));
    const part = (title, ...kids) => box.append(el('div', 'block', el('h3', '', title), ...kids));
    const code = (text, cls = '') => el('pre', `code ${cls}`, text.trimEnd().split('\n').map(l => el('span', cls !== 'diff' ? '' : /^(---|\+\+\+|@@)/.test(l) ? 'at' : l[0] === '+' ? 'plus' : l[0] === '-' ? 'minus' : '', l + '\n')));
    part('What to change, in order', el('ol', 'changes', p.changes.map((c, i) => el('li', '', el('b', '', `${i + 1}. ${c.component}: ${c.purpose}`),
      c.kind === 'edit_file' ? el('span', 'soft', `Edit ${c.path}`) : c.kind === 'manual_step' ? el('span', 'soft', `By hand: ${c.instructions}`) :
        [code(c.statement), el('span', 'soft', c.rollback ? 'To undo:' : `Cannot be undone: ${c.no_rollback_reason}`), c.rollback ? code(c.rollback) : null]))),
      f.files['fix.patch'] ? code(f.files['fix.patch'], 'diff') : null);
    part('Tested on a private copy', el('p', '', el('b', t.outcome === 'works' ? 'yes' : 'no', `Fix: ${t.outcome}`), el('b', t.rollback && !t.rollback.not_restored.length ? 'yes' : 'no', `Rollback: ${t.rollback ? t.rollback.outcome : 'not tested'}`), t.evidence_id ? this.cite(t.evidence_id) : null),
      t.error ? el('p', 'soft', t.error) : null, t.comparison.length ? this.trialTable(t) : null, t.left_behind?.length ? el('ul', 'bullets', t.left_behind.map(x => el('li', '', `Left behind: ${x}`))) : null);
    part('Impact', el('ul', 'bullets', p.impact.components.map(i => el('li', '', el('b', '', i.component), ` (${i.basis}): ${i.effect}`, this.cites(i.evidence))),
      el('li', '', el('b', '', 'While it is carried out: '), p.impact.while_applying), el('li', '', el('b', '', 'Stored data: '), p.impact.stored_data)));
    part(`Risks, rated ${f.risk.level} by code`, el('ul', 'bullets', p.risks.map(r => el('li', '', el('b', '', dot(r.risk)), ` Likelihood ${r.likelihood}, effect ${r.effect}. ${r.reduced_by}`))), el('p', 'soft', f.risk.facts.join('. ') + '.'));
    const tried = Object.fromEntries((t.checks || []).map(c => [c.check, c]));
    part('Validation, after a person has applied it', el('ul', 'bullets', p.validation.map(v => el('li', '', el('b', '', dot(v.check)), ` Expected: ${v.expected}`, v.query ? code(v.query) : null,
      tried[v.check] ? el('span', 'soft', `On the copy: ${tried[v.check].before} with the problem, ${tried[v.check].after} with the fix.`) : null))));
    part('Rollback', el('p', '', el('b', '', 'Go back when: '), p.rollback.when), el('ol', 'numbers', p.rollback.steps.map(x => el('li', '', x))), el('p', 'soft', `Not brought back: ${p.rollback.limits}`));
    if (p.unknowns.length) part('Still unknown', el('ul', 'bullets', p.unknowns.map(x => el('li', '', x))));
    return box;
  }
  on_limit(e) { this.step('Limit reached', e.at, 'hit').append(el('p', '', e.message)); }
  on_error(e) { this.step('Problem', e.at, 'hit').append(el('p', '', e.message)); }

  on_diagnosis(e) {
    this.final = e; this.seconds = e.seconds; this.steps.querySelector('.now')?.classList.remove('now');
    const c = e.confidence, calm = e.verdict === 'false_alarm', open = e.verdict === 'inconclusive';
    const say = open ? e.summary : e.root_cause.statement;
    const facts = c.factors.filter(f => f.out_of > 0), notes = c.factors.filter(f => !(f.out_of > 0));
    const score = el('div', '', el('h3', '', 'Confidence, calculated from the evidence'), el('p', 'score', `${Math.round(c.score * 100)}%`, el('small', '', c.level)),
      el('ul', 'factors', facts.map(f => { const i = el('i'); i.style.width = `${100 * f.points / f.out_of}%`;
        return el('li', '', el('span', '', f.factor), el('span', '', `${Math.round(f.points * 100)} of ${Math.round(f.out_of * 100)}`), el('div', 'gauge', i), f.points < f.out_of ? el('small', '', cap(f.why)) : null); }),
        notes.map(f => el('li', '', el('span', '', f.factor), el('span', '', f.points ? `${Math.round(f.points * 100)}` : ''), el('small', '', cap(f.why))))));
    const chain = el('div', '', el('h3', '', calm ? 'Why the numbers changed' : 'From cause to symptom'),
      e.causal_chain.length ? el('ol', 'chain', e.causal_chain.map(s => el('li', '', el('b', '', s.component), s.step, this.cites(s.evidence)))) : el('p', 'meta', 'No proven chain.'));
    const v = el('div', `verdict ${e.verdict}`, el('p', 'kind', VERDICT[e.verdict]), el('h2', say.length > 190 ? 'long' : '', say, this.cites(e.root_cause.evidence)),
      el('p', 'meta', el('b', '', calm ? 'No fix needed' : domain(e.domain)), calm ? null : `, severity ${e.severity}`, e.root_cause.change_ref ? [calm ? ', explained by change ' : ', triggering change ', el('b', '', e.root_cause.change_ref)] : null));
    const map = this.map(e.causal_path, calm); if (map && !open) v.append(el('div', 'block', el('h3', '', calm ? 'Where it shows' : 'Failure map'), map));
    v.append(el('div', 'pair', score, chain));
    if (e.replay?.comparison?.length) v.append(el('div', 'block', el('h3', '', `Replay proof: ${e.replay.outcome}`), this.compare(e.replay)));
    const list = (title, items) => items.length ? v.append(el('div', 'block', el('h3', '', title), el('ul', 'bullets', items))) : 0;
    list('Downstream impact', e.downstream_impact.map(i => el('li', '', el('b', '', i.component), ` (${i.basis}): ${i.impact}`, this.cites(i.evidence))));
    if (open) v.append(el('div', 'block', el('h3', '', 'Explanations still possible'), this.guesses(e.hypotheses)));
    list('Missing evidence', e.missing.map(m => el('li', '', m)));
    if (e.remediation?.status === 'ready') v.append(this.repair(e.remediation));
    else {
      if (e.remediation && !calm) list('No repair recommended', [el('li', '', cap(e.remediation.reason))]);
      if (e.recommended_fix && !open) list('First idea for a fix, not tested and not applied', [el('li', '', e.recommended_fix)]);
    }
    this.top.replaceChildren(v, el('h2', '', 'How the agent got there')); this.top.lastChild.style.cssText = 'font-size:var(--title);margin-bottom:var(--s4)';
  }

  map(path = [], calm = false) { return drawMap(this.lineage, path, calm); }
}

// ---- lineage, drawn for any graph: a dataset is shown with the one job that writes it --------------------
function drawMap(edges, path, calm) {
  if (!edges.length) return null;
  const writers = {}, home = {};
  for (const [a, b] of edges) (writers[b] ??= new Set()).add(a);
  const names = [...new Set(edges.flat())], fed = new Set(edges.map(e => e[1]));
  for (const n of names) home[n] = n;
  for (const n of names) if (writers[n]?.size === 1) { const [w] = writers[n]; if (edges.filter(e => e[0] === w).length === 1 && fed.has(w) || edges.filter(e => e[1] === n).length === 1 && n.includes('.') ) home[n] = w; }
  const top = n => { const seen = new Set(); while (home[n] !== n && !seen.has(n) && n.includes('.')) { seen.add(n); n = home[n]; } return n; };
  const nodes = [...new Set(names.map(top))], sub = {};
  for (const n of names) if (top(n) !== n) (sub[top(n)] ??= []).push(n);
  const links = [...new Set(edges.map(([a, b]) => [top(a), top(b)]).filter(([a, b]) => a !== b).map(l => l.join('\n')))].map(l => l.split('\n'));
  const depth = Object.fromEntries(nodes.map(n => [n, 0]));
  for (let i = 0; i < nodes.length; i++) for (const [a, b] of links) if (depth[b] < depth[a] + 1 && depth[a] + 1 < nodes.length) depth[b] = depth[a] + 1;
  for (const n of nodes) if (!links.some(l => l[1] === n)) { const next = links.filter(l => l[0] === n).map(l => depth[l[1]]); if (next.length) depth[n] = Math.min(...next) - 1; }
  const cols = [];
  const main = n => -links.filter(l => l.includes(n)).length;
  for (const n of [...nodes].sort((a, b) => main(a) - main(b))) (cols[depth[n]] ??= []).push(n);
  const W = 172, H = 58, GX = 52, GY = 34, T = 26, high = Math.max(...cols.map(c => c?.length || 0)), pos = {};
  cols.forEach((c, x) => c.forEach((n, y) => pos[n] = [x * (W + GX) + 3, T + y * (H + GY)]));
  const hot = [...new Set(path.map(top))], width = cols.length * (W + GX) - GX + 6, height = T + high * (H + GY) - GY + 6, style = calm ? 'blue' : 'hot';
  const NS = 'http://www.w3.org/2000/svg', S = (t, a, ...k) => { const e = document.createElementNS(NS, t); for (const n in a) e.setAttribute(n, a[n]); e.append(...k); return e; };
  const svg = S('svg', {viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': hot.length ? `Path: ${hot.join(' to ')}` : `Pipeline: ${nodes.join(', ')}`});
  const on = ([a, b]) => hot.some((n, i) => n === a && hot[i + 1] === b);
  for (const l of [...links].sort((a, b) => on(a) - on(b))) {
    const [[x1, y1], [x2, y2]] = l.map(n => pos[n]), a = x1 + W, m = y1 + H / 2, z = y2 + H / 2;
    svg.append(S('path', {d: `M${a} ${m}C${a + GX / 2} ${m} ${x2 - GX / 2} ${z} ${x2} ${z}`, class: on(l) ? style : ''}));
  }
  const title = (n, x, y, tall) => { // a long name with room below it takes two lines
    const cut = n.slice(0, 19).search(/[_.\- ][^_.\- ]*$/);
    if (n.length <= 19 || !tall || cut < 1) return [S('text', {x, y}, fit(n, 19))];
    return [S('text', {x, y: y - 9}, n.slice(0, cut + 1)), S('text', {x, y: y + 10}, fit(n.slice(cut + 1), 19))];
  };
  for (const n of nodes) {
    const [x, y] = pos[n], i = hot.indexOf(n), g = S('g', {class: i >= 0 ? style : ''}), under = (sub[n] || []).join(', ');
    g.append(S('title', {}, [n, under].filter(Boolean).join(' writes ')), S('rect', {x, y, width: W, height: H, rx: 4}), ...title(n, x + 12, y + (under ? 25 : 35), !under));
    if (under) g.append(S('text', {x: x + 12, y: y + 44, class: 'sub'}, fit(under, 25)));
    if (i === 0) g.append(S('text', {x, y: y - 9, class: 'tag'}, calm ? 'Reason' : hot.length > 1 ? 'Root cause' : 'Root cause and symptom'));
    else if (i >= 0 && i === hot.length - 1) g.append(S('text', {x, y: y - 9, class: 'tag'}, calm ? 'Seen here' : 'Symptom'));
    svg.append(g);
  }
  svg.style.maxWidth = `${width * 1.35}px`;
  return el('div', `map${hot.length ? '' : ' calmly'}`, svg);
}

// ---- page state ---------------------------------------------------------------------------------------------
let status = '', id = null, live = new Case(), past = null, watch = null, queue = [], paused = false, errors = 0, held = [], packages = [], gate = null;
const view = $('view');
const shown = () => past || live;
function show() {
  $('past').hidden = !past;
  const resting = !past && (status === 'SLEEPING' || !live.start);
  view.replaceChildren(resting ? calm() : shown().root);
  view.scrollTop = !past && status === 'INVESTIGATING' ? view.scrollHeight : 0;
  tick();
}
function follow(change) { // keep the newest step in sight unless the reader has scrolled away
  const near = view.scrollHeight - view.scrollTop - view.clientHeight < 140;
  change();
  if (!past && status === 'INVESTIGATING' && near) view.scrollTop = view.scrollHeight;
}
function calm() {
  const w = watch?.watching || {}, box = el('div', 'calm');
  box.append(el('h2', '', 'All quiet'), el('p', '', 'The watcher is checking the platform. The agent wakes by itself when a symptom appears.'));
  const open = packages.filter(p => p.state === 'waiting');
  if (open.length) box.append(el('h3', '', 'Waiting for a person'), el('ul', 'waiting', open.map(p => { const b = el('button', '', 'Review'); b.onclick = () => openPast(p.id); return el('li', '', el('span', '', p.id), p.decisions ? el('span', 'soft', 'more information was asked for') : null, b); })));
  if (!w.jobs) return box;
  const fact = (n, v) => el('div', '', el('dt', '', n), el('dd', '', v)), looked = el('dd', '', ''); looked.id = 'looked';
  box.append(el('dl', 'facts', fact('Jobs', w.jobs.length), fact('Tables', w.tables.length), fact('Log files', w.logs.length), el('div', '', el('dt', '', 'Last check'), looked)));
  const map = drawMap(w.lineage || [], [], false); if (map) box.append(el('h3', '', 'What is being watched'), map);
  box.append(el('h3', '', 'What counts as a symptom'), el('p', '', 'Errors in the logs, failed or late jobs, unusual row counts, new empty values, lost rows, values of an unusual size, and stale tables.'));
  if (live.final) { const b = el('button', '', 'Open the last report'); b.onclick = () => openPast(id); box.append(el('h3', '', 'Last incident'), el('p', '', live.final.title), el('p', '', b)); }
  return box;
}
function tick() {
  const c = shown(), run = !past && status === 'INVESTIGATING', resting = !past && status === 'SLEEPING';
  const mine = packages.find(p => p.id === (past ? past.id : id)), decided = mine && (past || status === 'DONE');
  $('state').textContent = decided ? {waiting: 'WAITING FOR APPROVAL', approved: 'APPROVED, NOT APPLIED', rejected: 'REJECTED'}[mine.state] : past ? 'REPORT' : status || 'CONNECTING';
  $('state').dataset.s = decided ? mine.state : past ? '' : status;
  drawGate(decided ? mine : null);
  const open = packages.filter(p => p.state === 'waiting'), b = $('open-gate'); b.hidden = !open.length || decided && open.length === 1 && open[0] === mine;
  b.textContent = `${open.length} waiting for approval`; b.onclick = () => openPast(open.find(p => p !== mine).id);
  $('name').textContent = past ? past.id : resting ? '' : id || '';
  const secs = c.seconds != null ? Math.round(c.seconds) : c.start ? Math.max(0, Math.round((Date.now() - c.start) / 1000)) : 0;
  const meter = (n, v) => el('div', '', el('dt', '', n), el('dd', '', v));
  const list = resting || !c.start ? [] : [meter('Time', `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}`), meter('Tool calls', c.max ? `${c.calls} of ${c.max.tool_calls}` : c.calls),
    c.max?.doubter_tool_calls ? meter('Doubter', `${c.doubts} of ${c.max.doubter_tool_calls}`) : null, meter('Tokens', c.tokens.toLocaleString('en'))].filter(Boolean);
  if (queue.length && !past) list.push(meter('Waiting', queue.length));
  const key = list.map(l => l.textContent).join(); if ($('meters').dataset.k !== key) { $('meters').dataset.k = key; $('meters').replaceChildren(...list); }
  const checks = $('checks'); checks.hidden = resting || !c.start;
  if (!checks.hidden) {
    const now = run && Date.now() - c.lookedAt < 2500 ? c.looking : null, key = JSON.stringify([c.checked, now]);
    if (checks.dataset.k !== key) {
      checks.dataset.k = key;
      checks.replaceChildren(...Object.keys(SOURCES).map(k => el('li', k === now ? 'now' : c.checked[k] ? 'done' : '', el('b', '', k), el('span', '', !c.checked[k] ? 'not checked' : c.checked[k] === 1 ? 'checked once' : `${c.checked[k]} checks`))));
    }
  }
  const l = live.live, line = $('live'); line.hidden = !run;
  if (run) {
    const s = Math.round((Date.now() - live.liveAt) / 1000), who = l?.who === 'doubter' ? 'Doubter' : l?.who === 'planner' ? 'Planner' : 'Agent';
    line.replaceChildren(l?.doing ? `${who} is ${l.doing.replace('preparing submit_diagnosis', 'writing the diagnosis').replace('preparing submit_review', 'writing the review').replace('preparing submit_remediation', 'writing the recommended repair').replaceAll('_', ' ')}, ${s} s` : 'Working', el('span', '', l?.text ? l.text.replace(/\s+/g, ' ').slice(-90) : ''));
  }
  if ($('looked') && watch?.looked_at) $('looked').textContent = `${Math.max(0, Math.round((Date.now() - Date.parse(watch.looked_at)) / 1000))} s ago`;
}
// ---- the approval gate: the agent has stopped, a person decides, and nothing is applied ------------------------
const SAID = {approve: 'Approved', reject: 'Rejected', ask: 'More information asked for'};
async function drawGate(item) {
  const box = $('gate'), key = item ? `${item.id} ${item.sha256} ${item.state} ${item.decisions}` : '';
  if (box.dataset.k === key) return;
  box.dataset.k = key; box.hidden = !item; gate = null;
  if (!item) return;
  const r = await fetch(`/incidents/${item.id}/approval`), g = r.ok ? await r.json() : null;
  if (box.dataset.k !== key || !g) return;
  gate = g; box.className = g.state;
  const failed = g.package.checks.filter(c => !c.passed), passed = g.package.checks.length - failed.length;
  const checks = el('details', '', el('summary', '', `${passed} of ${g.package.checks.length} checks passed`), el('ul', '', g.package.checks.map(c => el('li', c.passed ? 'yes' : 'no', el('b', '', c.passed ? 'Yes' : 'No'), el('span', '', c.text), el('span', 'soft', c.detail)))));
  const say = g.state === 'waiting' ? 'The agent has stopped. Nothing has been changed.' : g.state === 'approved' ? 'Approved. Nothing has been applied: a person carries out the changes.' : 'Rejected. Nothing has been applied.';
  const read = el('button', '', 'Read the repair'); read.onclick = () => view.querySelector('.repair')?.scrollIntoView();
  const buttons = g.state !== 'waiting' ? null : el('div', 'buttons', [['approve', 'Approve'], ['ask', 'Ask for more'], ['reject', 'Reject']].map(([d, t]) => { const b = el('button', d, t); b.onclick = () => ask(d); return b; }));
  box.replaceChildren(el('div', 'row', el('p', '', el('b', '', say), g.changed ? ' The package changed after the last decision, so that decision no longer counts.' : ''), read, buttons), checks,
    ...g.decisions.map(d => el('p', 'said', el('b', '', `${SAID[d.decision]} by ${d.name}`), ` at ${d.at.slice(0, 16).replace('T', ' ')} UTC`, d.comment ? `: ${d.comment}` : '')));
}
function ask(decision) {
  const d = $('decide'), failed = gate.package.checks.filter(c => !c.passed), sure = decision === 'approve';
  $('decide-title').textContent = {approve: 'Approve this repair', reject: 'Reject this repair', ask: 'Ask for more information'}[decision];
  $('decide-say').textContent = {approve: 'This records your decision for exactly these files. It does not change the platform. A person carries out the changes.', reject: 'This closes the package. Nothing is changed.',
    ask: 'Your question is recorded with the package, which stays open. The agent does not start again by itself.'}[decision];
  $('decide-open').replaceChildren(...(sure ? failed.map(c => el('li', '', el('b', '', 'Did not pass: '), `${c.text} (${c.detail})`)) : []));
  d.querySelector('label[for=decide-comment]').textContent = decision === 'ask' ? 'What do you want to know?' : sure && !failed.length ? 'Comment, optional' : sure ? 'Why do you approve it with open checks?' : 'Why?';
  $('decide-comment').value = ''; $('decide-error').textContent = ''; $('decide-send').textContent = {approve: 'Record approval', reject: 'Record rejection', ask: 'Record question'}[decision]; $('decide-send').className = decision;
  const shown = gate;
  d.querySelector('form').onsubmit = async e => {
    e.preventDefault(); $('decide-send').disabled = true;
    try {
      const r = await fetch(`/incidents/${shown.id}/decision`, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Approval': '1'},
        body: JSON.stringify({decision, name: $('decide-name').value, comment: $('decide-comment').value, sha256: shown.sha256})});
      const answer = await r.json();
      if (!r.ok) { $('decide-error').textContent = answer.detail; return; }
      const mine = packages.find(p => p.id === shown.id); if (mine) { mine.state = answer.state; mine.decisions = answer.decisions.length; }
      d.close(); tick();
    } catch { $('decide-error').textContent = 'The console could not be reached. Nothing was recorded.'; }
    finally { $('decide-send').disabled = false; }
  };
  d.showModal(); $('decide-name').value ? $('decide-comment').focus() : $('decide-name').focus();
}
function log(lines) {
  if (paused) { held.push(...lines); $('pause').textContent = `Resume, ${held.length} new`; return; }
  const box = $('lines');
  for (const l of lines) {
    const bad = /ERROR|CRITICAL|FATAL/.test(l.level), warn = /WARN/.test(l.level), m = l.text.match(/^\S*T(\d\d:\d\d:\d\d)\S*\s+\w+\s+([\s\S]*)$/);
    if (bad) errors++;
    box.append(el('p', bad ? 'bad' : warn ? 'warn' : '', el('time', '', m ? m[1] : ''), el('i', '', l.level.replace('WARNING', 'WARN')), el('span', '', m ? m[2] : l.text)));
  }
  while (box.childElementCount > 500) box.firstChild.remove();
  box.scrollTop = box.scrollHeight;
  $('errors').textContent = errors ? `${errors} ${errors === 1 ? 'error' : 'errors'}` : '';
}
async function openPast(name) {
  const r = await fetch(`/incidents/${name}`); if (!r.ok) return;
  const c = new Case(); c.id = name; (await r.json()).forEach(e => c.add(e)); c.seconds ??= 0;
  past = c; $('past').querySelector('span').textContent = 'You are reading a past report.'; $('list').close(); show();
}
$('back').onclick = () => { past = null; show(); };
$('pause').onclick = () => { paused = !paused; $('pause').setAttribute('aria-pressed', paused); $('pause').textContent = paused ? 'Resume' : 'Pause'; if (!paused) { const l = held; held = []; log(l); } };
$('history').onclick = async () => {
  const items = await (await fetch('/incidents')).json(), ul = $('list').querySelector('ul');
  ul.replaceChildren(...items.map(i => { const b = el('button', '', el('b', i.verdict, cap(words(i.verdict))), el('span', '', i.title), el('b', '', `${Math.round(i.confidence * 100)}%`), el('time', '', new Date(i.at * 1000).toISOString().slice(0, 16).replace('T', ' ')), el('time', '', i.id)); b.lastChild.style.gridColumn = 2; b.onclick = () => openPast(i.id); return el('li', '', b); }));
  if (!items.length) ul.append(el('li', '', el('p', '', 'No finished investigations yet.')));
  $('list').showModal();
};
for (const d of document.querySelectorAll('dialog')) { d.querySelector('.bar button').onclick = () => d.close(); d.onclick = e => { if (e.target === d) d.close(); }; }

const ON = {
  hello() { $('lines').replaceChildren(); errors = 0; held = []; status = ''; id = null; live = new Case(); },
  logs(m) { log(m.lines); },
  logs_reset() { $('lines').replaceChildren(); held = []; errors = 0; $('errors').textContent = ''; },
  watcher(m) { const before = JSON.stringify(watch?.watching); watch = m; queue = m.queue; if (before !== JSON.stringify(m.watching) && !past && status === 'SLEEPING') show(); },
  approvals(m) { packages = m.items; if (!past && status === 'SLEEPING') show(); else tick(); },
  incident(m) { id = m.id; live = new Case(); live.id = id; if (!past) show(); },
  status(m) { status = m.status; if (!past) show(); },
  trace(m) { const had = live.start; follow(() => m.events.forEach(e => live.add(e))); if (!past && (!had || live.final)) show(); },
  live(m) { const n = m.now; if (!n?.doing || n.turn !== live.live?.turn || n.doing !== live.live?.doing) live.liveAt = Date.now(); live.live = n; tick(); }
};
setInterval(tick, 500);
const source = new EventSource('/stream');
source.onmessage = m => { const d = JSON.parse(m.data); ON[d.kind]?.(d); };
source.onerror = () => { status = ''; tick(); };
