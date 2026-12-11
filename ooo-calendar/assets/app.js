/* OOO Calendar: front end. Plain JavaScript, no build step, no external requests. */
(() => {
'use strict';

/* ------------------------------------------------------------------ utilities */
const API = window.OOO_API || 'api/ooo.cgi';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LS = {
  get(k, d) { try { const v = localStorage.getItem('ooo.' + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('ooo.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const EMAIL_RE = /^[^@\s<>"',;()]+@[^@\s<>"',;()]+\.[^@\s<>"',;()]+$/;
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

/* Dates are handled as UTC midnights so daylight saving never shifts a day. */
const fmtCache = new Map();
const D = {
  parse(s) { const [y, m, d] = s.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)); },
  iso(d) { return d.toISOString().slice(0, 10); },
  today() { const n = new Date(); return new Date(Date.UTC(n.getFullYear(), n.getMonth(), n.getDate())); },
  add(d, n) { const r = new Date(d); r.setUTCDate(r.getUTCDate() + n); return r; },
  addMonths(d, n) { return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + n, 1)); },
  diff(a, b) { return Math.round((b - a) / 864e5); },
  som(d) { return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1)); },
  eom(d) { return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)); },
  sow(d) { return D.add(d, -((d.getUTCDay() - S.weekStart + 7) % 7)); },
  fmt(d, o) {
    const k = JSON.stringify(o);
    if (!fmtCache.has(k)) fmtCache.set(k, new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', ...o }));
    return fmtCache.get(k).format(typeof d === 'string' ? D.parse(d) : d);
  },
};
const todayIso = () => D.iso(D.today());

/* ------------------------------------------------------------------ icons */
const ICONS = {
  left: '<path d="M15 18l-6-6 6-6"/>',
  right: '<path d="M9 18l6-6-6-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1.1 0 2-.9 2-2 0-.5-.2-1-.5-1.3-.3-.4-.5-.8-.5-1.3 0-1.1.9-2 2-2h2.4A4.6 4.6 0 0 0 22 9.8C22 6 17.5 3 12 3z"/><circle cx="7.5" cy="11" r="1.2"/><circle cx="10.5" cy="7" r="1.2"/><circle cx="15.5" cy="7.5" r="1.2"/>',
  month: '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 2v4M16 2v4M7 13h2M11 13h2M15 13h2M7 17h2M11 17h2"/>',
  week: '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 9v12M13 9v12M18 9v12"/>',
  team: '<path d="M3 5h8M7 10h11M3 15h6M12 20h9"/>',
  year: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  list: '<path d="M9 6h12M9 12h12M9 18h12"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
  x: '<path d="M18 6L6 18M6 6l12 12"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 11v6M14 11v6"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5M5 21h14"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  link: '<path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1"/><path d="M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"/>',
  keyboard: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  filter: '<path d="M3 5h18l-7 8v6l-4 2v-8z"/>',
  check: '<path d="M5 12l5 5 9-10"/>',
  sparkle: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>',
  alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/>',
  rss: '<path d="M4 11a9 9 0 0 1 9 9M4 4a16 16 0 0 1 16 16"/><circle cx="5" cy="19" r="1"/>',
  calendar: '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 2v4M16 2v4"/>',
  share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17h.01"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
  reply: '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 6 6v4"/>',
};
const icon = (n, cls = '') => `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n] || ''}</svg>`;

/* ------------------------------------------------------------------ themes */
const THEMES = [
  { id: 'space', name: 'Deep Space', emoji: '🪐', tag: 'Plot your orbit.' },
  { id: 'rockets', name: 'Launch Day', emoji: '🚀', tag: 'Book your launch window.' },
  { id: 'science', name: 'Laboratory', emoji: '🧪', tag: 'Rest is part of the experiment.' },
  { id: 'beach', name: 'Beach Day', emoji: '🏖️', tag: "Sun's out, laptop closed." },
  { id: 'coding', name: 'Terminal', emoji: '⌨️', tag: '$ git checkout vacation' },
  { id: 'synthwave', name: 'Synthwave', emoji: '🌆', tag: 'Retro vibes, future plans.' },
  { id: 'aurora', name: 'Aurora', emoji: '🌌', tag: 'Chase the northern lights.' },
  { id: 'mountains', name: 'Alpine', emoji: '🏔️', tag: 'Every summit needs a rest day.' },
  { id: 'ocean', name: 'Deep Sea', emoji: '🐋', tag: 'Dive into some downtime.' },
  { id: 'forest', name: 'Forest', emoji: '🌲', tag: 'Go touch some grass.' },
  { id: 'coffee', name: 'Coffee Break', emoji: '☕', tag: 'Take a proper break.' },
  { id: 'minimal', name: 'Paper', emoji: '📄', tag: 'Clean and simple.' },
  { id: 'midnight', name: 'Midnight', emoji: '🌙', tag: 'Quiet and focused.' },
];

/* ------------------------------------------------------------------ state */
const VIEWS = [
  { id: 'month', label: 'Month', icon: 'month', key: '1' },
  { id: 'week', label: 'Week', icon: 'week', key: '2' },
  { id: 'team', label: 'Team', icon: 'team', key: '3' },
  { id: 'year', label: 'Year', icon: 'year', key: '4' },
  { id: 'list', label: 'List', icon: 'list', key: '5' },
];
const S = {
  cfg: null, types: new Map(), me: LS.get('me', null), identity: '', identitySource: 'browser', isAdmin: false,
  view: 'month', cursor: D.today(), weekStart: 0, weekend: new Set([0, 6]),
  days: {}, years: new Set(), reqs: new Map(), contacts: [],
  hidden: new Set(LS.get('hiddenTypes', [])), mine: LS.get('mineOnly', false), person: null,
  teamAll: LS.get('teamAll', false), listPast: false,
};

/* ------------------------------------------------------------------ api */
async function api(action, { method = 'GET', params = {}, body } = {}) {
  const url = new URL(API, location.href);
  url.searchParams.set('action', action);
  for (const [k, v] of Object.entries(params)) if (v != null && v !== '') url.searchParams.set(k, v);
  const headers = { 'X-Requested-With': 'ooo' };
  if (S.me?.email) headers['X-OOO-User'] = S.me.email;
  if (body) headers['Content-Type'] = 'application/json';
  let res;
  try {
    res = await fetch(url, { method, headers, body: body ? JSON.stringify(body) : undefined, cache: 'no-store', credentials: 'same-origin' });
  } catch (e) {
    throw new Error("Can't reach the calendar server. Check your connection.");
  }
  const ct = res.headers.get('content-type') || '';
  const data = ct.includes('json') ? await res.json().catch(() => ({})) : await res.text();
  if (!res.ok) throw new Error((data && data.error) || `Server returned ${res.status}`);
  return data;
}
const apiUrl = (action, params = {}) => {
  const u = new URL(API, location.href);
  u.searchParams.set('action', action);
  for (const [k, v] of Object.entries(params)) if (v != null && v !== '') u.searchParams.set(k, v);
  return u.href;
};

/* ------------------------------------------------------------------ data */
async function ensureYears(y0, y1) {
  const need = [];
  for (let y = y0; y <= y1; y++) if (!S.years.has(y)) need.push(y);
  if (!need.length) return;
  const from = `${need[0]}-01-01`, to = `${need[need.length - 1]}-12-31`;
  const [cal, list] = await Promise.all([
    api('calendar', { params: { from, to } }),
    api('requests', { params: { from, to } }),
  ]);
  Object.assign(S.days, cal.days);
  for (const r of list.requests) S.reqs.set(r.id, r);
  need.forEach(y => S.years.add(y));
}
async function refresh() {
  if (!S.years.size) return;
  const ys = [...S.years].sort();
  try {
    const list = await api('requests', { params: { from: `${ys[0]}-01-01`, to: `${ys[ys.length - 1]}-12-31` } });
    S.reqs = new Map(list.requests.map(r => [r.id, r]));
    renderView(); renderSidebar();
  } catch { /* stay quiet on background refresh */ }
}
async function loadContacts() {
  try { S.contacts = (await api('contacts')).contacts; } catch { S.contacts = []; }
  $('#contactList').innerHTML = S.contacts.map(c => `<option value="${esc(c.name ? `${c.name} <${c.email}>` : c.email)}">`).join('');
}

const typeOf = id => S.types.get(id) || { id, label: id, emoji: '📌', color: '#64748b' };
const counts = r => typeOf(r.type).counts_as_time_off !== false;
const isMine = r => !!S.me?.email && (r.email.toLowerCase() === S.me.email.toLowerCase());
const canEdit = r => S.cfg.anyone_can_edit || S.isAdmin || (S.me?.email && [r.email, r.created_by].some(e => (e || '').toLowerCase() === S.me.email.toLowerCase()));
function visible(r) {
  if (S.hidden.has(r.type)) return false;
  if (S.mine && !isMine(r)) return false;
  if (S.person && r.email.toLowerCase() !== S.person) return false;
  return true;
}
function between(from, to, all = false) {
  const out = [];
  for (const r of S.reqs.values()) if (r.start <= to && r.end >= from && (all || visible(r))) out.push(r);
  return out.sort((a, b) => a.start.localeCompare(b.start) || b.end.localeCompare(a.end) || a.name.localeCompare(b.name));
}

function dayInfo(iso) {
  const tags = S.days[iso] || [];
  return {
    weekend: S.weekend.has(D.parse(iso).getUTCDay()),
    tags,
    holiday: tags.find(t => t.kind === 'holiday' || t.kind === 'closure'),
    off: tags.find(t => t.kind === 'offday'),
  };
}
const isWorkday = iso => { const i = dayInfo(iso); return !i.weekend && !i.holiday && !i.off; };
function workdays(r, clipFrom, clipTo) {
  let a = r.start, b = r.end;
  if (clipFrom && a < clipFrom) a = clipFrom;
  if (clipTo && b > clipTo) b = clipTo;
  let n = 0;
  for (let d = D.parse(a); D.iso(d) <= b; d = D.add(d, 1)) if (isWorkday(D.iso(d))) n++;
  if (r.half_start && a === r.start && isWorkday(r.start)) n -= 0.5;
  if (r.half_end && r.start !== r.end && b === r.end && isWorkday(r.end)) n -= 0.5;
  return Math.max(0, n);
}
function nextWorkday(iso) {
  let d = D.add(D.parse(iso), 1);
  for (let i = 0; i < 60 && !isWorkday(D.iso(d)); i++) d = D.add(d, 1);
  return D.iso(d);
}

/* People: colour + initials */
function hue(s) { let h = 0; for (const c of (s || '').toLowerCase()) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h % 360; }
function initials(name, email) {
  const src = (name || email || '?').replace(/<.*>/, '').trim();
  const parts = src.split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] || '?') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}
const avatar = (name, email, cls = '') => `<span class="av ${cls}" style="--h:${hue(email || name)}" aria-hidden="true">${esc(initials(name, email))}</span>`;
const nameFor = email => S.contacts.find(c => c.email === email)?.name || [...S.reqs.values()].find(r => r.email === email)?.name || '';

function rangeText(r, opts = { weekday: 'short', month: 'short', day: 'numeric' }) {
  const y = D.parse(r.start).getUTCFullYear() !== D.today().getUTCFullYear() || D.parse(r.end).getUTCFullYear() !== D.parse(r.start).getUTCFullYear();
  const o = y ? { ...opts, year: 'numeric' } : opts;
  if (r.start === r.end) return D.fmt(r.start, o) + (r.half_start ? ' · half day' : '');
  return `${D.fmt(r.start, o)}${r.half_start ? ' (from noon)' : ''} → ${D.fmt(r.end, o)}${r.half_end ? ' (until noon)' : ''}`;
}
const fmtDays = n => `${n % 1 ? n.toFixed(1) : n} working day${n === 1 ? '' : 's'}`;

/* ------------------------------------------------------------------ theme */
function applyTheme(id, save = true) {
  const t = THEMES.find(x => x.id === id) || THEMES[0];
  document.documentElement.dataset.theme = t.id;
  $('#brandMark').textContent = t.emoji;
  $('#appTagline').textContent = t.tag;
  if (save) LS.set('theme', t.id);
  $$('.theme-card').forEach(c => c.setAttribute('aria-checked', String(c.dataset.theme === t.id)));
}
function openThemes() {
  const cur = document.documentElement.dataset.theme;
  $('#themeGrid').innerHTML = THEMES.map(t => `
    <button class="theme-card" data-theme="${t.id}" role="radio" aria-checked="${t.id === cur}">
      <span class="tc-preview"><span class="tc-deco"></span><span class="tc-bar a"></span><span class="tc-bar b"></span><span class="tc-bar c"></span></span>
      <span class="tc-name"><span>${t.emoji}</span>${esc(t.name)}</span>
    </button>`).join('');
  $('#motionToggle').checked = document.documentElement.dataset.motion !== 'off';
  $('#themeDialog').showModal();
}

/* ------------------------------------------------------------------ chrome */
function renderChrome() {
  $$('.ic-slot').forEach(el => { el.outerHTML = icon(el.dataset.icon); });
  $('#prevBtn').innerHTML = icon('left');
  $('#nextBtn').innerHTML = icon('right');
  $('#themeBtn').innerHTML = icon('palette');
  $('#sidebarToggle').innerHTML = icon('menu');
  $$('[data-close], [data-close-drawer]').forEach(b => { if (!b.textContent.trim()) b.innerHTML = icon('x'); });
  $('#viewSwitch').innerHTML = VIEWS.map(v => `<button role="tab" data-view="${v.id}" title="${v.label} (${v.key})">${icon(v.icon)}<span>${v.label}</span></button>`).join('');
}
function renderProfileBtn() {
  const b = $('#profileBtn');
  b.innerHTML = S.me?.email ? avatar(S.me.name, S.me.email) : icon('user');
  b.title = S.me?.email ? `${S.me.name || ''} <${S.me.email}>` : 'Set up your profile';
}

function viewRange() {
  const c = S.cursor;
  switch (S.view) {
    case 'week': { const a = D.sow(c); return [a, D.add(a, 6)]; }
    case 'year': return [new Date(Date.UTC(c.getUTCFullYear(), 0, 1)), new Date(Date.UTC(c.getUTCFullYear(), 11, 31))];
    case 'list': return [D.som(c), D.eom(D.addMonths(c, 11))];
    case 'month': { const a = D.sow(D.som(c)); return [a, D.add(D.sow(D.eom(c)), 6)]; }
    default: return [D.som(c), D.eom(c)];
  }
}
function titleText() {
  const c = S.cursor;
  if (S.view === 'week') {
    const [a, b] = viewRange();
    const sameMonth = a.getUTCMonth() === b.getUTCMonth();
    return `${D.fmt(a, { month: 'short', day: 'numeric' })} – ${D.fmt(b, sameMonth ? { day: 'numeric' } : { month: 'short', day: 'numeric' })}, ${b.getUTCFullYear()}`;
  }
  if (S.view === 'year') return String(c.getUTCFullYear());
  if (S.view === 'list') return `${D.fmt(c, { month: 'short', year: 'numeric' })} onward`;
  return D.fmt(c, { month: 'long', year: 'numeric' });
}
function step(dir) {
  const c = S.cursor;
  if (S.view === 'week') S.cursor = D.add(c, 7 * dir);
  else if (S.view === 'year') S.cursor = new Date(Date.UTC(c.getUTCFullYear() + dir, c.getUTCMonth(), 1));
  else S.cursor = D.addMonths(c, dir);
  render();
}

const HINTS = {
  month: 'Click a day, or drag across days, to request time off. Click a name to see details.',
  week: 'Everyone out this week, day by day. Click a column to add time off.',
  team: 'One row per person. Drag along a row to request a range. The top row counts how many people are out each day.',
  year: 'Darker days have more people out. Click any day to open that month.',
  list: 'Every request from this month on. Use search (Ctrl K) to find older ones.',
};

let renderSeq = 0;
async function render() {
  const seq = ++renderSeq;
  const [a, b] = viewRange();
  $('#rangeTitle').textContent = titleText();
  $$('#viewSwitch button').forEach(btn => btn.setAttribute('aria-selected', String(btn.dataset.view === S.view)));
  document.body.dataset.view = S.view;
  history.replaceState(null, '', `#/${S.view}/${D.iso(S.cursor)}`);
  try {
    await ensureYears(a.getUTCFullYear() - (S.view === 'year' ? 0 : 0), b.getUTCFullYear());
    const t = D.today().getUTCFullYear();
    if (!S.years.has(t)) await ensureYears(t, t);
  } catch (e) {
    if (seq === renderSeq) showError(e);
    return;
  }
  if (seq !== renderSeq) return;
  renderView();
  renderSidebar();
}
function renderView() {
  const el = $('#view');
  const hideHints = LS.get('hideHints', false);
  $('#viewHint').innerHTML = hideHints ? '' : `${icon('sparkle')}<span>${HINTS[S.view]}</span><button class="link" id="hideHints">Got it</button>`;
  const chips = [];
  if (S.person) chips.push(`<button class="filter-chip" data-clear="person">${avatar(nameFor(S.person), S.person, 'xs')}Only ${esc(nameFor(S.person) || S.person)} ${icon('x')}</button>`);
  if (S.mine) chips.push(`<button class="filter-chip" data-clear="mine">Only my time off ${icon('x')}</button>`);
  if (S.hidden.size) chips.push(`<button class="filter-chip" data-clear="types">${S.hidden.size} type${S.hidden.size > 1 ? 's' : ''} hidden ${icon('x')}</button>`);
  if (chips.length) $('#viewHint').innerHTML = `${icon('filter')}<span class="filter-chips">${chips.join('')}</span>`;
  ({ month: renderMonth, week: renderWeek, team: renderTeam, year: renderYear, list: renderList })[S.view](el);
}

function showError(e) {
  $('#view').innerHTML = `<div class="empty big">${icon('alert')}<h3>Couldn't load the calendar</h3><p>${esc(e.message)}</p><button class="btn primary" onclick="location.reload()">Try again</button></div>`;
}

/* ------------------------------------------------------------------ shared view bits */
function dayClasses(iso, extra = '') {
  const i = dayInfo(iso);
  return [extra, i.weekend && 'we', i.holiday && (i.holiday.kind === 'closure' ? 'closure' : 'hol'), i.off && 'off', iso === todayIso() && 'today'].filter(Boolean).join(' ');
}
function dayTags(iso, short = false) {
  return dayInfo(iso).tags.map(t => `<span class="tag ${t.kind}" title="${esc(t.name)}">${t.kind === 'offday' && short ? esc(S.cfg.off_label) : esc(t.name)}</span>`).join('');
}
function weekdayNames(fmt = 'short') {
  const a = D.sow(D.today());
  return Array.from({ length: 7 }, (_, i) => { const d = D.add(a, i); return { name: D.fmt(d, { weekday: fmt }), dow: d.getUTCDay() }; });
}
function outCountMap(from, to) {
  const m = {};
  for (const r of between(from, to)) {
    if (!counts(r)) continue;
    const a = r.start < from ? from : r.start, b = r.end > to ? to : r.end;
    for (let d = D.parse(a); D.iso(d) <= b; d = D.add(d, 1)) {
      const k = D.iso(d);
      (m[k] ||= new Set()).add(r.email.toLowerCase());
    }
  }
  return m;
}
const halfBadge = r => (r.half_start || r.half_end) ? '<span class="half" title="Includes a half day">½</span>' : '';

/* ------------------------------------------------------------------ month view */
function renderMonth(el) {
  const first = D.som(S.cursor), last = D.eom(S.cursor);
  const weeks = [];
  for (let w = D.sow(first); w <= last; w = D.add(w, 7)) weeks.push(w);
  const h = Math.max(320, el.clientHeight || 600);
  const rowH = Math.max(96, (h - 34) / weeks.length);
  const maxLanes = Math.max(2, Math.floor((rowH - 34) / 25));
  const outs = outCountMap(D.iso(weeks[0]), D.iso(D.add(weeks[weeks.length - 1], 6)));
  const alert = S.cfg.staffing_alert || 0;

  let html = `<div class="month" style="--rows:${weeks.length}"><div class="dow">${weekdayNames().map(d => `<div class="${S.weekend.has(d.dow) ? 'we' : ''}">${esc(d.name)}</div>`).join('')}</div><div class="weeks">`;
  for (const ws of weeks) {
    const from = D.iso(ws), to = D.iso(D.add(ws, 6));
    const segs = between(from, to).map(r => ({
      r, s: Math.max(0, D.diff(ws, D.parse(r.start))), e: Math.min(6, D.diff(ws, D.parse(r.end))),
    }));
    const lanes = [];
    for (const g of segs) {
      let lane = lanes.findIndex(end => end < g.s);
      if (lane < 0) lane = lanes.length;
      lanes[lane] = g.e; g.lane = lane;
    }
    const limit = lanes.length > maxLanes ? maxLanes - 1 : maxLanes;
    const hidden = Array(7).fill(0);
    segs.forEach(g => { if (g.lane >= limit) for (let i = g.s; i <= g.e; i++) hidden[i]++; });

    html += `<div class="wk">`;
    for (let i = 0; i < 7; i++) {
      const d = D.add(ws, i), iso = D.iso(d);
      const n = outs[iso]?.size || 0;
      const outside = d.getUTCMonth() !== first.getUTCMonth() ? 'outside' : '';
      html += `<div class="day ${dayClasses(iso, outside)}" data-sel="${iso}" style="grid-column:${i + 1}">
        <div class="day-head"><button class="dnum" data-goto-week="${iso}" title="Open week of ${esc(D.fmt(d, { month: 'long', day: 'numeric' }))}">${d.getUTCDate() === 1 ? esc(D.fmt(d, { month: 'short' })) + ' ' : ''}${d.getUTCDate()}</button>${alert && n >= alert ? `<span class="staff-alert" title="${n} people out">${icon('alert')}${n}</span>` : ''}<span class="tags">${dayTags(iso, true)}</span></div>
      </div>`;
    }
    html += `<div class="lanes" style="--lanes:${limit + 1}">`;
    for (const g of segs) {
      if (g.lane >= limit) continue;
      const t = typeOf(g.r.type);
      const cls = ['bar', g.r.start < from && 'cont-l', g.r.end > to && 'cont-r', g.r.tentative && 'tentative', isMine(g.r) && 'mine'].filter(Boolean).join(' ');
      html += `<button class="${cls}" data-req="${g.r.id}" style="grid-column:${g.s + 1}/${g.e + 2};grid-row:${g.lane + 1};--c:${t.color}" title="${esc(`${g.r.name}: ${t.label}, ${rangeText(g.r)}`)}">
        ${avatar(g.r.name, g.r.email, 'xs')}<span class="nm">${esc(g.r.name)}</span><span class="emo">${t.emoji}</span>${halfBadge(g.r)}</button>`;
    }
    hidden.forEach((n, i) => {
      if (n) html += `<button class="more" data-more="${D.iso(D.add(ws, i))}" style="grid-column:${i + 1};grid-row:${limit + 1}" title="${n} more">+${n}<span class="more-w"> more</span></button>`;
    });
    html += `</div></div>`;
  }
  html += `</div></div>`;
  el.innerHTML = html;
}

/* ------------------------------------------------------------------ week view */
function renderWeek(el) {
  const ws = D.sow(S.cursor);
  const from = D.iso(ws), to = D.iso(D.add(ws, 6));
  const all = between(from, to);
  const people = new Set(all.filter(counts).map(r => r.email.toLowerCase()));
  let html = `<div class="week-sum">${people.size ? `<b>${people.size}</b> ${people.size === 1 ? 'person is' : 'people are'} out at some point this week` : 'Nobody is out this week. Full house! 🎉'}</div><div class="weekcols">`;
  for (let i = 0; i < 7; i++) {
    const d = D.add(ws, i), iso = D.iso(d);
    const list = all.filter(r => r.start <= iso && r.end >= iso);
    html += `<section class="wcol ${dayClasses(iso)}">
      <header><span class="wd">${esc(D.fmt(d, { weekday: 'long' }))}</span><span class="wn">${d.getUTCDate()}</span><span class="tags">${dayTags(iso)}</span></header>
      <div class="wbody" data-sel="${iso}">
        ${list.map(r => {
          const t = typeOf(r.type);
          const idx = D.diff(D.parse(r.start), d) + 1, len = D.diff(D.parse(r.start), D.parse(r.end)) + 1;
          let portion = '';
          if (r.start === r.end && r.half_start) portion = 'Half day';
          else if (iso === r.start && r.half_start) portion = 'From noon';
          else if (iso === r.end && r.half_end) portion = 'Until noon';
          return `<button class="card ${r.tentative ? 'tentative' : ''} ${isMine(r) ? 'mine' : ''}" data-req="${r.id}" style="--c:${t.color}">
            <span class="card-top">${avatar(r.name, r.email)}<span class="who"><b>${esc(r.name)}</b><span>${t.emoji} ${esc(t.label)}</span></span></span>
            <span class="card-meta">${len > 1 ? `<span>Day ${idx} of ${len}</span>` : ''}${portion ? `<span class="pill">${portion}</span>` : ''}${r.tentative ? '<span class="pill">Tentative</span>' : ''}</span>
            ${r.coverage ? `<span class="card-line">Backup: ${esc(r.coverage)}</span>` : ''}
            ${r.note ? `<span class="card-note">${esc(r.note)}</span>` : ''}
          </button>`;
        }).join('') || `<div class="wempty">${dayInfo(iso).weekend ? '' : 'Everyone in'}</div>`}
        <span class="wadd">${icon('plus')} Add</span>
      </div>
    </section>`;
  }
  el.innerHTML = html + '</div>';
}

/* ------------------------------------------------------------------ team timeline */
function renderTeam(el) {
  const a = D.som(S.cursor), b = D.eom(S.cursor);
  const from = D.iso(a), to = D.iso(b);
  const n = D.diff(a, b) + 1;
  const reqs = between(from, to);
  const people = new Map();
  if (S.me?.email && !S.person) people.set(S.me.email.toLowerCase(), S.me.name || S.me.email);
  if (S.teamAll && !S.person && !S.mine) {
    for (const r of S.reqs.values()) people.set(r.email.toLowerCase(), r.name);
  }
  for (const r of reqs) people.set(r.email.toLowerCase(), r.name);
  if (S.mine) for (const k of [...people.keys()]) if (k !== S.me?.email?.toLowerCase()) people.delete(k);
  const order = [...people.entries()].sort((x, y) => (y[0] === S.me?.email?.toLowerCase()) - (x[0] === S.me?.email?.toLowerCase()) || x[1].localeCompare(y[1]));
  const outs = outCountMap(from, to);
  const alert = S.cfg.staffing_alert || 0;
  const maxOut = Math.max(1, ...Object.values(outs).map(s => s.size));
  const cols = `grid-template-columns: var(--name-w) repeat(${n}, minmax(var(--cell-w), 1fr))`;

  let html = `<div class="team-tools"><label class="toggle sm"><input type="checkbox" id="teamAll" ${S.teamAll ? 'checked' : ''}><span class="track"></span><span>Show everyone, even if they're in all month</span></label></div>
  <div class="team-scroll"><div class="team" style="--days:${n}">
    <div class="trow thead" style="${cols}"><div class="tname">${esc(D.fmt(a, { month: 'long' }))}</div>`;
  for (let i = 0; i < n; i++) {
    const d = D.add(a, i), iso = D.iso(d);
    const info = dayInfo(iso);
    html += `<div class="tday ${dayClasses(iso)}" title="${esc([D.fmt(d, { weekday: 'long', month: 'short', day: 'numeric' }), ...info.tags.map(t => t.name)].join(' · '))}"><span>${esc(D.fmt(d, { weekday: 'narrow' }))}</span><b>${d.getUTCDate()}</b></div>`;
  }
  html += `</div><div class="trow tcount" style="${cols}"><div class="tname muted">People out</div>`;
  for (let i = 0; i < n; i++) {
    const iso = D.iso(D.add(a, i));
    const c = outs[iso]?.size || 0;
    html += `<div class="tc ${alert && c >= alert ? 'alert' : ''}" title="${c} out${c ? ': ' + esc([...outs[iso]].map(nameFor).join(', ')) : ''}">${c ? `<span style="--p:${Math.round(25 + 75 * c / maxOut)}%">${c}</span>` : ''}</div>`;
  }
  html += `</div>`;
  if (!order.length) html += `<div class="empty">${icon('calendar')}<h3>Nobody is out in ${esc(D.fmt(a, { month: 'long' }))}</h3><p>Drag across days in a row to add time off.</p></div>`;
  for (const [email, name] of order) {
    const mine = reqs.filter(r => r.email.toLowerCase() === email);
    const lanes = [];
    const segs = mine.map(r => {
      const s = Math.max(0, D.diff(a, D.parse(r.start))), e = Math.min(n - 1, D.diff(a, D.parse(r.end)));
      let lane = lanes.findIndex(x => x < s); if (lane < 0) lane = lanes.length; lanes[lane] = e;
      return { r, s, e, lane };
    });
    const L = Math.max(1, lanes.length);
    const total = mine.filter(counts).reduce((t, r) => t + workdays(r, from, to), 0);
    const me = email === S.me?.email?.toLowerCase();
    html += `<div class="trow tperson ${me ? 'me' : ''}" data-row="${esc(email)}" style="${cols};grid-template-rows:repeat(${L}, var(--lane-h))">
      <div class="tname" style="grid-row:1/${L + 1}">${avatar(name, email)}<span class="tn"><b>${esc(name)}${me ? ' <em>(you)</em>' : ''}</b><span>${total ? fmtDays(total) : '—'}</span></span></div>`;
    for (let i = 0; i < n; i++) {
      const iso = D.iso(D.add(a, i));
      html += `<div class="tcell ${dayClasses(iso)}" data-sel="${iso}" style="grid-column:${i + 2};grid-row:1/${L + 1}"></div>`;
    }
    for (const g of segs) {
      const t = typeOf(g.r.type);
      html += `<button class="bar tbar ${g.r.tentative ? 'tentative' : ''} ${g.r.start < from ? 'cont-l' : ''} ${g.r.end > to ? 'cont-r' : ''}" data-req="${g.r.id}" style="grid-column:${g.s + 2}/${g.e + 3};grid-row:${g.lane + 1};--c:${t.color}" title="${esc(`${t.label}: ${rangeText(g.r)}`)}"><span class="emo">${t.emoji}</span><span class="nm">${esc(t.label)}</span>${halfBadge(g.r)}</button>`;
    }
    html += `</div>`;
  }
  html += `</div></div>`;
  el.innerHTML = html;
  const ti = D.diff(a, D.today());
  if (ti >= 0 && ti < n) {
    const sc = $('.team-scroll', el), cell = $$('.thead .tday', el)[ti];
    if (sc && cell && cell.offsetLeft + cell.offsetWidth > sc.clientWidth) sc.scrollLeft = Math.max(0, cell.offsetLeft - sc.clientWidth / 2);
  }
}

/* ------------------------------------------------------------------ year view */
function renderYear(el) {
  const y = S.cursor.getUTCFullYear();
  const from = `${y}-01-01`, to = `${y}-12-31`;
  const outs = outCountMap(from, to);
  const max = Math.max(1, ...Object.values(outs).map(s => s.size));
  let hol = 0, off = 0;
  for (const [iso, tags] of Object.entries(S.days)) if (iso.startsWith(`${y}-`)) { if (tags.some(t => t.kind !== 'offday')) hol++; else if (tags.length) off++; }
  const reqs = between(from, to);
  const people = new Set(reqs.map(r => r.email.toLowerCase()));
  const totalDays = reqs.filter(counts).reduce((t, r) => t + workdays(r, from, to), 0);
  const busiest = Object.entries(outs).sort((p, q) => q[1].size - p[1].size)[0];

  let html = `<div class="year-stats">
    <div class="stat"><b>${totalDays % 1 ? totalDays.toFixed(1) : totalDays}</b><span>working days off, whole team</span></div>
    <div class="stat"><b>${people.size}</b><span>people with time off</span></div>
    <div class="stat"><b>${hol}</b><span>holidays &amp; closures</span></div>
    ${S.cfg.off_enabled ? `<div class="stat"><b>${off}</b><span>${esc(S.cfg.off_label)}s</span></div>` : ''}
    ${busiest ? `<div class="stat"><b>${esc(D.fmt(busiest[0], { month: 'short', day: 'numeric' }))}</b><span>busiest day (${busiest[1].size} out)</span></div>` : ''}
  </div><div class="year">`;
  const wn = weekdayNames('narrow');
  for (let m = 0; m < 12; m++) {
    const first = new Date(Date.UTC(y, m, 1)), last = D.eom(first);
    html += `<section class="ymonth"><button class="ytitle" data-goto-month="${D.iso(first)}">${esc(D.fmt(first, { month: 'long' }))}</button><div class="ygrid">${wn.map(d => `<span class="ydow">${esc(d.name)}</span>`).join('')}`;
    const lead = (first.getUTCDay() - S.weekStart + 7) % 7;
    for (let i = 0; i < lead; i++) html += '<span></span>';
    for (let d = first; d <= last; d = D.add(d, 1)) {
      const iso = D.iso(d), c = outs[iso]?.size || 0;
      const info = dayInfo(iso);
      const tip = [D.fmt(d, { weekday: 'short', month: 'short', day: 'numeric' }), ...info.tags.map(t => t.name), c ? `${c} out: ${[...outs[iso]].map(nameFor).join(', ')}` : ''].filter(Boolean).join('\n');
      html += `<button class="yd ${dayClasses(iso)} ${c ? 'has' : ''}" data-goto-month="${iso}" style="--p:${c ? Math.round(30 + 70 * c / max) : 0}%" title="${esc(tip)}">${d.getUTCDate()}</button>`;
    }
    html += `</div></section>`;
  }
  el.innerHTML = html + `</div>`;
}

/* ------------------------------------------------------------------ list view */
function renderList(el) {
  const [a, b] = viewRange();
  const from = S.listPast ? `${a.getUTCFullYear() - 1}-01-01` : D.iso(a), to = D.iso(b);
  const reqs = between(from, to);
  let html = `<div class="list-tools"><label class="toggle sm"><input type="checkbox" id="listPast" ${S.listPast ? 'checked' : ''}><span class="track"></span><span>Include last year</span></label><span class="spacer"></span><span class="muted">${plural(reqs.length, 'request')}</span></div>`;
  if (!reqs.length) html += `<div class="empty big">${icon('calendar')}<h3>Nothing planned yet</h3><p>Everybody's around. Book something nice!</p><button class="btn primary" data-new>${icon('plus')} Request time off</button></div>`;
  let cur = '';
  for (const r of reqs) {
    const m = r.start < from ? from.slice(0, 7) : r.start.slice(0, 7);
    if (m !== cur) { cur = m; html += `<h3 class="list-month">${esc(D.fmt(m + '-01', { month: 'long', year: 'numeric' }))}</h3>`; }
    const t = typeOf(r.type);
    const s = D.parse(r.start), e = D.parse(r.end);
    html += `<button class="lrow ${r.tentative ? 'tentative' : ''} ${r.end < todayIso() ? 'past' : ''}" data-req="${r.id}" style="--c:${t.color}">
      <span class="ldate"><b>${s.getUTCDate()}${r.start !== r.end ? `–${e.getUTCMonth() !== s.getUTCMonth() ? esc(D.fmt(e, { month: 'short' })) + ' ' : ''}${e.getUTCDate()}` : ''}</b><span>${esc(D.fmt(s, { weekday: 'short' }))}${r.start !== r.end ? '–' + esc(D.fmt(e, { weekday: 'short' })) : ''}</span></span>
      ${avatar(r.name, r.email)}
      <span class="lmain"><b>${esc(r.name)}</b><span>${esc(rangeText(r))}${r.note ? ' · ' + esc(r.note) : ''}</span></span>
      <span class="ltype">${t.emoji} ${esc(t.label)}${r.tentative ? ' · tentative' : ''}</span>
      <span class="ldays">${counts(r) ? fmtDays(workdays(r)) : '—'}</span>
      <span class="lnotify" title="${esc(r.notify.join(', '))}">${r.notify.length ? icon('mail') + r.notify.length : ''}</span>
    </button>`;
  }
  el.innerHTML = html;
}

/* ------------------------------------------------------------------ sidebar */
let miniCursor = null;
function renderSidebar() {
  renderMini();
  const t = todayIso();
  const outNow = between(t, t, true).filter(r => counts(r) && !S.hidden.has(r.type));
  $('#outToday').innerHTML = `<h3>Out today <span class="count">${outNow.length}</span></h3>` + (outNow.length
    ? `<ul class="people">${outNow.map(r => { const ty = typeOf(r.type); return `<li><button data-req="${r.id}">${avatar(r.name, r.email)}<span><b>${esc(r.name)}</b><span>${ty.emoji} back ${esc(D.fmt(r.half_end && r.end === t ? t : nextWorkday(r.end), { weekday: 'short', month: 'short', day: 'numeric' }))}${r.half_end && r.end === t ? ' pm' : ''}</span></span></button></li>`; }).join('')}</ul>`
    : `<p class="muted small">${isWorkday(t) ? 'Everyone is in today.' : `It's ${esc(dayInfo(t).holiday?.name || dayInfo(t).off?.name || 'the weekend')}. Enjoy!`}</p>`);

  const soonEnd = D.iso(D.add(D.today(), 21));
  const soon = between(D.iso(D.add(D.today(), 1)), soonEnd, true).filter(r => r.start > t && !S.hidden.has(r.type)).slice(0, 6);
  const nextHol = Object.entries(S.days).filter(([iso, tags]) => iso > t && tags.some(x => x.kind !== 'offday')).sort()[0];
  $('#upcoming').innerHTML = `<h3>Coming up</h3>` + (soon.length
    ? `<ul class="people">${soon.map(r => `<li><button data-req="${r.id}">${avatar(r.name, r.email)}<span><b>${esc(r.name)}</b><span>${typeOf(r.type).emoji} ${esc(rangeText(r, { month: 'short', day: 'numeric' }))}</span></span></button></li>`).join('')}</ul>`
    : '<p class="muted small">Nothing in the next 3 weeks.</p>')
    + (nextHol ? `<div class="next-hol">${icon('sparkle')}<span>Next holiday: <b>${esc(nextHol[1].find(x => x.kind !== 'offday').name)}</b>, ${esc(D.fmt(nextHol[0], { weekday: 'short', month: 'short', day: 'numeric' }))} <span class="muted">(in ${D.diff(D.today(), D.parse(nextHol[0]))} days)</span></span></div>` : '');

  const y = D.today().getUTCFullYear();
  if (S.me?.email) {
    const mine = [...S.reqs.values()].filter(r => isMine(r) && r.end >= `${y}-01-01` && r.start <= `${y}-12-31` && counts(r));
    const byType = {};
    let total = 0, taken = 0;
    for (const r of mine) {
      const n = workdays(r, `${y}-01-01`, `${y}-12-31`);
      total += n; byType[r.type] = (byType[r.type] || 0) + n;
      taken += r.start <= t ? workdays(r, `${y}-01-01`, t < r.end ? t : r.end) : 0;
    }
    const nextMine = [...S.reqs.values()].filter(r => isMine(r) && r.start > t).sort((p, q) => p.start.localeCompare(q.start))[0];
    $('#myStats').innerHTML = `<h3>Your ${y}</h3><div class="mystat"><b>${total % 1 ? total.toFixed(1) : total}</b><span>working days booked<br><span class="muted">${taken % 1 ? taken.toFixed(1) : taken} taken so far</span></span></div>
      ${Object.keys(byType).length ? `<div class="stack">${Object.entries(byType).map(([k, v]) => `<span style="--c:${typeOf(k).color};flex:${v}" title="${esc(typeOf(k).label)}: ${v}"></span>`).join('')}</div>` : ''}
      ${nextMine ? `<button class="next-mine" data-req="${nextMine.id}">${typeOf(nextMine.type).emoji} Next up: <b>${esc(D.fmt(nextMine.start, { month: 'short', day: 'numeric' }))}</b> <span class="muted">in ${D.diff(D.today(), D.parse(nextMine.start))} days</span></button>` : `<button class="next-mine" data-new>${icon('plus')} Nothing booked yet. Plan something?</button>`}`;
  } else {
    $('#myStats').innerHTML = `<h3>Your time off</h3><button class="next-mine" id="setupProfile">${icon('user')} Tell us who you are to see your totals</button>`;
  }

  const types = S.cfg.types;
  $('#legend').innerHTML = `<h3>Types &amp; filters</h3>
    <div class="type-filters">${types.map(ty => `<label class="tf" style="--c:${ty.color}"><input type="checkbox" data-type-toggle="${ty.id}" ${S.hidden.has(ty.id) ? '' : 'checked'}><span class="sw"></span>${ty.emoji} ${esc(ty.label)}</label>`).join('')}</div>
    <label class="toggle sm"><input type="checkbox" id="mineOnly" ${S.mine ? 'checked' : ''}><span class="track"></span><span>Only my time off</span></label>
    <h3 class="mt">Shading</h3>
    <div class="shade-legend">
      <span><i class="sw we"></i>Weekend</span><span><i class="sw hol"></i>Holiday</span>
      ${S.cfg.off_enabled ? `<span><i class="sw off"></i>${esc(S.cfg.off_label)}</span>` : ''}<span><i class="sw closure"></i>Office closed</span>
      <span><i class="sw tent"></i>Tentative</span>
    </div>
    <div class="side-links"><button class="link" id="shareBtn">${icon('rss')} Subscribe &amp; export</button><button class="link" id="helpBtn">${icon('keyboard')} Shortcuts</button></div>`;
}

function renderMini() {
  const c = miniCursor || D.som(S.cursor);
  const first = D.som(c), last = D.eom(c);
  const [va, vb] = viewRange();
  const outs = outCountMap(D.iso(D.sow(first)), D.iso(D.add(D.sow(last), 6)));
  let html = `<div class="mini-head"><button class="icon-btn sm" data-mini="-1" aria-label="Previous month">${icon('left')}</button><b>${esc(D.fmt(first, { month: 'long', year: 'numeric' }))}</b><button class="icon-btn sm" data-mini="1" aria-label="Next month">${icon('right')}</button></div><div class="mini-grid">`;
  html += weekdayNames('narrow').map(d => `<span class="mdow">${esc(d.name)}</span>`).join('');
  for (let d = D.sow(first); d <= D.add(D.sow(last), 6); d = D.add(d, 1)) {
    const iso = D.iso(d);
    const inView = S.view === 'week' && d >= va && d <= vb;
    const n = outs[iso]?.size || 0;
    html += `<button class="md ${dayClasses(iso, d.getUTCMonth() !== first.getUTCMonth() ? 'outside' : '')} ${inView ? 'inview' : ''}" data-goto="${iso}" title="${n ? n + ' out' : ''}">${d.getUTCDate()}${n ? `<i class="dot" style="--n:${Math.min(n, 3)}"></i>` : ''}</button>`;
  }
  $('#miniCal').innerHTML = html + '</div>';
}

/* ------------------------------------------------------------------ popovers */
const pop = () => $('#popover');
let popAnchor = null;
function showPopover(html, anchor) {
  const p = pop();
  p.innerHTML = html;
  p.hidden = false;
  popAnchor = anchor;
  const r = anchor.getBoundingClientRect();
  const pw = p.offsetWidth, ph = p.offsetHeight;
  let x = r.left + Math.min(r.width, 60) - 20, y = r.bottom + 8;
  if (x + pw > innerWidth - 12) x = innerWidth - pw - 12;
  if (x < 12) x = 12;
  if (y + ph > innerHeight - 12) y = Math.max(12, r.top - ph - 8);
  p.style.left = x + 'px'; p.style.top = y + 'px';
  p.classList.remove('in'); void p.offsetWidth; p.classList.add('in');
  $('button, a', p)?.focus({ preventScroll: true });
}
function hidePopover() { pop().hidden = true; popAnchor = null; }

function reqPopover(r, anchor) {
  const t = typeOf(r.type);
  const ed = canEdit(r);
  const others = between(r.start, r.end).filter(x => x.id !== r.id && counts(x) && x.email !== r.email);
  showPopover(`
    <div class="pop-head" style="--c:${t.color}"><span class="pop-type">${t.emoji} ${esc(t.label)}${r.tentative ? ' · Tentative' : ''}</span><button class="icon-btn sm" data-pop-close aria-label="Close">${icon('x')}</button></div>
    <div class="pop-body">
      <div class="pop-who">${avatar(r.name, r.email, 'lg')}<div><b>${esc(r.name)}</b><a href="mailto:${esc(r.email)}">${esc(r.email)}</a></div></div>
      <div class="pop-when">${icon('calendar')}<div><b>${esc(rangeText(r))}</b><span>${counts(r) ? fmtDays(workdays(r)) + ' · ' : ''}back ${esc(D.fmt(r.half_end ? r.end : nextWorkday(r.end), { weekday: 'long', month: 'short', day: 'numeric' }))}${r.half_end ? ' afternoon' : ''}</span></div></div>
      ${r.coverage ? `<div class="pop-line">${icon('shield')}<span>Backup: <b>${esc(r.coverage)}</b></span></div>` : ''}
      ${r.note ? `<div class="pop-note">${esc(r.note)}</div>` : ''}
      ${r.notify.length ? `<div class="pop-line">${icon('mail')}<span>Notified: ${r.notify.map(e => esc(nameFor(e) || e)).join(', ')}</span></div>` : ''}
      ${others.length ? `<div class="pop-line muted">${icon('team')}<span>Also out: ${[...new Set(others.map(o => o.name))].slice(0, 5).map(esc).join(', ')}</span></div>` : ''}
    </div>
    <div class="pop-actions">
      ${ed ? `<button class="btn sm primary" data-edit="${r.id}">${icon('edit')} Edit</button>` : ''}
      <button class="btn sm ghost" data-autoreply="${r.id}" title="Copy an out-of-office auto-reply">${icon('reply')} Auto-reply</button>
      <a class="btn sm ghost" href="${esc(apiUrl('ics', { id: r.id, download: 1 }))}" download title="Add to your calendar (.ics)">${icon('download')} .ics</a>
      <button class="btn sm ghost" data-person="${esc(r.email.toLowerCase())}" title="Show only ${esc(r.name)}">${icon('filter')}</button>
      ${ed ? `<button class="btn sm ghost danger" data-delete="${r.id}" title="Cancel this time off">${icon('trash')}</button>` : ''}
    </div>`, anchor);
}

function dayPopover(iso, anchor) {
  const list = between(iso, iso);
  const info = dayInfo(iso);
  showPopover(`
    <div class="pop-head"><span class="pop-type">${esc(D.fmt(iso, { weekday: 'long', month: 'long', day: 'numeric' }))}</span><button class="icon-btn sm" data-pop-close aria-label="Close">${icon('x')}</button></div>
    <div class="pop-body">${info.tags.length ? `<div class="tags">${dayTags(iso)}</div>` : ''}
      <ul class="people">${list.map(r => `<li><button data-req="${r.id}">${avatar(r.name, r.email)}<span><b>${esc(r.name)}</b><span>${typeOf(r.type).emoji} ${esc(typeOf(r.type).label)}</span></span></button></li>`).join('')}</ul>
    </div>
    <div class="pop-actions"><button class="btn sm primary" data-new-on="${iso}">${icon('plus')} Add time off</button></div>`, anchor);
}

function autoReply(r) {
  const back = r.half_end ? r.end : nextWorkday(r.end);
  const o = { weekday: 'long', month: 'long', day: 'numeric' };
  const lines = [
    'Hello,',
    '',
    r.start === r.end
      ? `Thank you for your email. I'm out of the office on ${D.fmt(r.start, o)}${r.half_start ? ' (half day)' : ''} with limited access to email.`
      : `Thank you for your email. I'm out of the office from ${D.fmt(r.start, o)} through ${D.fmt(r.end, o)} with limited access to email.`,
    `I'll be back on ${D.fmt(back, o)}${r.half_end ? ' (afternoon)' : ''} and will reply as soon as I can.`,
  ];
  if (r.coverage) lines.push('', `If it's urgent, please contact ${r.coverage}.`);
  lines.push('', 'Thanks,', r.name);
  return lines.join('\n');
}
async function copyText(text, label = 'Copied to clipboard') {
  try { await navigator.clipboard.writeText(text); toast(label, 'ok'); }
  catch {
    const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); toast(label, 'ok'); } catch { toast("Couldn't copy. Select the text manually.", 'warn'); }
    ta.remove();
  }
}

/* ------------------------------------------------------------------ toasts */
function toast(msg, kind = 'info', action) {
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  el.innerHTML = `${icon(kind === 'ok' ? 'check' : kind === 'warn' ? 'alert' : 'sparkle')}<span>${esc(msg)}</span>`;
  if (action) {
    const b = document.createElement('button'); b.className = 'link'; b.textContent = action.label;
    b.onclick = () => { action.run(); el.remove(); }; el.appendChild(b);
  }
  $('#toasts').appendChild(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 300); }, kind === 'warn' ? 7000 : 4000);
}

/* ------------------------------------------------------------------ request drawer */
const F = { editing: null, notify: [], remembered: [], sugIdx: -1 };
async function openForm(pre = {}) {
  hidePopover();
  if (!S.me?.email) { openProfile(true, () => openForm(pre)); return; }
  const r = pre.id ? S.reqs.get(pre.id) : null;
  F.editing = r || null;
  const t = todayIso();
  const lastType = LS.get('lastType', S.cfg.types[0].id);
  const v = r ? { ...r } : {
    name: S.me.name || '', email: S.me.email || '', type: S.types.has(lastType) ? lastType : S.cfg.types[0].id,
    start: pre.start || t, end: pre.end || pre.start || t, half_start: false, half_end: false, tentative: false, note: '', coverage: '',
  };
  $('#drawerEyebrow').textContent = r ? 'Editing request' : 'New request';
  $('#drawerTitle').textContent = r ? `${r.name}'s time off` : 'Request time off';
  $('#saveLabel').textContent = r ? 'Save changes' : 'Save request';
  $('#deleteBtn').hidden = !r;
  $('#typeGrid').innerHTML = S.cfg.types.map(ty => `<label class="type-card" style="--c:${ty.color}"><input type="radio" name="type" value="${esc(ty.id)}" ${ty.id === v.type ? 'checked' : ''}><span class="emo">${ty.emoji}</span><span class="tl">${esc(ty.label)}</span></label>`).join('');
  $('#fStart').value = v.start; $('#fEnd').value = v.end;
  $('#fName').value = v.name; $('#fEmail').value = v.email;
  $('#fCoverage').value = v.coverage; $('#fNote').value = v.note;
  $('#fTentative').checked = !!v.tentative;
  $('#fSendEmail').checked = S.cfg.notifications_enabled;
  $('#fSendEmail').disabled = !S.cfg.notifications_enabled;
  $('#fSendEmail').closest('label').title = S.cfg.notifications_enabled ? '' : 'Email is turned off on the server';
  $('#alwaysNotify').innerHTML = S.cfg.always_notify.length ? `${icon('mail')} Also always notified: ${S.cfg.always_notify.map(esc).join(', ')}` : '';
  F.half = { start: !!v.half_start, end: !!v.half_end };
  renderQuickDates();
  renderHalf();
  F.notify = r ? [...r.notify] : [];
  F.remembered = [];
  renderChips();
  if (!r) {
    $('#notifyHint').textContent = '';
    let last = LS.get('lastNotify', []);
    try { const p = await api('prefs', { params: { email: S.me.email } }); if (p.last_notify?.length) last = p.last_notify; } catch { /* fall back to local copy */ }
    if (!F.editing && last.length && !F.notify.length) { F.notify = [...last]; F.remembered = [...last]; renderChips(); }
  }
  updateSummary();
  const dr = $('#drawer');
  $('#drawerScrim').hidden = false; dr.hidden = false;
  requestAnimationFrame(() => { dr.classList.add('open'); $('#drawerScrim').classList.add('open'); });
  setTimeout(() => ($(`#typeGrid input:checked`) || $('#typeGrid input'))?.focus(), 60);
}
function closeForm() {
  const dr = $('#drawer');
  dr.classList.remove('open'); $('#drawerScrim').classList.remove('open');
  setTimeout(() => { dr.hidden = true; $('#drawerScrim').hidden = true; }, 220);
  $('#notifySuggest').hidden = true;
}
const drawerOpen = () => !$('#drawer').hidden;

function renderQuickDates() {
  const t = D.today();
  const fri = D.add(t, (5 - t.getUTCDay() + 7) % 7);
  const mon = D.add(t, ((1 - t.getUTCDay() + 7) % 7) || 7);
  const opts = [['Today', t, t], ['Tomorrow', D.add(t, 1), D.add(t, 1)], [t.getUTCDay() === 5 ? 'Today (Fri)' : 'This Friday', fri, fri], ['Next week', mon, D.add(mon, 4)]];
  $('#quickDates').innerHTML = opts.filter((o, i) => !(i === 2 && o[1].getTime() === t.getTime())).map(([l, a, b]) => `<button type="button" class="chip-btn" data-qa="${D.iso(a)}" data-qb="${D.iso(b)}">${l}</button>`).join('');
}
function renderHalf() {
  const single = $('#fStart').value === $('#fEnd').value;
  $('#halfRow').innerHTML = single
    ? `<label class="toggle sm"><input type="checkbox" data-half="start" ${F.half.start ? 'checked' : ''}><span class="track"></span><span>Half day</span></label>`
    : `<label class="toggle sm"><input type="checkbox" data-half="start" ${F.half.start ? 'checked' : ''}><span class="track"></span><span>Leaving at noon on the first day</span></label>
       <label class="toggle sm"><input type="checkbox" data-half="end" ${F.half.end ? 'checked' : ''}><span class="track"></span><span>Back at noon on the last day</span></label>`;
}
function formValue() {
  return {
    type: $('#typeGrid input:checked')?.value,
    start: $('#fStart').value, end: $('#fEnd').value || $('#fStart').value,
    half_start: F.half.start, half_end: $('#fStart').value !== $('#fEnd').value && F.half.end,
    name: $('#fName').value.trim(), email: $('#fEmail').value.trim(),
    coverage: $('#fCoverage').value.trim(), note: $('#fNote').value.trim(),
    tentative: $('#fTentative').checked, notify: [...F.notify], send_email: $('#fSendEmail').checked,
  };
}
const updateSummary = debounce(async () => {
  const v = formValue();
  const box = $('#fSummary');
  if (!v.start || !v.end) { box.innerHTML = ''; return; }
  if (v.end < v.start) { box.innerHTML = `<div class="sum-warn">${icon('alert')} The last day is before the first day.</div>`; return; }
  try { await ensureYears(+v.start.slice(0, 4), +v.end.slice(0, 4)); } catch { /* summary is best-effort */ }
  const n = workdays(v);
  const len = D.diff(D.parse(v.start), D.parse(v.end)) + 1;
  const skipped = { we: 0, hol: [], off: 0 };
  for (let d = D.parse(v.start); D.iso(d) <= v.end; d = D.add(d, 1)) {
    const i = dayInfo(D.iso(d));
    if (i.holiday) skipped.hol.push(i.holiday.name); else if (i.off) skipped.off++; else if (i.weekend) skipped.we++;
  }
  const others = between(v.start, v.end, true).filter(r => r.id !== F.editing?.id && counts(r) && r.email.toLowerCase() !== v.email.toLowerCase());
  const names = [...new Set(others.map(r => r.name))];
  const outs = outCountMap(v.start, v.end);
  const alert = S.cfg.staffing_alert || 0;
  const tight = alert ? Object.entries(outs).filter(([, s]) => s.size + 1 > alert && !s.has(v.email.toLowerCase())).map(([d]) => d) : [];
  const ty = typeOf(v.type);
  box.style.setProperty('--c', ty.color);
  box.innerHTML = `<div class="sum-main"><b>${n % 1 ? n.toFixed(1) : n}</b><span>${counts(v) ? `working day${n === 1 ? '' : 's'} off` : `working day${n === 1 ? '' : 's'} (not counted as time off)`}<small>${esc(rangeText(v))} · ${plural(len, 'calendar day')}</small></span></div>
    ${skipped.hol.length || skipped.off || skipped.we ? `<div class="sum-free">${skipped.hol.map(h => `<span class="tag holiday">🎉 ${esc(h)}</span>`).join('')}${skipped.off ? `<span class="tag offday">${skipped.off} × ${esc(S.cfg.off_label)}</span>` : ''}${skipped.we ? `<span class="tag">${plural(skipped.we, 'weekend day')}</span>` : ''}<span class="muted">don't count</span></div>` : ''}
    ${names.length ? `<div class="sum-also">${icon('team')} Also out: ${names.slice(0, 6).map(esc).join(', ')}${names.length > 6 ? ` +${names.length - 6}` : ''}</div>` : ''}
    ${tight.length ? `<div class="sum-warn">${icon('alert')} ${alert}+ people would be out on ${tight.slice(0, 3).map(d => esc(D.fmt(d, { month: 'short', day: 'numeric' }))).join(', ')}${tight.length > 3 ? '…' : ''}. You can still book it, just a heads-up.</div>` : ''}`;
}, 60);

function addNotify(raw) {
  let added = 0, bad = [];
  for (let part of String(raw).split(/[,;\n]+/)) {
    part = part.trim();
    if (!part) continue;
    const m = part.match(/<([^>]+)>/);
    let e = (m ? m[1] : part).trim().toLowerCase();
    if (!e.includes('@')) {
      const byName = S.contacts.find(c => c.name && c.name.toLowerCase() === e);
      if (byName) e = byName.email;
      else if (S.cfg.email_domain && /^[a-z0-9._-]+$/i.test(e)) e = `${e}@${S.cfg.email_domain.replace(/^@/, '')}`;
    }
    if (!EMAIL_RE.test(e)) { bad.push(part); continue; }
    if (!F.notify.includes(e)) { F.notify.push(e); added++; }
  }
  if (bad.length) { toast(`"${bad[0]}" isn't a valid email address`, 'warn'); $('#notifyBox').classList.add('shake'); setTimeout(() => $('#notifyBox').classList.remove('shake'), 400); }
  if (added) renderChips();
  return !bad.length;
}
function renderChips() {
  const box = $('#notifyBox'), input = $('#notifyInput');
  $$('.chip', box).forEach(c => c.remove());
  for (const e of F.notify) {
    const n = nameFor(e);
    const c = document.createElement('span');
    c.className = 'chip';
    c.innerHTML = `${avatar(n, e, 'xs')}<span title="${esc(e)}">${esc(n || e)}</span><button type="button" data-rm="${esc(e)}" aria-label="Remove ${esc(e)}">${icon('x')}</button>`;
    box.insertBefore(c, input);
  }
  input.placeholder = F.notify.length ? 'Add another…' : 'Type a name or email, press Enter';
  const same = F.remembered.length && F.remembered.length === F.notify.length && F.remembered.every((e, i) => e === F.notify[i]);
  $('#notifyHint').innerHTML = same
    ? `${icon('sparkle')} Remembered from last time · <button type="button" class="link" id="clearNotify">Clear</button>`
    : (F.notify.length ? `${F.notify.length} ${F.notify.length === 1 ? 'person' : 'people'}` : '');
}
function renderSuggest() {
  const q = $('#notifyInput').value.trim().toLowerCase();
  const box = $('#notifySuggest');
  if (!q) { box.hidden = true; F.sugIdx = -1; return; }
  const items = S.contacts.filter(c => !F.notify.includes(c.email) && c.email !== S.me?.email?.toLowerCase() && (c.email.includes(q) || (c.name || '').toLowerCase().includes(q))).slice(0, 6)
    .map(c => ({ email: c.email, name: c.name }));
  if (!q.includes('@') && S.cfg.email_domain && /^[a-z0-9._-]+$/i.test(q)) {
    const e = `${q}@${S.cfg.email_domain.replace(/^@/, '')}`;
    if (!items.some(i => i.email === e) && !F.notify.includes(e)) items.push({ email: e, name: '', fresh: true });
  }
  if (!items.length) { box.hidden = true; F.sugIdx = -1; return; }
  F.sugIdx = Math.min(Math.max(F.sugIdx, 0), items.length - 1);
  box.innerHTML = items.map((c, i) => `<button type="button" role="option" class="${i === F.sugIdx ? 'active' : ''}" data-pick="${esc(c.email)}">${avatar(c.name, c.email, 'xs')}<b>${esc(c.name || c.email)}</b>${c.name ? `<span>${esc(c.email)}</span>` : c.fresh ? '<span>add</span>' : ''}</button>`).join('');
  box.hidden = false;
}

async function submitForm(ev) {
  ev?.preventDefault();
  const pending = $('#notifyInput').value.trim();
  if (pending && !addNotify(pending)) return;
  $('#notifyInput').value = '';
  const v = formValue();
  const problems = [];
  if (!v.type) problems.push('pick a type');
  if (!v.start) problems.push('choose a first day');
  if (v.end < v.start) problems.push('fix the dates');
  if (!v.name) problems.push('enter your name');
  if (!EMAIL_RE.test(v.email)) problems.push('enter a valid email');
  if (problems.length) { toast(`Almost there. Please ${problems.join(', ')}.`, 'warn'); return; }
  const btn = $('#saveBtn'); btn.disabled = true; btn.classList.add('busy');
  try {
    const res = F.editing
      ? await api('update', { method: 'POST', body: { id: F.editing.id, ...v } })
      : await api('create', { method: 'POST', body: v });
    S.reqs.set(res.request.id, res.request);
    LS.set('lastNotify', v.notify); LS.set('lastType', v.type);
    if (!S.me.name && v.email.toLowerCase() === S.me.email.toLowerCase()) { S.me.name = v.name; LS.set('me', S.me); renderProfileBtn(); }
    for (const e of v.notify) if (!S.contacts.some(c => c.email === e)) S.contacts.push({ email: e, name: '' });
    closeForm();
    await render();
    flash(res.request.id);
    notifyToast(F.editing ? 'Changes saved' : 'Time off booked', res.notification);
  } catch (e) {
    toast(e.message, 'warn');
  } finally { btn.disabled = false; btn.classList.remove('busy'); }
}
function notifyToast(prefix, n) {
  if (!n) return toast(prefix, 'ok');
  if (n.sent) toast(`${prefix}. Emailed ${n.recipients.length} ${n.recipients.length === 1 ? 'person' : 'people'}.`, 'ok');
  else if (n.error) toast(`${prefix}, but the email failed: ${n.error}`, 'warn');
  else toast(`${prefix}.`, 'ok');
}
function flash(id) {
  requestAnimationFrame(() => $$(`[data-req="${CSS.escape(id)}"]`, $('#view')).forEach(el => { el.classList.add('flash'); el.scrollIntoView({ block: 'nearest', inline: 'nearest' }); setTimeout(() => el.classList.remove('flash'), 2200); }));
}

let pendingDelete = null;
function askDelete(id) {
  const r = S.reqs.get(id); if (!r) return;
  pendingDelete = id;
  hidePopover();
  $('#confirmText').textContent = `${r.name}: ${typeOf(r.type).label}, ${rangeText(r)}.`;
  $('#confirmNotify').checked = r.notify.length > 0 && S.cfg.notifications_enabled;
  $('#confirmNotify').closest('label').hidden = !S.cfg.notifications_enabled;
  $('#confirmDialog').showModal();
}
async function doDelete() {
  const id = pendingDelete; if (!id) return;
  $('#confirmDialog').close();
  try {
    const res = await api('delete', { method: 'POST', body: { id, send_email: $('#confirmNotify').checked } });
    S.reqs.delete(id);
    if (drawerOpen()) closeForm();
    renderView(); renderSidebar();
    notifyToast('Time off cancelled', res.notification);
  } catch (e) { toast(e.message, 'warn'); }
}

/* ------------------------------------------------------------------ profile */
let afterProfile = null;
function openProfile(first = false, then = null) {
  afterProfile = then;
  $('#profileTitle').textContent = first ? 'Welcome! Who are you?' : 'Your profile';
  $('#profileLead').hidden = !first;
  $('#tips').hidden = !first;
  $('#pName').value = S.me?.name || '';
  $('#pEmail').value = S.me?.email || S.identity || '';
  $('#pEmail').readOnly = S.identitySource === 'server' && !!S.identity;
  $('#pWeekStart').value = String(S.weekStart);
  $('#pDefaultView').value = LS.get('defaultView', 'month');
  $('#profileCancel').textContent = first ? 'Later' : 'Cancel';
  $('#profileDialog').showModal();
  setTimeout(() => (S.me?.name ? $('#profileSave') : $('#pName')).focus(), 50);
}
async function saveProfile() {
  const name = $('#pName').value.trim(), email = $('#pEmail').value.trim().toLowerCase();
  if (!name || !EMAIL_RE.test(email)) { toast('Please enter your name and a valid email', 'warn'); return false; }
  S.me = { name, email };
  LS.set('me', S.me);
  const ws = +$('#pWeekStart').value;
  if (ws !== S.weekStart) { S.weekStart = ws; LS.set('weekStart', ws); }
  LS.set('defaultView', $('#pDefaultView').value);
  renderProfileBtn();
  try { const b = await api('bootstrap'); S.isAdmin = b.is_admin; } catch { /* ignore */ }
  renderView(); renderSidebar();
  toast(`Hi ${name.split(' ')[0]}! You're all set.`, 'ok');
  const t = afterProfile; afterProfile = null; if (t) t();
  return true;
}

/* ------------------------------------------------------------------ share dialog */
function openShare() {
  const all = apiUrl('ics'), mine = S.me?.email ? apiUrl('ics', { email: S.me.email }) : '';
  const y = S.cursor.getUTCFullYear();
  const row = (label, url, sub) => `<div class="share-row"><div><b>${label}</b><span>${sub}</span></div><input readonly value="${esc(url)}" onfocus="this.select()"><button class="btn sm ghost" data-copy="${esc(url)}">${icon('copy')} Copy</button></div>`;
  $('#shareBody').innerHTML = `<p class="lead">Subscribe from Outlook (<i>Add calendar → From internet</i>) or any calendar app that can reach this server. It stays up to date automatically.</p>
    ${row('Whole team', all, 'Everyone\'s time off, past year to next year')}
    ${mine ? row('Just me', mine, S.me.email) : ''}
    <h3 class="mt">Download</h3>
    <div class="share-dl">
      <a class="btn ghost" href="${esc(apiUrl('csv', { from: `${y}-01-01`, to: `${y}-12-31`, download: 1 }))}" download>${icon('download')} ${y} as spreadsheet (CSV)</a>
      <a class="btn ghost" href="${esc(apiUrl('ics', { from: `${y}-01-01`, to: `${y}-12-31`, download: 1 }))}" download>${icon('calendar')} ${y} as .ics file</a>
      <button class="btn ghost" onclick="window.print()">${icon('download')} Print this view</button>
    </div>`;
  $('#shareDialog').showModal();
}

/* ------------------------------------------------------------------ command palette */
const P = { items: [], idx: 0, remote: [] };
function openPalette(q = '') {
  hidePopover();
  $('#palette').hidden = false;
  const i = $('#paletteInput'); i.value = q; i.focus();
  P.remote = [];
  paletteSearch();
}
function closePalette() { $('#palette').hidden = true; }
const MONTHS = Array.from({ length: 12 }, (_, m) => D.fmt(new Date(Date.UTC(2000, m, 1)), { month: 'long' }).toLowerCase());
function parseDateQuery(q) {
  let m = q.match(/^(\d{4})-(\d{1,2})(?:-(\d{1,2}))?$/);
  if (m) return D.iso(new Date(Date.UTC(+m[1], +m[2] - 1, +(m[3] || 1))));
  m = q.match(/^([a-z]{3,})\.?\s*(\d{1,2})?(?:,?\s*(\d{4}))?$/i);
  if (m) {
    const mi = MONTHS.findIndex(n => n.startsWith(m[1].toLowerCase()));
    if (mi >= 0) {
      let y = m[3] ? +m[3] : D.today().getUTCFullYear();
      if (m[2] && +m[2] > 31) { y = +m[2]; m[2] = null; }
      return D.iso(new Date(Date.UTC(y, mi, m[2] ? +m[2] : 1)));
    }
  }
  return null;
}
const remoteSearch = debounce(async q => {
  if (q.length < 2) return;
  try {
    const res = await api('search', { params: { q } });
    if ($('#paletteInput').value.trim().toLowerCase() !== q) return;
    P.remote = res.requests;
    paletteSearch(true);
  } catch { /* local results are fine */ }
}, 220);
function paletteSearch(fromRemote = false) {
  const q = $('#paletteInput').value.trim().toLowerCase();
  const tokens = q.split(/\s+/).filter(Boolean);
  const match = s => tokens.every(t => s.toLowerCase().includes(t));
  const groups = [];
  const cmds = [
    { label: 'Request time off', sub: 'N', icon: 'plus', run: () => openForm() },
    { label: 'Go to today', sub: 'T', icon: 'calendar', run: () => { S.cursor = D.today(); render(); } },
    ...VIEWS.map(v => ({ label: `${v.label} view`, sub: v.key, icon: v.icon, run: () => setView(v.id) })),
    { label: 'Subscribe & export', sub: 'Outlook feed, CSV', icon: 'rss', run: openShare },
    { label: 'Edit my profile', sub: S.me?.email || '', icon: 'user', run: () => openProfile() },
    { label: 'Keyboard shortcuts', sub: '?', icon: 'keyboard', run: () => $('#helpDialog').showModal() },
    { label: S.mine ? 'Show everyone' : 'Show only my time off', sub: 'filter', icon: 'filter', run: () => { S.mine = !S.mine; LS.set('mineOnly', S.mine); renderView(); renderSidebar(); } },
    ...THEMES.map(t => ({ label: `Theme: ${t.name}`, sub: t.emoji, icon: 'palette', run: () => applyTheme(t.id), kw: 'theme ' + t.id })),
  ];
  const dq = q && parseDateQuery(q);
  if (dq) groups.push(['Jump to', [{ label: D.fmt(dq, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }), sub: 'open in month view', icon: 'calendar', run: () => { S.cursor = D.parse(dq); setView(S.view === 'year' || S.view === 'list' ? 'month' : S.view); } }]]);
  if (tokens.length) {
    const people = new Map();
    for (const r of S.reqs.values()) people.set(r.email.toLowerCase(), r.name);
    const pp = [...people.entries()].filter(([e, n]) => match(`${n} ${e}`)).slice(0, 5);
    if (pp.length) groups.push(['People', pp.map(([e, n]) => ({ label: n, sub: `${e} · show only their time off`, av: [n, e], run: () => { S.person = e; render(); } }))]);
    const seen = new Set();
    const reqs = [...S.reqs.values(), ...P.remote].filter(r => {
      if (seen.has(r.id)) return false; seen.add(r.id);
      const t = typeOf(r.type);
      return match(`${r.name} ${r.email} ${t.label} ${r.note} ${r.coverage} ${r.start} ${r.end} ${D.fmt(r.start, { month: 'long', year: 'numeric' })} ${r.tentative ? 'tentative' : ''}`);
    }).sort((a, b) => Math.abs(D.diff(D.today(), D.parse(a.start))) - Math.abs(D.diff(D.today(), D.parse(b.start)))).slice(0, 8);
    if (reqs.length) groups.push(['Time off', reqs.map(r => ({ label: `${r.name}: ${typeOf(r.type).label}`, sub: rangeText(r) + (r.note ? ` · ${r.note}` : ''), emoji: typeOf(r.type).emoji, color: typeOf(r.type).color, run: () => jumpTo(r) }))]);
    const hols = Object.entries(S.days).flatMap(([iso, tags]) => tags.filter(t => t.kind !== 'offday' && match(`${t.name} ${iso}`)).map(t => [iso, t])).sort((a, b) => a[0].localeCompare(b[0]));
    const upcoming = hols.filter(h => h[0] >= todayIso()).slice(0, 4);
    if (upcoming.length) groups.push(['Holidays', upcoming.map(([iso, t]) => ({ label: t.name, sub: D.fmt(iso, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }), emoji: '🎉', run: () => { S.cursor = D.parse(iso); setView('month'); } }))]);
    const cm = cmds.filter(c => match(`${c.label} ${c.kw || ''}`));
    if (cm.length) groups.push(['Commands', cm.slice(0, 6)]);
  } else {
    groups.push(['Quick actions', cmds.slice(0, 9)]);
  }
  P.items = groups.flatMap(g => g[1]);
  if (!fromRemote) P.idx = 0;
  let i = 0;
  $('#paletteResults').innerHTML = groups.length ? groups.map(([title, items]) => `<div class="pgroup">${esc(title)}</div>` + items.map(it => {
    const lead = it.av ? avatar(it.av[0], it.av[1], 'sm') : it.emoji ? `<span class="pemo" style="--c:${it.color || 'var(--accent)'}">${it.emoji}</span>` : `<span class="pemo">${icon(it.icon)}</span>`;
    return `<button class="pitem ${i === P.idx ? 'active' : ''}" data-pi="${i++}" role="option">${lead}<span class="pl"><b>${esc(it.label)}</b>${it.sub ? `<span>${esc(it.sub)}</span>` : ''}</span></button>`;
  }).join('')).join('') : `<div class="empty">${icon('search')}<p>No matches for “${esc(q)}”.</p></div>`;
  if (!fromRemote && q.length >= 2) remoteSearch(q);
}
function paletteMove(d) {
  if (!P.items.length) return;
  P.idx = (P.idx + d + P.items.length) % P.items.length;
  $$('.pitem').forEach(b => b.classList.toggle('active', +b.dataset.pi === P.idx));
  $(`.pitem[data-pi="${P.idx}"]`)?.scrollIntoView({ block: 'nearest' });
}
function paletteRun(i = P.idx) { const it = P.items[i]; if (!it) return; closePalette(); it.run(); }
async function jumpTo(r) {
  S.reqs.set(r.id, r);
  S.cursor = D.parse(r.start);
  if (S.view === 'year') S.view = 'month';
  if (!visible(r)) { S.hidden.delete(r.type); S.mine = false; S.person = null; }
  await render();
  flash(r.id);
  const el = $(`#view [data-req="${CSS.escape(r.id)}"]`);
  if (el) reqPopover(r, el);
}

/* ------------------------------------------------------------------ view switch */
function setView(v) { S.view = v; LS.set('lastView', v); render(); }

/* ------------------------------------------------------------------ events */
function bind() {
  $('#todayBtn').onclick = () => { S.cursor = D.today(); miniCursor = null; render(); };
  $('#prevBtn').onclick = () => step(-1);
  $('#nextBtn').onclick = () => step(1);
  $('#newBtn').onclick = () => openForm();
  $('#searchBtn').onclick = () => openPalette();
  $('#themeBtn').onclick = openThemes;
  $('#profileBtn').onclick = () => openProfile(!S.me?.email);
  $('#sidebarToggle').onclick = () => document.body.classList.toggle('side-open');
  $('#viewSwitch').onclick = e => { const b = e.target.closest('[data-view]'); if (b) setView(b.dataset.view); };

  $('#themeGrid').onclick = e => { const c = e.target.closest('.theme-card'); if (c) applyTheme(c.dataset.theme); };
  $('#motionToggle').onchange = e => { document.documentElement.dataset.motion = e.target.checked ? 'on' : 'off'; LS.set('motion', e.target.checked); };
  $$('dialog').forEach(d => {
    d.addEventListener('click', e => { if (e.target === d || e.target.closest('[data-close]')) d.close(); });
  });
  $('#profileForm').addEventListener('submit', async e => {
    if (e.submitter?.value === 'cancel') { afterProfile = null; return; }
    e.preventDefault();
    if (await saveProfile()) $('#profileDialog').close();
  });
  $('#confirmOk').onclick = doDelete;

  /* Selection by click/drag on any [data-sel] cell */
  const view = $('#view');
  let drag = null, lastPointer = 'mouse';
  const paint = () => {
    const [a, b] = drag.a <= drag.b ? [drag.a, drag.b] : [drag.b, drag.a];
    $$('[data-sel]', view).forEach(c => {
      const row = c.closest('[data-row]')?.dataset.row || null;
      c.classList.toggle('sel', c.dataset.sel >= a && c.dataset.sel <= b && row === drag.row);
    });
  };
  view.addEventListener('pointerdown', e => {
    lastPointer = e.pointerType;
    if (e.button !== 0 || e.pointerType !== 'mouse') return;
    if (e.target.closest('[data-req], button:not([data-sel]), a, input, label')) return;
    const cell = e.target.closest('[data-sel]'); if (!cell) return;
    drag = { a: cell.dataset.sel, b: cell.dataset.sel, row: cell.closest('[data-row]')?.dataset.row || null };
    paint();
    e.preventDefault();
  });
  document.addEventListener('pointermove', e => {
    if (!drag) return;
    const el = document.elementFromPoint(e.clientX, e.clientY)?.closest('[data-sel]');
    if (el && el.dataset.sel !== drag.b && (el.closest('[data-row]')?.dataset.row || null) === drag.row) { drag.b = el.dataset.sel; paint(); }
  });
  document.addEventListener('pointerup', () => {
    if (!drag) return;
    const [a, b] = drag.a <= drag.b ? [drag.a, drag.b] : [drag.b, drag.a];
    drag = null;
    openForm({ start: a, end: b }).finally(() => $$('.sel', view).forEach(c => c.classList.remove('sel')));
  });

  document.addEventListener('click', e => {
    const t = e.target;
    let el;
    if ((el = t.closest('[data-pop-close]'))) return hidePopover();
    if ((el = t.closest('[data-req]'))) { const r = S.reqs.get(el.dataset.req); if (r) { e.stopPropagation(); return reqPopover(r, el); } }
    if ((el = t.closest('[data-more]'))) return dayPopover(el.dataset.more, el);
    if ((el = t.closest('[data-edit]'))) { hidePopover(); return openForm({ id: el.dataset.edit }); }
    if ((el = t.closest('[data-delete]'))) return askDelete(el.dataset.delete);
    if ((el = t.closest('[data-autoreply]'))) { const r = S.reqs.get(el.dataset.autoreply); return copyText(autoReply(r), 'Auto-reply copied. Paste it into Outlook\'s Automatic Replies.'); }
    if ((el = t.closest('[data-person]'))) { hidePopover(); S.person = el.dataset.person; return render(); }
    if ((el = t.closest('[data-new-on]'))) { const d = el.dataset.newOn; return openForm({ start: d, end: d }); }
    if ((el = t.closest('[data-new]'))) return openForm();
    if ((el = t.closest('[data-goto-week]'))) { S.cursor = D.parse(el.dataset.gotoWeek); return setView('week'); }
    if ((el = t.closest('[data-goto-month]'))) { S.cursor = D.parse(el.dataset.gotoMonth); return setView('month'); }
    if ((el = t.closest('[data-goto]'))) { S.cursor = D.parse(el.dataset.goto); miniCursor = null; document.body.classList.remove('side-open'); return render(); }
    if ((el = t.closest('[data-mini]'))) { miniCursor = D.addMonths(miniCursor || D.som(S.cursor), +el.dataset.mini); return renderMini(); }
    if ((el = t.closest('[data-copy]'))) return copyText(el.dataset.copy, 'Link copied');
    if ((el = t.closest('[data-clear]'))) {
      const k = el.dataset.clear;
      if (k === 'person') S.person = null;
      if (k === 'mine') { S.mine = false; LS.set('mineOnly', false); }
      if (k === 'types') { S.hidden.clear(); LS.set('hiddenTypes', []); }
      renderView(); return renderSidebar();
    }
    if (t.id === 'hideHints') { LS.set('hideHints', true); return renderView(); }
    if (t.closest('#shareBtn')) return openShare();
    if (t.closest('#helpBtn')) return $('#helpDialog').showModal();
    if (t.closest('#setupProfile')) return openProfile(true);
    if (lastPointer !== 'mouse' && (el = t.closest('#view [data-sel]'))) return openForm({ start: el.dataset.sel, end: el.dataset.sel });
    if (!pop().hidden && !t.closest('#popover')) hidePopover();
    if (document.body.classList.contains('side-open') && !t.closest('#sidebar, #sidebarToggle')) document.body.classList.remove('side-open');
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.typeToggle) {
      t.checked ? S.hidden.delete(t.dataset.typeToggle) : S.hidden.add(t.dataset.typeToggle);
      LS.set('hiddenTypes', [...S.hidden]); renderView(); renderSidebar();
    } else if (t.id === 'mineOnly') { S.mine = t.checked; LS.set('mineOnly', S.mine); renderView(); }
    else if (t.id === 'teamAll') { S.teamAll = t.checked; LS.set('teamAll', S.teamAll); renderView(); }
    else if (t.id === 'listPast') {
      S.listPast = t.checked;
      if (t.checked) { const y = S.cursor.getUTCFullYear() - 1; ensureYears(y, y).then(renderView); } else renderView();
    }
  });

  /* Drawer */
  $('#reqForm').addEventListener('submit', submitForm);
  $('#drawerScrim').onclick = closeForm;
  $$('[data-close-drawer]').forEach(b => { b.onclick = closeForm; });
  $('#deleteBtn').onclick = () => F.editing && askDelete(F.editing.id);
  $('#fStart').addEventListener('change', () => {
    if (!$('#fEnd').value || $('#fEnd').value < $('#fStart').value) $('#fEnd').value = $('#fStart').value;
    renderHalf(); updateSummary();
  });
  $('#fEnd').addEventListener('change', () => {
    if ($('#fEnd').value && $('#fEnd').value < $('#fStart').value) $('#fStart').value = $('#fEnd').value;
    renderHalf(); updateSummary();
  });
  $('#reqForm').addEventListener('change', e => {
    if (e.target.dataset.half) { F.half[e.target.dataset.half] = e.target.checked; updateSummary(); }
    if (e.target.name === 'type') updateSummary();
  });
  $('#quickDates').onclick = e => {
    const b = e.target.closest('[data-qa]'); if (!b) return;
    $('#fStart').value = b.dataset.qa; $('#fEnd').value = b.dataset.qb; renderHalf(); updateSummary();
  };
  $('#fEmail').addEventListener('input', updateSummary);
  const ni = $('#notifyInput');
  ni.addEventListener('input', () => { F.sugIdx = 0; renderSuggest(); });
  ni.addEventListener('keydown', e => {
    const sug = $('#notifySuggest');
    if (e.key === 'ArrowDown' && !sug.hidden) { e.preventDefault(); F.sugIdx++; renderSuggest(); }
    else if (e.key === 'ArrowUp' && !sug.hidden) { e.preventDefault(); F.sugIdx = Math.max(0, F.sugIdx - 1); renderSuggest(); }
    else if (e.key === 'Enter' || e.key === ',' || e.key === ';' || e.key === 'Tab') {
      const active = $('#notifySuggest:not([hidden]) .active');
      const val = active ? active.dataset.pick : ni.value;
      if (!val.trim()) return;
      e.preventDefault();
      if (addNotify(val)) { ni.value = ''; sug.hidden = true; }
    } else if (e.key === 'Backspace' && !ni.value && F.notify.length) { F.notify.pop(); renderChips(); }
    else if (e.key === 'Escape' && !sug.hidden) { e.stopPropagation(); sug.hidden = true; }
  });
  ni.addEventListener('paste', e => {
    const txt = e.clipboardData.getData('text');
    if (/[,;\n]/.test(txt)) { e.preventDefault(); addNotify(txt); }
  });
  ni.addEventListener('blur', () => setTimeout(() => { $('#notifySuggest').hidden = true; if (ni.value.trim() && addNotify(ni.value)) ni.value = ''; }, 150));
  $('#notifyBox').addEventListener('click', e => {
    const rm = e.target.closest('[data-rm]');
    if (rm) { F.notify = F.notify.filter(x => x !== rm.dataset.rm); renderChips(); }
    ni.focus();
  });
  $('#notifySuggest').addEventListener('mousedown', e => {
    const b = e.target.closest('[data-pick]'); if (!b) return;
    e.preventDefault(); addNotify(b.dataset.pick); ni.value = ''; $('#notifySuggest').hidden = true; ni.focus();
  });
  $('#notifyHint').addEventListener('click', e => { if (e.target.id === 'clearNotify') { F.notify = []; renderChips(); } });

  /* Palette */
  $('#paletteInput').addEventListener('input', () => paletteSearch());
  $('#paletteInput').addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') { e.preventDefault(); paletteMove(1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); paletteMove(-1); }
    else if (e.key === 'Enter') { e.preventDefault(); paletteRun(); }
  });
  $('#paletteResults').addEventListener('click', e => { const b = e.target.closest('[data-pi]'); if (b) paletteRun(+b.dataset.pi); });
  $('#palette').addEventListener('mousedown', e => { if (e.target.id === 'palette') closePalette(); });

  /* Keyboard */
  document.addEventListener('keydown', e => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('#palette').hidden ? openPalette() : closePalette(); return; }
    if (e.key === 'Escape') {
      if (!$('#palette').hidden) return closePalette();
      if (!pop().hidden) { const a = popAnchor; hidePopover(); a?.focus?.(); return; }
      if (drawerOpen() && !$('dialog[open]')) return closeForm();
      return;
    }
    if (drawerOpen() && (e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); return submitForm(); }
    if (typing || e.ctrlKey || e.metaKey || e.altKey || $('dialog[open]') || drawerOpen() || !$('#palette').hidden) return;
    const k = e.key;
    if (k === 'n' || k === 'N') { e.preventDefault(); openForm(); }
    else if (k === 't' || k === 'T') { S.cursor = D.today(); render(); }
    else if (k === 'ArrowLeft') step(-1);
    else if (k === 'ArrowRight') step(1);
    else if (k === '/') { e.preventDefault(); openPalette(); }
    else if (k === '?') $('#helpDialog').showModal();
    else { const v = VIEWS.find(x => x.key === k); if (v) setView(v.id); }
  });

  addEventListener('resize', debounce(() => { if (S.view === 'month') renderView(); }, 150));
  addEventListener('hashchange', () => { if (readHash()) render(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
}

function readHash() {
  const m = location.hash.match(/^#\/(month|week|team|year|list)(?:\/(\d{4}-\d{2}-\d{2}))?/);
  if (!m) return false;
  const changed = m[1] !== S.view || (m[2] && m[2] !== D.iso(S.cursor));
  S.view = m[1];
  if (m[2]) S.cursor = D.parse(m[2]);
  return changed;
}

/* ------------------------------------------------------------------ boot */
async function init() {
  renderChrome();
  bind();
  applyTheme(LS.get('theme', document.documentElement.dataset.theme), false);
  try {
    const b = await api('bootstrap');
    S.cfg = b.config;
    S.identity = b.identity; S.identitySource = b.identity_source; S.isAdmin = b.is_admin;
  } catch (e) {
    showError(e);
    $('#rangeTitle').textContent = 'Offline';
    return;
  }
  const cfg = S.cfg;
  document.title = cfg.app_title || 'Out of Office';
  $('#appTitle').textContent = cfg.app_title || 'Out of Office';
  if (cfg.org_name) $('#appTitle').title = cfg.org_name;
  S.types = new Map(cfg.types.map(t => [t.id, t]));
  S.weekStart = LS.get('weekStart', cfg.week_start || 0);
  const wmap = { sun: 0, mon: 1, tue: 2, wed: 3, thu: 4, fri: 5, sat: 6 };
  S.weekend = new Set((cfg.weekend_days || []).map(d => wmap[String(d).slice(0, 3).toLowerCase()]).filter(x => x != null));
  if (!LS.get('theme', null)) applyTheme(cfg.default_theme || 'space', false);
  if (S.identitySource === 'server' && S.identity && (!S.me || S.me.email !== S.identity)) {
    S.me = { name: S.me?.name || '', email: S.identity }; LS.set('me', S.me);
  }
  renderProfileBtn();
  if (!readHash()) S.view = LS.get('defaultView', innerWidth < 720 ? 'list' : 'month');
  await render();
  loadContacts();
  if (!S.me?.email || !S.me?.name) openProfile(true);
  setInterval(() => { if (!document.hidden) refresh(); }, 120000);
}

init();
})();
