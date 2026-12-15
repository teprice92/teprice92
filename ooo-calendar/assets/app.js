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
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  tv: '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
  repeat: '<path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>',
  undo: '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  ban: '<circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/>',
};
const icon = (n, cls = '') => `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n] || ''}</svg>`;

/* ------------------------------------------------------------------ themes */
const THEMES = [
  { id: 'minimal', name: 'Studio' },
  { id: 'midnight', name: 'Midnight' },
  { id: 'editorial', name: 'Headline' },
  { id: 'space', name: 'Deep Space' },
  { id: 'rockets', name: 'Launch Day' },
  { id: 'science', name: 'Lab' },
  { id: 'beach', name: 'Beach' },
  { id: 'coding', name: 'Terminal' },
  { id: 'synthwave', name: 'Synthwave' },
  { id: 'aurora', name: 'Aurora' },
  { id: 'mountains', name: 'Alpine' },
  { id: 'ocean', name: 'Deep Sea' },
  { id: 'forest', name: 'Forest' },
  { id: 'coffee', name: 'Coffee' },
];

/* ------------------------------------------------------------------ state */
const VIEWS = [
  { id: 'month', label: 'Month', icon: 'month', key: '1' },
  { id: 'week', label: 'Week', icon: 'week', key: '2' },
  { id: 'team', label: 'Team', icon: 'team', key: '3' },
  { id: 'year', label: 'Year', icon: 'year', key: '4' },
  { id: 'list', label: 'List', icon: 'list', key: '5' },
];
/* Pages outside the segmented control. */
const PAGES = {
  reports: { label: 'Reports', icon: 'chart', key: 'r' },
  admin: { label: 'Admin', icon: 'settings' },
  tv: { label: 'TV display', icon: 'tv', key: 'd' },
};
const isPage = v => v in PAGES;
const S = {
  cfg: null, types: new Map(), me: LS.get('me', null), identity: '', identitySource: 'browser', isAdmin: false,
  view: 'month', cursor: D.today(), weekStart: 0, weekend: new Set([0, 6]),
  days: {}, years: new Set(), reqs: new Map(), contacts: [],
  hidden: new Set(LS.get('hiddenTypes', [])), mine: LS.get('mineOnly', false), person: null,
  teamAll: LS.get('teamAll', false), listPast: false,
  groups: [], group: LS.get('group', ''),
  adminReady: false, adminNeedsKey: false,
};

/* ------------------------------------------------------------------ api */
async function api(action, { method = 'GET', params = {}, body } = {}) {
  const url = new URL(API, location.href);
  url.searchParams.set('action', action);
  for (const [k, v] of Object.entries(params)) if (v != null && v !== '') url.searchParams.set(k, v);
  const headers = { 'X-Requested-With': 'ooo' };
  if (S.me?.email) headers['X-OOO-User'] = S.me.email;
  const ak = LS.get('adminKey', '');
  if (ak) headers['X-OOO-Admin-Key'] = ak;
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

const typeOf = id => S.types.get(id) || { id, label: id, color: '#64748b' };
const dot = t => `<i class="tdot" style="--c:${t.color}"></i>`;
const counts = r => typeOf(r.type).counts_as_time_off !== false;
const isMine = r => !!S.me?.email && (r.email.toLowerCase() === S.me.email.toLowerCase());
const canEdit = r => S.cfg.anyone_can_edit || S.isAdmin || (S.me?.email && [r.email, r.created_by].some(e => (e || '').toLowerCase() === S.me.email.toLowerCase()));
/* ------------------------------------------------------------------ groups (functional teams + programs) */
const GROUP_KINDS = [['functional', 'Functional teams'], ['program', 'Programs'], ['group', 'Groups']];
const groupOf = id => S.groups.find(g => g.id === id);
const inGroup = email => { const g = groupOf(S.group); return !g || g.members.includes(email.toLowerCase()); };
async function loadGroups() {
  const cfg = S.cfg.groups || { source: '', list: [] };
  const byId = new Map(cfg.list.map(g => [g.id, g]));
  let src = cfg.source;
  if (src === 'auto') { // when served alongside Contrail, use its team/program directory
    try {
      const apps = await (await fetch('/toolset/apps.json', { cache: 'no-cache' })).json();
      const c = (apps.apps || []).find(a => a.id === 'contrail');
      src = c ? `${c.url.replace(/\/$/, '')}/api/v1/tenants?members=true` : '';
    } catch { src = ''; }
  }
  if (src) {
    try {
      const headers = { 'X-Requested-With': 'ooo' };
      if (S.me?.email) headers['X-OOO-User'] = S.me.email;
      const res = await fetch(src, { headers, credentials: 'same-origin' });
      if (res.ok) for (const t of await res.json()) {
        if (!Array.isArray(t.members)) continue; // private member list: not shown
        byId.set(t.id, { id: t.id, name: t.name, kind: t.kind || 'group', mine: !!t.is_member,
          members: t.members.map(m => String(m.username || m).toLowerCase()) });
      }
    } catch { /* directory unavailable: config groups still work */ }
  }
  const me = S.me?.email?.toLowerCase();
  S.groups = [...byId.values()].map(g => ({ ...g, mine: g.mine || (!!me && g.members.includes(me)) }))
    .sort((a, b) => b.mine - a.mine || a.name.localeCompare(b.name));
  if (S.group && !groupOf(S.group)) { S.group = ''; LS.set('group', ''); }
}
function groupPicker() {
  if (!S.groups.length) return '';
  const opt = g => `<option value="${esc(g.id)}" ${g.id === S.group ? 'selected' : ''}>${esc(g.name)}${g.mine ? ' ★' : ''}</option>`;
  return `<label class="group-pick">${icon('team')}<select id="groupSel" aria-label="Show a team or program">
    <option value="">Everyone</option>
    ${GROUP_KINDS.map(([k, label]) => [label, S.groups.filter(g => g.kind === k)]).filter(([, gs]) => gs.length)
      .map(([label, gs]) => `<optgroup label="${label}">${gs.map(opt).join('')}</optgroup>`).join('')}
  </select></label>`;
}
function setGroup(id) { S.group = id; LS.set('group', id); render(); }

function visible(r) {
  if (S.hidden.has(r.type)) return false;
  if (S.group && !inGroup(r.email)) return false;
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
    blackout: tags.find(t => t.kind === 'blackout'),
  };
}
const isHolidayTag = t => t.kind === 'holiday' || t.kind === 'closure';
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
  if (save) LS.set('theme', t.id);
  $$('.theme-card').forEach(c => c.setAttribute('aria-checked', String(c.dataset.theme === t.id)));
}
function openThemes() {
  const cur = document.documentElement.dataset.theme;
  $('#themeGrid').innerHTML = THEMES.map(t => `
    <button class="theme-card" data-theme="${t.id}" role="radio" aria-checked="${t.id === cur}">
      <span class="tc-preview"><span class="tc-cover"></span><span class="tc-lines"><i></i><i></i><i></i></span></span>
      <span class="tc-name">${esc(t.name)}</span>
    </button>`).join('');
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
  if (isPage(S.view)) return;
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
  $('#kicker').textContent = `${groupOf(S.group)?.name || S.cfg.org_name || 'Team'} · ${(VIEWS.find(v => v.id === S.view) || PAGES[S.view]).label}`;
  history.replaceState(null, '', isPage(S.view) ? `#/${S.view}` : `#/${S.view}/${D.iso(S.cursor)}`);
  if (isPage(S.view)) {
    $('#rangeTitle').textContent = PAGES[S.view].label;
    try { const y = D.today().getUTCFullYear(); await ensureYears(y, y + (D.today().getUTCMonth() === 11 ? 1 : 0)); }
    catch (e) { if (seq === renderSeq) showError(e); return; }
    if (seq !== renderSeq) return;
    renderView(); renderSidebar();
    return;
  }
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
  if (isPage(S.view)) {
    $('#viewHint').innerHTML = '';
    return ({ reports: renderReports, admin: renderAdmin, tv: renderTV })[S.view](el);
  }
  const hideHints = LS.get('hideHints', false);
  $('#viewHint').innerHTML = hideHints ? '' : `<span>${HINTS[S.view]}</span><button class="link" id="hideHints">Got it</button>`;
  const chips = [];
  if (S.person) chips.push(`<button class="filter-chip" data-clear="person">${avatar(nameFor(S.person), S.person, 'xs')}Only ${esc(nameFor(S.person) || S.person)} ${icon('x')}</button>`);
  if (groupOf(S.group)) chips.push(`<button class="filter-chip" data-clear="group">${icon('team')}${esc(groupOf(S.group).name)} ${icon('x')}</button>`);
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
  return [extra, i.weekend && 'we', i.holiday && (i.holiday.kind === 'closure' ? 'closure' : 'hol'), i.off && 'off', i.blackout && 'blk', iso === todayIso() && 'today'].filter(Boolean).join(' ');
}
function dayTags(iso, short = false) {
  return dayInfo(iso).tags.map(t => `<span class="tag ${t.kind} ${t.mode === 'block' ? 'block' : ''}" title="${esc(t.name + (t.kind === 'blackout' ? (t.mode === 'block' ? ': time off blocked' : ': please avoid time off') : ''))}">${t.kind === 'blackout' ? icon(t.mode === 'block' ? 'ban' : 'alert') : ''}${t.kind === 'offday' && short ? esc(S.cfg.off_label) : esc(t.name)}</span>`).join('');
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
        ${avatar(g.r.name, g.r.email, 'xs')}<span class="nm">${esc(g.r.name)}</span>${halfBadge(g.r)}</button>`;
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
  let html = `<div class="week-sum">${people.size ? `<b>${people.size}</b> ${people.size === 1 ? 'person is' : 'people are'} out at some point this week` : "Everyone's in this week."}</div><div class="weekcols">`;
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
            <span class="card-top">${avatar(r.name, r.email)}<span class="who"><b>${esc(r.name)}</b><span>${dot(t)}${esc(t.label)}</span></span></span>
            <span class="card-meta">${len > 1 ? `<span>Day ${idx} of ${len}</span>` : ''}${portion ? `<span class="pill">${portion}</span>` : ''}${r.tentative ? '<span class="pill">Tentative</span>' : ''}${r.international ? `<span class="pill" title="${esc(intlCfg().label)}">${icon('globe')}Intl</span>` : ''}</span>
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
  const grp = groupOf(S.group);
  if (S.me?.email && !S.person && inGroup(S.me.email)) people.set(S.me.email.toLowerCase(), S.me.name || S.me.email);
  if (grp && !S.person && !S.mine) {
    // A team or program: show the whole roster, so you can see who is in as well as who is out.
    for (const m of grp.members) people.set(m, nameFor(m) || m.replace(/@.*/, '').replace(/[._-]+/g, ' ').replace(/\b\w/g, c => c.toUpperCase()));
  } else if (S.teamAll && !S.person && !S.mine) {
    for (const r of S.reqs.values()) if (inGroup(r.email)) people.set(r.email.toLowerCase(), r.name);
  }
  for (const r of reqs) people.set(r.email.toLowerCase(), r.name);
  if (S.mine) for (const k of [...people.keys()]) if (k !== S.me?.email?.toLowerCase()) people.delete(k);
  const order = [...people.entries()].sort((x, y) => (y[0] === S.me?.email?.toLowerCase()) - (x[0] === S.me?.email?.toLowerCase()) || x[1].localeCompare(y[1]));
  const outs = outCountMap(from, to);
  const alert = S.cfg.staffing_alert || 0;
  const maxOut = Math.max(1, ...Object.values(outs).map(s => s.size));
  const cols = `grid-template-columns: var(--name-w) repeat(${n}, minmax(var(--cell-w), 1fr))`;

  const inNow = grp ? grp.members.length - (outs[todayIso()]?.size || 0) : 0;
  let html = `<div class="team-tools">${groupPicker()}
    ${grp ? `<span class="muted small">${grp.members.length} people · ${esc(GROUP_KINDS.find(k => k[0] === grp.kind)?.[1].replace(/s$/, '') || 'Group')}${D.diff(a, D.today()) >= 0 && D.diff(D.today(), b) >= 0 ? ` · ${inNow} in today` : ''}</span>`
      : `<label class="toggle sm"><input type="checkbox" id="teamAll" ${S.teamAll ? 'checked' : ''}><span class="track"></span><span>Show everyone, even if they're in all month</span></label>`}</div>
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
      html += `<button class="bar tbar ${g.r.tentative ? 'tentative' : ''} ${g.r.start < from ? 'cont-l' : ''} ${g.r.end > to ? 'cont-r' : ''}" data-req="${g.r.id}" style="grid-column:${g.s + 2}/${g.e + 3};grid-row:${g.lane + 1};--c:${t.color}" title="${esc(`${t.label}: ${rangeText(g.r)}`)}"><span class="nm">${esc(t.label)}</span>${halfBadge(g.r)}</button>`;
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
  for (const [iso, tags] of Object.entries(S.days)) if (iso.startsWith(`${y}-`)) { if (tags.some(isHolidayTag)) hol++; else if (tags.some(t => t.kind === 'offday')) off++; }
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
      <span class="ltype">${dot(t)}${esc(t.label)}${r.tentative ? ' · tentative' : ''}${r.international ? ` · <span class="intl-mark">${icon('globe')}${esc(intlCfg().label)}</span>` : ''}</span>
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
  const outNow = between(t, t, true).filter(r => counts(r) && !S.hidden.has(r.type) && inGroup(r.email));
  const backDay = r => (r.half_end && r.end === t ? t : nextWorkday(r.end));
  const free = !isWorkday(t);
  $('#outToday').innerHTML = `<div class="cover-art" aria-hidden="true"></div>
    <div class="cover-body">
      <span class="kicker">Today · ${esc(D.fmt(t, { weekday: 'short', month: 'short', day: 'numeric' }))}</span>
      <div class="cover-num"><b>${outNow.length}</b><span>${outNow.length === 1 ? 'person out' : 'people out'}</span></div>
      ${outNow.length
        ? `<ul class="people">${outNow.slice(0, 5).map(r => `<li><button data-req="${r.id}">${avatar(r.name, r.email, 'sm')}<span><b>${esc(r.name)}</b><span>Back ${esc(D.fmt(backDay(r), { weekday: 'short', month: 'short', day: 'numeric' }))}${r.half_end && r.end === t ? ' pm' : ''}</span></span></button></li>`).join('')}</ul>${outNow.length > 5 ? `<p class="small">+${outNow.length - 5} more</p>` : ''}`
        : `<p class="small">${free ? `${esc(dayInfo(t).holiday?.name || dayInfo(t).off?.name || 'Weekend')}. Enjoy it.` : 'Everyone is in today.'}</p>`}
    </div>`;

  const soonEnd = D.iso(D.add(D.today(), 21));
  const soon = between(D.iso(D.add(D.today(), 1)), soonEnd, true).filter(r => r.start > t && !S.hidden.has(r.type) && inGroup(r.email)).slice(0, 6);
  const nextHol = Object.entries(S.days).filter(([iso, tags]) => iso > t && tags.some(isHolidayTag)).sort()[0];
  $('#upcoming').innerHTML = `<h3>Coming up</h3>` + (soon.length
    ? `<ul class="people">${soon.map(r => `<li><button data-req="${r.id}">${avatar(r.name, r.email)}<span><b>${esc(r.name)}</b><span>${dot(typeOf(r.type))}${esc(rangeText(r, { month: 'short', day: 'numeric' }))}</span></span></button></li>`).join('')}</ul>`
    : '<p class="muted small">Nothing in the next 3 weeks.</p>')
    + (nextHol ? `<div class="next-hol">${icon('calendar')}<span>Next holiday: <b>${esc(nextHol[1].find(isHolidayTag).name)}</b>, ${esc(D.fmt(nextHol[0], { weekday: 'short', month: 'short', day: 'numeric' }))} <span class="muted">(in ${D.diff(D.today(), D.parse(nextHol[0]))} days)</span></span></div>` : '');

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
      ${nextMine ? `<button class="next-mine" data-req="${nextMine.id}">${dot(typeOf(nextMine.type))}Next up: <b>${esc(D.fmt(nextMine.start, { month: 'short', day: 'numeric' }))}</b> <span class="muted">in ${D.diff(D.today(), D.parse(nextMine.start))} days</span></button>` : `<button class="next-mine" data-new>${icon('plus')} Nothing booked yet. Plan something?</button>`}`;
  } else {
    $('#myStats').innerHTML = `<h3>Your time off</h3><button class="next-mine" id="setupProfile">${icon('user')} Tell us who you are to see your totals</button>`;
  }

  const types = S.cfg.types;
  $('#legend').innerHTML = `${S.groups.length ? `<h3>Team or program</h3><div class="side-group">${groupPicker().replace('id="groupSel"', 'id="groupSelSide"')}</div>` : ''}
    <h3 class="${S.groups.length ? 'mt' : ''}">Types &amp; filters</h3>
    <div class="type-filters">${types.map(ty => `<label class="tf" style="--c:${ty.color}"><input type="checkbox" data-type-toggle="${ty.id}" ${S.hidden.has(ty.id) ? '' : 'checked'}><span class="sw"></span>${dot(ty)}${esc(ty.label)}</label>`).join('')}</div>
    <label class="toggle sm"><input type="checkbox" id="mineOnly" ${S.mine ? 'checked' : ''}><span class="track"></span><span>Only my time off</span></label>
    <h3 class="mt">Shading</h3>
    <div class="shade-legend">
      <span><i class="sw we"></i>Weekend</span><span><i class="sw hol"></i>Holiday</span>
      ${S.cfg.off_enabled ? `<span><i class="sw off"></i>${esc(S.cfg.off_label)}</span>` : ''}<span><i class="sw closure"></i>Office closed</span>
      ${Object.values(S.days).some(t => t.some(x => x.kind === 'blackout')) ? '<span><i class="sw blk"></i>Blackout</span>' : ''}
      <span><i class="sw tent"></i>Tentative</span>
    </div>
    <div class="side-links">
      <button class="link" data-page="reports">${icon('chart')} Reports</button>
      <button class="link" data-page="tv">${icon('tv')} TV display</button>
      ${S.isAdmin ? `<button class="link" data-page="admin">${icon('settings')} Admin</button>` : ''}
      <button class="link" id="shareBtn">${icon('rss')} Subscribe &amp; export</button>
      <button class="link" id="helpBtn">${icon('keyboard')} Shortcuts</button>
    </div>`;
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
    <div class="pop-head" style="--c:${t.color}"><span class="pop-type">${dot(t)}${esc(t.label)}${r.tentative ? ' · Tentative' : ''}</span><button class="icon-btn sm" data-pop-close aria-label="Close">${icon('x')}</button></div>
    <div class="pop-body">
      <div class="pop-who">${avatar(r.name, r.email, 'lg')}<div><b>${esc(r.name)}</b><a href="mailto:${esc(r.email)}">${esc(r.email)}</a></div></div>
      <div class="pop-when">${icon('calendar')}<div><b>${esc(rangeText(r))}</b><span>${counts(r) ? fmtDays(workdays(r)) + ' · ' : ''}back ${esc(D.fmt(r.half_end ? r.end : nextWorkday(r.end), { weekday: 'long', month: 'short', day: 'numeric' }))}${r.half_end ? ' afternoon' : ''}</span></div></div>
      ${r.international ? intlLine(r) : ''}
      ${r.coverage ? `<div class="pop-line">${icon('shield')}<span>Backup: <b>${esc(r.coverage)}</b></span></div>` : ''}
      ${r.note ? `<div class="pop-note">${esc(r.note)}</div>` : ''}
      ${r.handoff ? `<div class="pop-handoff"><span class="pop-label">Hand-off notes</span><div>${esc(r.handoff)}</div></div>` : ''}
      ${r.series_id ? `<div class="pop-line muted">${icon('repeat')}<span>Part of a repeating series. Edits change this day only.</span></div>` : ''}
      ${r.notify.length ? `<div class="pop-line">${icon('mail')}<span>Notified: ${r.notify.map(e => esc(nameFor(e) || e)).join(', ')}</span></div>` : ''}
      ${others.length ? `<div class="pop-line muted">${icon('team')}<span>Also out: ${[...new Set(others.map(o => o.name))].slice(0, 5).map(esc).join(', ')}</span></div>` : ''}
    </div>
    <div class="pop-actions">
      ${ed ? `<button class="btn sm primary" data-edit="${r.id}">${icon('edit')} Edit</button>` : ''}
      <button class="btn sm ghost" data-autoreply="${r.id}" title="Copy an out-of-office auto-reply">${icon('reply')} Auto-reply</button>
      <a class="btn sm ghost" href="${esc(apiUrl('ics', { id: r.id, download: 1 }))}" download title="Add to your calendar (.ics)">${icon('download')} .ics</a>
      <button class="btn sm ghost" data-person="${esc(r.email.toLowerCase())}" title="Show only ${esc(r.name)}" aria-label="Show only ${esc(r.name)}">${icon('filter')}</button>
      <button class="btn sm ghost" data-history="${r.id}" title="Change history" aria-label="Change history">${icon('history')}</button>
      ${ed ? `<button class="btn sm ghost danger" data-delete="${r.id}" title="Cancel this time off">${icon('trash')}</button>` : ''}
    </div>`, anchor);
}

const ACTION_LABEL = { created: 'Booked', updated: 'Edited', cancelled: 'Cancelled', restored: 'Restored', settings: 'Settings', backup: 'Backup' };
function ago(ts) {
  const s = (Date.now() - new Date(ts)) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  if (s < 86400 * 7) return `${Math.round(s / 86400)} d ago`;
  return new Date(ts).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}
const whoName = e => (S.me?.email && e === S.me.email.toLowerCase()) ? 'You' : (nameFor(e) || e || 'Someone');
async function showHistory(id, btn) {
  const p = pop();
  let box = $('.pop-hist', p);
  if (box) { box.remove(); return; }
  btn.disabled = true;
  try {
    const { history } = await api('history', { params: { id } });
    box = document.createElement('div');
    box.className = 'pop-hist';
    box.innerHTML = `<span class="pop-label">History</span>` + (history.length
      ? `<ol>${history.map(h => `<li><b>${esc(ACTION_LABEL[h.action] || h.action)}</b> by ${esc(whoName(h.actor))} <span class="muted" title="${esc(new Date(h.at).toLocaleString())}">· ${esc(ago(h.at))}</span>${h.action === 'updated' ? `<div class="muted">${esc(h.summary)}</div>` : ''}</li>`).join('')}</ol>`
      : '<p class="muted small">No history recorded (booked before the change log existed).</p>');
    $('.pop-body', p).after(box);
    box.scrollIntoView({ block: 'nearest' });
  } catch (e) { toast(e.message, 'warn'); }
  finally { btn.disabled = false; }
}

function dayPopover(iso, anchor) {
  const list = between(iso, iso);
  const info = dayInfo(iso);
  showPopover(`
    <div class="pop-head"><span class="pop-type">${esc(D.fmt(iso, { weekday: 'long', month: 'long', day: 'numeric' }))}</span><button class="icon-btn sm" data-pop-close aria-label="Close">${icon('x')}</button></div>
    <div class="pop-body">${info.tags.length ? `<div class="tags">${dayTags(iso)}</div>` : ''}
      <ul class="people">${list.map(r => `<li><button data-req="${r.id}">${avatar(r.name, r.email)}<span><b>${esc(r.name)}</b><span>${dot(typeOf(r.type))}${esc(typeOf(r.type).label)}</span></span></button></li>`).join('')}</ul>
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
  el.innerHTML = `${kind === 'info' ? '' : icon(kind === 'ok' ? 'check' : 'alert')}<span>${esc(msg)}</span>`;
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
    start: pre.start || t, end: pre.end || pre.start || t, half_start: false, half_end: false, tentative: false, note: '', coverage: '', handoff: '',
  };
  $('#drawerEyebrow').textContent = r ? 'Editing request' : 'New request';
  $('#drawerTitle').textContent = r ? `${r.name}'s time off` : 'Request time off';
  $('#saveLabel').textContent = r ? 'Save changes' : 'Save request';
  $('#deleteBtn').hidden = !r;
  $('#typeGrid').innerHTML = S.cfg.types.map(ty => `<label class="type-card" style="--c:${ty.color}"><input type="radio" name="type" value="${esc(ty.id)}" ${ty.id === v.type ? 'checked' : ''}><span class="swatch"></span><span class="tl">${esc(ty.label)}</span></label>`).join('');
  $('#fStart').value = v.start; $('#fEnd').value = v.end;
  $('#fName').value = v.name; $('#fEmail').value = v.email;
  $('#fCoverage').value = v.coverage; $('#fNote').value = v.note; $('#fHandoff').value = v.handoff || '';
  $('#repeatRow').hidden = !!r;
  $('#fRepeat').value = '0'; $('#untilBox').hidden = true; $('#fUntil').value = '';
  $('#fTentative').checked = !!v.tentative;
  $('#fIntl').checked = !!v.international;
  syncIntl();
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
const intlCfg = () => S.cfg.international || { enabled: false };
const intlAllowed = type => { const c = intlCfg(); return !!c.enabled && (!c.types?.length || c.types.includes(type)); };
function syncIntl() {
  const c = intlCfg(), on = intlAllowed($('#typeGrid input:checked')?.value);
  $('#intlBox').hidden = !on;
  $('#intlLabel').textContent = c.label || 'International travel';
  const help = $('#intlHelp');
  help.hidden = !(on && $('#fIntl').checked && (c.help || c.link_url));
  if (!help.hidden) help.innerHTML = `${icon('globe')}<div><b>Extra approval needed.</b>${c.help ? ` ${esc(c.help)}` : ''}${c.link_url ? `<a href="${esc(c.link_url)}" target="_blank" rel="noopener">${esc(c.link_text || 'Start the approval')}${icon('external')}</a>` : ''}</div>`;
}
function intlLine(r) {
  const c = intlCfg();
  return `<div class="pop-line intl">${icon('globe')}<span><b>${esc(c.label || 'International travel')}</b>${c.link_url && canEdit(r) ? ` · <a href="${esc(c.link_url)}" target="_blank" rel="noopener">${esc(c.link_text || 'Approval steps')}</a>` : ''}</span></div>`;
}
function formValue() {
  return {
    type: $('#typeGrid input:checked')?.value,
    start: $('#fStart').value, end: $('#fEnd').value || $('#fStart').value,
    half_start: F.half.start, half_end: $('#fStart').value !== $('#fEnd').value && F.half.end,
    name: $('#fName').value.trim(), email: $('#fEmail').value.trim(),
    coverage: $('#fCoverage').value.trim(), note: $('#fNote').value.trim(),
    tentative: $('#fTentative').checked, notify: [...F.notify], send_email: $('#fSendEmail').checked,
    handoff: $('#fHandoff').value.trim(),
    international: intlAllowed($('#typeGrid input:checked')?.value) && $('#fIntl').checked,
    repeat: !F.editing && +$('#fRepeat').value ? { every_weeks: +$('#fRepeat').value, until: $('#fUntil').value } : null,
  };
}
/* Same expansion the server does, so the summary can show the count before saving. */
function repeatDates(v) {
  if (!v.repeat) return [[v.start, v.end]];
  const every = v.repeat.every_weeks, until = v.repeat.until;
  if (!until || until < v.start) return null;
  const span = D.diff(D.parse(v.start), D.parse(v.end));
  if (span >= 7 * every) return 'overlap';
  const out = [];
  for (let k = 0; k < 120; k++) {
    const a = D.add(D.parse(v.start), 7 * every * k);
    if (D.iso(a) > until) break;
    const occ = { ...v, start: D.iso(a), end: D.iso(D.add(a, span)) };
    if (workdays(occ) > 0) out.push([occ.start, occ.end]);
  }
  return out;
}
function blackoutHits(v, dates) {
  if (!counts(v)) return [];
  const hits = new Map();
  for (const [a, b] of dates) {
    for (let d = D.parse(a); D.iso(d) <= b; d = D.add(d, 1)) {
      const bo = dayInfo(D.iso(d)).blackout;
      if (bo && !(bo.exempt || []).includes(v.type)) hits.set(bo.name + bo.start, bo);
    }
  }
  return [...hits.values()];
}
const updateSummary = debounce(async () => {
  const v = formValue();
  const box = $('#fSummary');
  if (!v.start || !v.end) { box.innerHTML = ''; return; }
  if (v.end < v.start) { box.innerHTML = `<div class="sum-warn">${icon('alert')} The last day is before the first day.</div>`; return; }
  const lastYear = v.repeat?.until && v.repeat.until > v.end ? v.repeat.until : v.end;
  try { await ensureYears(+v.start.slice(0, 4), +lastYear.slice(0, 4)); } catch { /* summary is best-effort */ }
  const dates = repeatDates(v);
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
    ${skipped.hol.length || skipped.off || skipped.we ? `<div class="sum-free">${skipped.hol.map(h => `<span class="tag holiday">${esc(h)}</span>`).join('')}${skipped.off ? `<span class="tag offday">${skipped.off} × ${esc(S.cfg.off_label)}</span>` : ''}${skipped.we ? `<span class="tag">${plural(skipped.we, 'weekend day')}</span>` : ''}<span class="muted">don't count</span></div>` : ''}
    ${names.length ? `<div class="sum-also">${icon('team')} Also out: ${names.slice(0, 6).map(esc).join(', ')}${names.length > 6 ? ` +${names.length - 6}` : ''}</div>` : ''}
    ${tight.length ? `<div class="sum-warn">${icon('alert')} ${alert}+ people would be out on ${tight.slice(0, 3).map(d => esc(D.fmt(d, { month: 'short', day: 'numeric' }))).join(', ')}${tight.length > 3 ? '…' : ''}. You can still book it, just a heads-up.</div>` : ''}
    ${repeatSummary(v, dates)}
    ${Array.isArray(dates) ? blackoutHits(v, dates).map(bo => {
      const when = bo.start === bo.end ? D.fmt(bo.start, { month: 'short', day: 'numeric' }) : `${D.fmt(bo.start, { month: 'short', day: 'numeric' })} – ${D.fmt(bo.end, { month: 'short', day: 'numeric' })}`;
      return bo.mode === 'block'
        ? `<div class="sum-block">${icon('ban')} <span><b>${esc(bo.name)}</b> (${esc(when)}) is a blackout period. Time off can't be booked then${S.isAdmin ? ', but as an admin you can override it' : '. Ask an admin if you need an exception'}.</span></div>`
        : `<div class="sum-warn">${icon('alert')} <span><b>${esc(bo.name)}</b> (${esc(when)}): please avoid booking time off then if you can.</span></div>`;
    }).join('') : ''}`;
}, 60);

function repeatSummary(v, dates) {
  if (!v.repeat) return '';
  if (dates === null) return `<div class="sum-warn">${icon('repeat')} Pick the date the repeats end.</div>`;
  if (dates === 'overlap') return `<div class="sum-warn">${icon('alert')} Each repeat would overlap the next. Shorten the dates or repeat less often.</div>`;
  if (!dates.length) return `<div class="sum-warn">${icon('alert')} Every repeat lands on a weekend or holiday.</div>`;
  const total = dates.reduce((t, [a, b]) => t + workdays({ ...v, start: a, end: b }), 0);
  const last = dates[dates.length - 1][0];
  return `<div class="sum-repeat">${icon('repeat')} <span>Repeats <b>${dates.length} times</b>, last on ${esc(D.fmt(last, { weekday: 'short', month: 'short', day: 'numeric' }))} · ${esc(fmtDays(total))} in total${dates.length > 60 ? '. <b>The limit is 60.</b>' : ''}</span></div>`;
}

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
    ? `${icon('check')} Remembered from last time · <button type="button" class="link" id="clearNotify">Clear</button>`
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
    for (const r of res.requests || [res.request]) S.reqs.set(r.id, r);
    LS.set('lastNotify', v.notify); LS.set('lastType', v.type);
    if (!S.me.name && v.email.toLowerCase() === S.me.email.toLowerCase()) { S.me.name = v.name; LS.set('me', S.me); renderProfileBtn(); }
    for (const e of v.notify) if (!S.contacts.some(c => c.email === e)) S.contacts.push({ email: e, name: '' });
    closeForm();
    await render();
    flash(res.request.id);
    notifyToast(F.editing ? 'Changes saved' : (res.requests?.length > 1 ? `${res.requests.length} repeats booked` : 'Time off booked'), res.notification);
  } catch (e) {
    toast(e.message, 'warn');
  } finally { btn.disabled = false; btn.classList.remove('busy'); }
}
function notifyToast(prefix, n, action) {
  if (!n) return toast(prefix, 'ok', action);
  if (n.sent) toast(`${prefix}. Emailed ${n.recipients.length} ${n.recipients.length === 1 ? 'person' : 'people'}.`, 'ok', action);
  else if (n.error) toast(`${prefix}, but the email failed: ${n.error}`, 'warn', action);
  else toast(`${prefix}.`, 'ok', action);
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
  const later = r.series_id ? [...S.reqs.values()].filter(x => x.series_id === r.series_id && x.start > r.start).length : 0;
  $('#confirmSeriesRow').hidden = !later;
  $('#confirmSeries').checked = false;
  $('#confirmSeriesText').textContent = `Also cancel the ${plural(later, 'later repeat')} in this series`;
  $('#confirmDialog').showModal();
}
async function doDelete() {
  const id = pendingDelete; if (!id) return;
  $('#confirmDialog').close();
  try {
    const res = await api('delete', { method: 'POST', body: { id, send_email: $('#confirmNotify').checked, series: !$('#confirmSeriesRow').hidden && $('#confirmSeries').checked } });
    const ids = res.deleted_ids || [id];
    ids.forEach(x => S.reqs.delete(x));
    if (drawerOpen()) closeForm();
    renderView(); renderSidebar();
    const emailed = !!res.notification?.sent;
    notifyToast(ids.length > 1 ? `${ids.length} days cancelled` : 'Time off cancelled', res.notification, { label: 'Undo', run: () => restore(ids, emailed) });
  } catch (e) { toast(e.message, 'warn'); }
}

async function restore(ids, sendEmail = false) {
  try {
    const res = await api('restore', { method: 'POST', body: { ids, send_email: sendEmail } });
    for (const r of res.requests) S.reqs.set(r.id, r);
    renderView(); renderSidebar();
    flash(res.requests[0].id);
    notifyToast(res.requests.length > 1 ? `${res.requests.length} days restored` : 'Restored', res.notification);
    return true;
  } catch (e) { toast(e.message, 'warn'); return false; }
}

/* ------------------------------------------------------------------ profile */
let afterProfile = null;
function openProfile(first = false, then = null) {
  afterProfile = then;
  $('#profileTitle').textContent = first ? `Welcome to ${S.cfg?.app_title || 'Elsewhere'}` : 'Your profile';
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
  try { const b = await api('bootstrap'); S.isAdmin = b.is_admin; S.adminReady = b.admin_ready; S.adminNeedsKey = b.admin_needs_key; } catch { /* ignore */ }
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
    { label: 'Reports', sub: 'R · totals by person, type and month', icon: 'chart', run: () => setView('reports') },
    { label: 'TV display', sub: 'D · full-screen board for an office screen', icon: 'tv', run: () => setView('tv') },
    ...(S.isAdmin ? [{ label: 'Admin', sub: 'holidays, blackouts, change log, backups', icon: 'settings', run: () => setView('admin') }] : []),
    { label: 'Subscribe & export', sub: 'Outlook feed, CSV', icon: 'rss', run: openShare },
    { label: 'Edit my profile', sub: S.me?.email || '', icon: 'user', run: () => openProfile() },
    { label: 'Keyboard shortcuts', sub: '?', icon: 'keyboard', run: () => $('#helpDialog').showModal() },
    { label: S.mine ? 'Show everyone' : 'Show only my time off', sub: 'filter', icon: 'filter', run: () => { S.mine = !S.mine; LS.set('mineOnly', S.mine); renderView(); renderSidebar(); } },
    ...S.groups.map(g => ({ label: `Show ${g.name}`, sub: GROUP_KINDS.find(k => k[0] === g.kind)?.[1].replace(/s$/, '').toLowerCase() || 'group', icon: 'team', run: () => setGroup(g.id), kw: 'team program group ' + g.id })),
    ...(S.group ? [{ label: 'Show everyone', sub: 'clear team/program', icon: 'team', run: () => setGroup('') }] : []),
    ...THEMES.map(t => ({ label: `Theme: ${t.name}`, sub: 'theme', icon: 'palette', run: () => applyTheme(t.id), kw: 'theme ' + t.id })),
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
      return match(`${r.name} ${r.email} ${t.label} ${r.note} ${r.coverage} ${r.start} ${r.end} ${D.fmt(r.start, { month: 'long', year: 'numeric' })} ${r.tentative ? 'tentative' : ''} ${r.international ? 'international travel' : ''}`);
    }).sort((a, b) => Math.abs(D.diff(D.today(), D.parse(a.start))) - Math.abs(D.diff(D.today(), D.parse(b.start)))).slice(0, 8);
    if (reqs.length) groups.push(['Time off', reqs.map(r => ({ label: `${r.name}: ${typeOf(r.type).label}`, sub: rangeText(r) + (r.note ? ` · ${r.note}` : ''), typeColor: typeOf(r.type).color, run: () => jumpTo(r) }))]);
    const hols = Object.entries(S.days).flatMap(([iso, tags]) => tags.filter(t => t.kind !== 'offday' && match(`${t.name} ${iso}`)).map(t => [iso, t])).sort((a, b) => a[0].localeCompare(b[0]))
      .filter((h, i, all) => h[1].kind !== 'blackout' || all.findIndex(x => x[1].kind === 'blackout' && x[1].name === h[1].name && x[1].start === h[1].start) === i);
    const upcoming = hols.filter(h => h[0] >= todayIso()).slice(0, 4);
    if (upcoming.length) groups.push(['Holidays & blackouts', upcoming.map(([iso, t]) => ({ label: t.name, sub: (t.kind === 'blackout' ? (t.mode === 'block' ? 'Blackout, time off blocked · ' : 'Blackout · ') : '') + D.fmt(iso, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }), icon: t.kind === 'blackout' ? 'ban' : 'calendar', run: () => { S.cursor = D.parse(iso); setView('month'); } }))]);
    const cm = cmds.filter(c => match(`${c.label} ${c.kw || ''}`));
    if (cm.length) groups.push(['Commands', cm.slice(0, 6)]);
  } else {
    groups.push(['Quick actions', cmds.slice(0, 10)]);
  }
  P.items = groups.flatMap(g => g[1]);
  if (!fromRemote) P.idx = 0;
  let i = 0;
  $('#paletteResults').innerHTML = groups.length ? groups.map(([title, items]) => `<div class="pgroup">${esc(title)}</div>` + items.map(it => {
    const lead = it.av ? avatar(it.av[0], it.av[1], 'sm') : it.typeColor ? `<span class="pemo"><i class="tdot lg" style="--c:${it.typeColor}"></i></span>` : `<span class="pemo">${icon(it.icon)}</span>`;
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

/* ------------------------------------------------------------------ shared page helpers */
async function download(action, params = {}) {
  const url = new URL(apiUrl(action, { ...params, download: 1 }));
  const headers = { 'X-Requested-With': 'ooo' };
  if (S.me?.email) headers['X-OOO-User'] = S.me.email;
  const ak = LS.get('adminKey', ''); if (ak) headers['X-OOO-Admin-Key'] = ak;
  try {
    const res = await fetch(url, { headers, credentials: 'same-origin', cache: 'no-store' });
    if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error(d.error || `Server returned ${res.status}`); }
    const name = (res.headers.get('content-disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'download';
    const href = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement('a'), { href, download: name });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 4000);
  } catch (e) { toast(e.message, 'warn'); }
}
const num = n => (n % 1 ? n.toFixed(1) : String(n));
const niceMax = v => { if (v <= 0) return 1; const p = 10 ** Math.floor(Math.log10(v)); return [1, 2, 2.5, 5, 10].map(m => m * p).find(m => m >= v); };
async function reloadAll() {
  const b = await api('bootstrap');
  S.cfg = b.config; S.types = new Map(S.cfg.types.map(t => [t.id, t]));
  S.isAdmin = b.is_admin; S.adminReady = b.admin_ready; S.adminNeedsKey = b.admin_needs_key;
  S.years = new Set(); S.days = {}; S.reqs = new Map();
  const y = D.today().getUTCFullYear();
  await ensureYears(y, y + 1);
  renderSidebar();
}

/* ------------------------------------------------------------------ TV display */
let tvTimer = null, tvDay = '';
function renderTV(el) {
  const t = todayIso();
  tvDay = t;
  const today = between(t, t, true);
  const out = today.filter(counts);
  const other = today.filter(r => !counts(r));
  const backDay = r => (r.half_end && r.end === t ? t : nextWorkday(r.end));
  const until = D.iso(D.add(D.today(), 7));
  const soon = between(D.iso(D.add(D.today(), 1)), until, true).filter(r => r.start > t && counts(r));
  const info = dayInfo(t);
  const nextHol = Object.entries(S.days).filter(([iso, tags]) => iso > t && tags.some(isHolidayTag)).sort()[0];
  const blk = Object.entries(S.days).filter(([iso, tags]) => iso >= t && iso <= D.iso(D.add(D.today(), 30)) && tags.some(x => x.kind === 'blackout')).map(([, tags]) => tags.find(x => x.kind === 'blackout'))
    .filter((b, i, a) => a.findIndex(x => x.name === b.name && x.start === b.start) === i);
  const card = r => { const ty = typeOf(r.type); return `<div class="tv-card" style="--c:${ty.color}">${avatar(r.name, r.email, 'xl')}<div><b>${esc(r.name)}</b><span>${dot(ty)}${esc(ty.label)}${r.tentative ? ' · tentative' : ''}</span><span class="tv-back">Back ${esc(D.fmt(backDay(r), { weekday: 'short', month: 'short', day: 'numeric' }))}${r.half_end && r.end === t ? ' afternoon' : ''}</span></div></div>`; };
  const line = r => `<li>${avatar(r.name, r.email, 'sm')}<span><b>${esc(r.name)}</b><span>${dot(typeOf(r.type))}${esc(rangeText(r, { weekday: 'short', month: 'short', day: 'numeric' }))}</span></span></li>`;
  el.innerHTML = `<div class="tv">
    <header class="tv-head">
      <div class="tv-brand">${$('.brand .logo').outerHTML}<span><b>${esc(S.cfg.app_title || 'Elsewhere')}</b>${S.cfg.org_name ? `<span>${esc(S.cfg.org_name)}</span>` : ''}</span></div>
      <div class="tv-clock"><b id="tvTime"></b><span>${esc(D.fmt(t, { weekday: 'long', month: 'long', day: 'numeric' }))}</span></div>
      <div class="tv-ctl"><button class="btn ghost sm" id="tvFull">${icon('tv')} Full screen</button><button class="btn ghost sm" data-page="${esc(LS.get('lastView', 'month'))}">Exit <kbd>Esc</kbd></button></div>
    </header>
    <section class="tv-main">
      <div class="tv-hero"><span class="kicker">Out today</span><b>${out.length}</b>${info.holiday || info.off ? `<span class="tag ${info.holiday ? 'holiday' : 'offday'}">${esc((info.holiday || info.off).name)}</span>` : ''}</div>
      ${out.length ? `<div class="tv-grid ${out.length > 8 ? 'dense' : ''}">${out.map(card).join('')}</div>`
        : `<div class="tv-empty">${info.weekend || info.holiday || info.off ? `${esc(info.holiday?.name || info.off?.name || 'Weekend')}. Enjoy it.` : "Everyone's in today."}</div>`}
    </section>
    <aside class="tv-side">
      <section><h3>Coming up · next 7 days</h3>${soon.length ? `<ul class="tv-list">${soon.slice(0, 7).map(line).join('')}</ul>${soon.length > 7 ? `<p class="muted">+${soon.length - 7} more</p>` : ''}` : '<p class="muted">Nobody else is out this week.</p>'}</section>
      ${other.length ? `<section><h3>Also today</h3><ul class="tv-list">${other.map(line).join('')}</ul></section>` : ''}
      ${blk.length ? `<section><h3>Blackouts</h3>${blk.map(b => `<p class="tv-note">${icon(b.mode === 'block' ? 'ban' : 'alert')}<span><b>${esc(b.name)}</b> ${esc(D.fmt(b.start, { month: 'short', day: 'numeric' }))}${b.end !== b.start ? ' – ' + esc(D.fmt(b.end, { month: 'short', day: 'numeric' })) : ''}</span></p>`).join('')}</section>` : ''}
      ${nextHol ? `<section><h3>Next holiday</h3><p class="tv-note">${icon('calendar')}<span><b>${esc(nextHol[1].find(isHolidayTag).name)}</b> ${esc(D.fmt(nextHol[0], { weekday: 'short', month: 'short', day: 'numeric' }))} · in ${D.diff(D.today(), D.parse(nextHol[0]))} days</span></p></section>` : ''}
    </aside>
  </div>`;
  const tick = () => {
    const tm = $('#tvTime'); if (!tm || S.view !== 'tv') { clearInterval(tvTimer); tvTimer = null; return; }
    tm.textContent = new Date().toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
    if (todayIso() !== tvDay) refresh();
  };
  tick();
  if (!tvTimer) tvTimer = setInterval(tick, 15000);
  const ctl = $('.tv-ctl'); let idle;
  const wake = () => { ctl.classList.remove('idle'); clearTimeout(idle); idle = setTimeout(() => ctl.classList.add('idle'), 3000); };
  ['mousemove', 'keydown', 'touchstart'].forEach(ev => $('.tv').addEventListener(ev, wake, { passive: true }));
  wake();
  $('#tvFull').onclick = () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.())?.catch?.(() => {});
}

/* ------------------------------------------------------------------ reports */
const R = { preset: LS.get('reportPreset', 'year'), from: '', to: '', data: null, key: '' };
const REPORT_PRESETS = [['year', 'This year'], ['quarter', 'This quarter'], ['last12', 'Last 12 months'], ['lastyear', 'Last year'], ['custom', 'Custom']];
function reportRange() {
  const t = D.today(), y = t.getUTCFullYear();
  switch (R.preset) {
    case 'quarter': { const q = Math.floor(t.getUTCMonth() / 3) * 3; const a = new Date(Date.UTC(y, q, 1)); return [D.iso(a), D.iso(D.eom(D.addMonths(a, 2)))]; }
    case 'last12': return [D.iso(D.som(D.addMonths(t, -11))), D.iso(D.eom(t))];
    case 'lastyear': return [`${y - 1}-01-01`, `${y - 1}-12-31`];
    case 'custom': return [R.from || `${y}-01-01`, R.to || `${y}-12-31`];
    default: return [`${y}-01-01`, `${y}-12-31`];
  }
}
async function renderReports(el, force = false) {
  if (S.cfg.reports_admin_only && !S.isAdmin) {
    el.innerHTML = `<div class="empty big">${icon('lock')}<h3>Reports are for admins</h3><p>Your administrator has limited reports to admins.</p></div>`;
    return;
  }
  const [from, to] = reportRange();
  el.innerHTML = `<div class="page reports">
    <div class="page-tools">
      <div class="segmented sm" role="tablist" aria-label="Report period">${REPORT_PRESETS.map(([id, l]) => `<button role="tab" data-preset="${id}" aria-selected="${R.preset === id}">${l}</button>`).join('')}</div>
      <span class="rep-custom" ${R.preset === 'custom' ? '' : 'hidden'}><input type="date" id="repFrom" value="${from}" aria-label="From"><span>to</span><input type="date" id="repTo" value="${to}" aria-label="To"></span>
      <span class="spacer"></span>
      <button class="btn ghost sm" id="repCsv">${icon('download')} Download CSV</button>
    </div>
    <div id="repBody"><div class="loading">Loading…</div></div>
  </div>`;
  $('.page-tools .segmented', el).onclick = e => { const b = e.target.closest('[data-preset]'); if (!b) return; R.preset = b.dataset.preset; LS.set('reportPreset', R.preset); renderReports(el); };
  const onCustom = () => { R.from = $('#repFrom').value; R.to = $('#repTo').value; if (R.from && R.to && R.from <= R.to) renderReports(el); };
  $('#repFrom', el).onchange = onCustom; $('#repTo', el).onchange = onCustom;
  $('#repCsv', el).onclick = () => download('report_csv', { from, to });
  const key = from + to;
  if (force || R.key !== key || !R.data) {
    try { R.data = await api('report', { params: { from, to } }); R.key = key; }
    catch (e) { if ($('#repBody')) $('#repBody').innerHTML = `<div class="empty">${icon('alert')}<h3>Couldn't load the report</h3><p>${esc(e.message)}</p></div>`; return; }
  }
  if (S.view !== 'reports' || !$('#repBody')) return;
  $('#repBody').innerHTML = reportBody(R.data);
}
function reportBody(d) {
  const counted = S.cfg.types.filter(t => t.counts_as_time_off !== false);
  const active = d.people.filter(p => p.total > 0);
  const avg = active.length ? d.total / active.length : 0;
  const rangeLabel = `${D.fmt(d.from, { month: 'short', day: 'numeric', year: 'numeric' })} – ${D.fmt(d.to, { month: 'short', day: 'numeric', year: 'numeric' })}`;
  let html = `<p class="muted rep-range">${esc(rangeLabel)}</p>
  <div class="year-stats rep-stats">
    <div class="stat"><b>${num(d.total)}</b><span>working days off</span></div>
    <div class="stat"><b>${active.length}</b><span>people took time off</span></div>
    <div class="stat"><b>${num(Math.round(avg * 10) / 10)}</b><span>days per person, on average</span></div>
    <div class="stat"><b>${d.requests}</b><span>requests</span></div>
  </div>`;

  // monthly columns: one series, so no legend; the heading names it
  const max = niceMax(Math.max(0, ...d.months.map(m => m.days)));
  const peak = d.months.reduce((a, m) => (m.days > (a?.days || 0) ? m : a), null);
  const many = d.months.length > 14;
  html += `<section class="pcard rep-card"><h3>Working days off by month</h3>
    <div class="colchart" style="--n:${d.months.length}">
      <div class="cc-grid">${[max, max / 2, 0].map(v => `<span><i>${num(v)}</i></span>`).join('')}</div>
      <div class="cc-plot">${d.months.map(m => {
        const label = D.fmt(m.month + '-01', { month: 'long', year: 'numeric' });
        return `<div class="cc-col" role="img" tabindex="0" data-tip="${esc(label)}: ${esc(fmtDays(m.days))}" aria-label="${esc(label)}: ${esc(fmtDays(m.days))}">
          <span class="cc-bar" style="height:${(m.days / max) * 100}%">${peak && m === peak && m.days ? `<em>${num(m.days)}</em>` : ''}</span></div>`;
      }).join('')}</div>
      <div class="cc-x">${d.months.map(m => { const dd = D.parse(m.month + '-01'); const show = !many || dd.getUTCMonth() % 3 === 0; return `<span>${show ? esc(D.fmt(dd, many ? { month: 'short', year: '2-digit' } : { month: 'short' })) : ''}</span>`; }).join('')}</div>
    </div></section>`;

  // per person: stacked bars by type plus the numbers (the table is the accessible view)
  const usedTypes = S.cfg.types.filter(t => d.types[t.id]);
  const maxP = Math.max(1, ...d.people.map(p => p.total));
  html += `<section class="pcard rep-card"><div class="rep-head"><h3>By person</h3>
    <div class="legend-row">${counted.filter(t => d.types[t.id]).map(t => `<span>${dot(t)}${esc(t.label)} <b>${num(d.types[t.id])}</b></span>`).join('')}</div></div>
    ${d.people.length ? `<div class="rep-table-wrap"><table class="rep-table">
      <thead><tr><th>Person</th><th class="rep-barcol"><span class="sr">Chart</span></th><th class="num">Total</th>${usedTypes.map(t => `<th class="num">${esc(t.label)}${t.counts_as_time_off === false ? '<span class="nc">not counted</span>' : ''}</th>`).join('')}</tr></thead>
      <tbody>${d.people.map(p => `<tr>
        <td><span class="rep-who">${avatar(p.name, p.email, 'sm')}<b>${esc(p.name)}</b></span></td>
        <td class="rep-barcol"><span class="hbar" style="width:${(p.total / maxP) * 100}%">${counted.filter(t => p.by_type[t.id]).map(t => `<i style="flex:${p.by_type[t.id]};--c:${t.color}" data-tip="${esc(p.name)} · ${esc(t.label)}: ${esc(fmtDays(p.by_type[t.id]))}"></i>`).join('')}</span></td>
        <td class="num"><b>${num(p.total)}</b></td>
        ${usedTypes.map(t => `<td class="num ${t.counts_as_time_off === false ? 'muted' : ''}">${p.by_type[t.id] ? num(p.by_type[t.id]) : '<span class="muted">–</span>'}</td>`).join('')}
      </tr>`).join('')}</tbody></table></div>` : `<div class="empty">${icon('chart')}<p>No time off in this period.</p></div>`}
  </section>`;

  html += `<section class="pcard rep-card"><h3>Due for a break</h3><p class="muted small">People seen on the calendar in the last two years with no time off in the past six months and nothing booked.</p>
    ${d.stale.length ? `<ul class="people rep-stale">${d.stale.map(p => `<li><span class="row">${avatar(p.name, p.email)}<span><b>${esc(p.name)}</b><span>${p.last ? `Last time off ${esc(D.fmt(p.last, { month: 'short', day: 'numeric', year: 'numeric' }))}` : 'No time off in the last two years'}</span></span></span></li>`).join('')}</ul>` : `<p class="small">${icon('check')} Everyone has had time off in the last six months.</p>`}
  </section>`;
  return html;
}

/* ------------------------------------------------------------------ admin */
const A = { tab: 'settings', settings: null, audit: [], more: false, q: '' };
const MONTH_OPTS = sel => Array.from({ length: 12 }, (_, i) => `<option value="${i + 1}" ${+sel === i + 1 ? 'selected' : ''}>${esc(D.fmt(new Date(Date.UTC(2000, i, 1)), { month: 'short' }))}</option>`).join('');
const WD_OPTS = sel => ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].map((w, i) => `<option value="${w}" ${sel === w ? 'selected' : ''}>${esc(D.fmt(new Date(Date.UTC(2024, 0, 1 + i)), { weekday: 'long' }))}</option>`).join('');
const N_OPTS = sel => [[1, '1st'], [2, '2nd'], [3, '3rd'], [4, '4th'], [-1, 'Last']].map(([v, l]) => `<option value="${v}" ${+sel === v ? 'selected' : ''}>${l}</option>`).join('');
const RULES = [['fixed', 'Same date every year'], ['nth_weekday', 'A weekday of the month'], ['date', 'One-off date'], ['easter', 'Relative to Easter']];

function holidayFields(h) {
  switch (h.rule || 'fixed') {
    case 'nth_weekday': return `<select data-k="n" aria-label="Which">${N_OPTS(h.n ?? 1)}</select><select data-k="weekday" aria-label="Weekday">${WD_OPTS(h.weekday || 'mon')}</select><span>of</span><select data-k="month" aria-label="Month">${MONTH_OPTS(h.month || 1)}</select><label class="inline-num">+<input type="number" data-k="offset_days" value="${h.offset_days || 0}" min="-30" max="30" aria-label="Days after">days</label>`;
    case 'date': return `<input type="date" data-k="date" value="${esc(h.date || '')}" aria-label="Date">`;
    case 'easter': return `<label class="inline-num"><input type="number" data-k="offset_days" value="${h.offset_days || 0}" min="-60" max="60" aria-label="Days from Easter"> days from Easter Sunday</label>`;
    default: return `<select data-k="month" aria-label="Month">${MONTH_OPTS(h.month || 1)}</select><input type="number" data-k="day" value="${h.day || 1}" min="1" max="31" class="w-day" aria-label="Day"><label class="toggle sm"><input type="checkbox" data-k="observed" ${h.observed ? 'checked' : ''}><span class="track"></span><span>Weekday off if it falls on a weekend</span></label>`;
  }
}
const holidayRow = h => `<div class="ed-row hol-row" data-extra="${esc(JSON.stringify({ from_year: h.from_year, until_year: h.until_year }))}">
  <input data-k="name" value="${esc(h.name || '')}" placeholder="Holiday name" aria-label="Name">
  <select data-k="rule" aria-label="Rule">${RULES.map(([v, l]) => `<option value="${v}" ${(h.rule || 'fixed') === v ? 'selected' : ''}>${l}</option>`).join('')}</select>
  <span class="hol-fields">${holidayFields(h)}</span>
  <button class="icon-btn sm" data-rm-row aria-label="Remove">${icon('trash')}</button></div>`;
const rangeRow = (c, blackout) => `<div class="ed-row range-row">
  <input data-k="name" value="${esc(c.name || '')}" placeholder="${blackout ? 'e.g. Release freeze' : 'e.g. Office move'}" aria-label="Name">
  <input type="date" data-k="start" value="${esc(c.start || '')}" aria-label="First day"><span>to</span><input type="date" data-k="end" value="${esc(c.end || c.start || '')}" aria-label="Last day">
  ${blackout ? `<select data-k="mode" aria-label="Rule"><option value="warn" ${c.mode !== 'block' ? 'selected' : ''}>Warn only</option><option value="block" ${c.mode === 'block' ? 'selected' : ''}>Block booking</option></select>
  <label class="check sm"><input type="checkbox" data-k="sick_ok" ${(c.exempt_types || ['sick']).includes('sick') ? 'checked' : ''}><span>Sick leave allowed</span></label>` : ''}
  <button class="icon-btn sm" data-rm-row aria-label="Remove">${icon('trash')}</button></div>`;
function readRows(box, kind) {
  return $$('.ed-row', box).map(row => {
    const o = {};
    $$('[data-k]', row).forEach(i => { o[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value; });
    if (kind === 'holiday') {
      const extra = JSON.parse(row.dataset.extra || '{}');
      for (const k of ['month', 'day', 'n', 'offset_days']) if (o[k] !== undefined) o[k] = +o[k];
      Object.entries(extra).forEach(([k, v]) => { if (v != null) o[k] = v; });
    }
    if (kind === 'blackout') { o.exempt_types = o.sick_ok ? ['sick'] : []; delete o.sick_ok; }
    return o;
  }).filter(o => o.name || o.start || o.date);
}

async function renderAdmin(el) {
  if (!S.isAdmin) { el.innerHTML = `<div class="empty big">${icon('lock')}<h3>Admins only</h3><p>Ask an admin to add your email to <code>permissions.admins</code> in config.json.</p></div>`; return; }
  if (!S.adminReady) {
    el.innerHTML = S.adminNeedsKey
      ? `<div class="page admin"><form class="pcard key-card" id="keyForm">${icon('lock')}<h3>Enter the admin key</h3><p class="muted">This server doesn't use Windows/Apache login, so admin tools are protected by the <code>admin_key</code> in config.json. It's kept in this browser after you enter it.</p><div class="key-row"><input type="password" id="adminKey" autocomplete="current-password" placeholder="Admin key" aria-label="Admin key"><button class="btn primary">Unlock</button></div></form></div>`
      : `<div class="empty big">${icon('lock')}<h3>Admin tools are locked</h3><p>Turn on Apache login (so the server knows who you are), or set <code>permissions.admin_key</code> in config.json. See the README.</p></div>`;
    const f = $('#keyForm');
    if (f) f.onsubmit = async e => {
      e.preventDefault();
      LS.set('adminKey', $('#adminKey').value);
      const b = await api('bootstrap').catch(() => ({}));
      S.adminReady = !!b.admin_ready;
      if (S.adminReady) { toast('Admin tools unlocked', 'ok'); renderAdmin(el); }
      else { LS.set('adminKey', ''); toast("That key didn't work", 'warn'); }
    };
    return;
  }
  const tabs = [['settings', 'Settings'], ['log', 'Change log'], ['deleted', 'Cancelled requests'], ['backups', 'Backups']];
  el.innerHTML = `<div class="page admin">
    <div class="page-tools"><div class="segmented sm" role="tablist" aria-label="Admin sections">${tabs.map(([id, l]) => `<button role="tab" data-atab="${id}" aria-selected="${A.tab === id}">${l}</button>`).join('')}</div></div>
    <div id="adminBody"><div class="loading">Loading…</div></div></div>`;
  $('.page-tools .segmented', el).onclick = e => { const b = e.target.closest('[data-atab]'); if (b) { A.tab = b.dataset.atab; renderAdmin(el); } };
  const body = $('#adminBody');
  try {
    if (A.tab === 'settings') await adminSettings(body);
    else if (A.tab === 'log') await adminLog(body, true);
    else if (A.tab === 'deleted') await adminDeleted(body);
    else await adminBackups(body);
  } catch (e) {
    body.innerHTML = `<div class="empty">${icon('alert')}<h3>Couldn't load this</h3><p>${esc(e.message)}</p></div>`;
    if (/admin key/i.test(e.message)) { LS.set('adminKey', ''); S.adminReady = false; }
  }
}

async function adminSettings(body) {
  const st = A.settings = await api('admin_settings');
  const v = st.values, ov = new Set(st.overridden);
  const badge = keys => keys.some(k => ov.has(k)) ? `<span class="pill">Edited here</span>` : '';
  const foot = (keys, id) => `<div class="card-foot">${keys.some(k => ov.has(k)) ? `<button class="btn ghost sm" data-reset="${keys.join(',')}">Reset to config file</button>` : ''}<span class="spacer"></span><button class="btn primary sm" data-save="${id}">Save</button></div>`;
  const of = v.off_fridays || {}, dg = v.digest || {}, rm = v.reminders || {}, it = v.international || {};
  const y = D.today().getUTCFullYear();
  body.innerHTML = `<div class="admin-grid">
    <section class="pcard" data-sec="general"><h3>General ${badge(['org_name', 'staffing_alert'])}</h3>
      <div class="field two"><label>Team name<input id="sOrg" value="${esc(v.org_name || '')}" maxlength="120"></label>
      <label>Staffing alert<input id="sAlert" type="number" min="0" max="999" value="${v.staffing_alert || 0}"><span class="hint">Warn when this many people are out at once. 0 turns it off.</span></label></div>
      ${foot(['org_name', 'staffing_alert'], 'general')}</section>

    <section class="pcard" data-sec="emails"><h3>Scheduled emails ${badge(['digest', 'reminders'])}</h3>
      <label class="toggle"><input type="checkbox" id="sDigest" ${dg.enabled ? 'checked' : ''}><span class="track"></span><span><b>Weekly “who's out” digest</b></span></label>
      <div class="field two"><label>Send on<select id="sDigestDay">${WD_OPTS(dg.weekday || 'mon')}</select></label>
      <label>Recipients<input id="sDigestTo" value="${esc((dg.recipients || []).join(', '))}" placeholder="team@company.com, lead@company.com"></label></div>
      <label class="toggle sm"><input type="checkbox" id="sDigestNext" ${dg.include_next_week !== false ? 'checked' : ''}><span class="track"></span><span>Include next week</span></label>
      <label class="toggle"><input type="checkbox" id="sRemind" ${rm.enabled !== false ? 'checked' : ''}><span class="track"></span><span><b>Day-before reminders</b> with an auto-reply, hand-off and backup checklist</span></label>
      <p class="hint">${icon('alert')} Both are sent by the scheduled job (<code>api/scheduled.py daily</code>). Set it up once with cron; see the README.${st.notifications_enabled ? '' : ' <b>Email is turned off in config.json</b>, so nothing will be sent.'}</p>
      ${foot(['digest', 'reminders'], 'emails')}</section>

    <section class="pcard wide" data-sec="intl"><h3>International travel ${badge(['international'])}</h3>
      <p class="hint">Adds a tick box to the request form. When it's ticked, people see this help text and link, and it's included in the email and their day-before reminder.</p>
      <label class="toggle"><input type="checkbox" id="sIntlOn" ${it.enabled ? 'checked' : ''}><span class="track"></span><span>Show the international travel tick box</span></label>
      <div class="field two"><label>Tick box label<input id="sIntlLabel" value="${esc(it.label || 'International travel')}" maxlength="60"></label>
      <label>Link text<input id="sIntlLinkText" value="${esc(it.link_text || '')}" maxlength="80" placeholder="Start international travel approval"></label></div>
      <div class="field"><label>Approval link<input id="sIntlUrl" type="url" value="${esc(it.link_url || '')}" maxlength="500" placeholder="https://intranet.example.com/travel/international"></label></div>
      <div class="field"><label>Help text<textarea id="sIntlHelp" rows="3" maxlength="800">${esc(it.help || '')}</textarea></label></div>
      <div class="field"><span class="lbl">Show it for</span><div class="nth-row">${(st.types || []).map(ty => `<label class="check sm"><input type="checkbox" data-intl-type="${esc(ty.id)}" ${!(it.types || []).length || it.types.includes(ty.id) ? 'checked' : ''}><span>${esc(ty.label)}</span></label>`).join('')}</div></div>
      ${foot(['international'], 'intl')}</section>

    <section class="pcard wide" data-sec="holidays"><h3>Holidays ${badge(['holidays'])}</h3>
      <div class="hol-layout"><div><div class="ed-list" id="holList">${(v.holidays || []).map(holidayRow).join('')}</div>
      <button class="btn ghost sm" data-add="holiday">${icon('plus')} Add a holiday</button></div>
      <aside class="hol-preview" tabindex="0" aria-label="Holiday preview"><h4>${y} &amp; ${y + 1}</h4><ul>${st.preview.map(p => `<li class="${p.date < todayIso() ? 'past' : ''}"><span>${esc(D.fmt(p.date, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }))}</span><b>${esc(p.name)}</b></li>`).join('')}</ul></aside></div>
      ${foot(['holidays'], 'holidays')}</section>

    <section class="pcard wide" data-sec="blackouts"><h3>Blackout periods ${badge(['blackouts'])}</h3>
      <p class="hint">Times people shouldn't be away, like release freezes or quarter end. <b>Warn only</b> shows a warning in the form. <b>Block booking</b> stops it (admins can still override).</p>
      <div class="ed-list" id="blkList">${(v.blackouts || []).map(b => rangeRow(b, true)).join('')}</div>
      <button class="btn ghost sm" data-add="blackout">${icon('plus')} Add a blackout</button>
      ${foot(['blackouts'], 'blackouts')}</section>

    <section class="pcard" data-sec="closures"><h3>Office closures ${badge(['closures'])}</h3>
      <p class="hint">Extra days the whole office is closed. They're shaded and don't count as time off.</p>
      <div class="ed-list" id="cloList">${(v.closures || []).map(c => rangeRow(c, false)).join('')}</div>
      <button class="btn ghost sm" data-add="closure">${icon('plus')} Add a closure</button>
      ${foot(['closures'], 'closures')}</section>

    <section class="pcard" data-sec="off"><h3>Off Fridays ${badge(['off_fridays'])}</h3>
      <label class="toggle"><input type="checkbox" id="sOffOn" ${of.enabled ? 'checked' : ''}><span class="track"></span><span>Shade off Fridays</span></label>
      <div class="field two"><label>Pattern<select id="sOffMode">${[['biweekly', 'Every other Friday'], ['nth_of_month', 'Certain Fridays of the month'], ['all', 'Every Friday'], ['list', 'Only the dates below']].map(([k, l]) => `<option value="${k}" ${of.mode === k ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
      <label>Label<input id="sOffLabel" value="${esc(of.label || 'Off Friday')}" maxlength="40"></label></div>
      <div class="field" data-off="biweekly"><label>One of the off Fridays<input type="date" id="sOffAnchor" value="${esc(of.anchor || '')}"></label></div>
      <div class="field" data-off="nth_of_month"><span class="lbl">Which Fridays</span><div class="nth-row">${[[1, '1st'], [2, '2nd'], [3, '3rd'], [4, '4th'], [5, '5th'], [-1, 'Last']].map(([n, l]) => `<label class="check sm"><input type="checkbox" data-nth="${n}" ${(of.nth || []).includes(n) ? 'checked' : ''}><span>${l}</span></label>`).join('')}</div></div>
      <div class="field two"><label>Extra off days<input id="sOffDates" value="${esc((of.dates || []).join(', '))}" placeholder="2027-07-02, …"></label>
      <label>Skip these<input id="sOffSkip" value="${esc((of.exclude || []).join(', '))}" placeholder="2027-12-24, …"></label></div>
      <label class="toggle sm"><input type="checkbox" id="sOffHol" ${of.skip_if_holiday !== false ? 'checked' : ''}><span class="track"></span><span>No off Friday when it's already a holiday</span></label>
      ${foot(['off_fridays'], 'off')}</section>
  </div>`;
  const syncOff = () => $$('[data-off]', body).forEach(f => { f.hidden = f.dataset.off !== $('#sOffMode').value; });
  syncOff();
  $('#sOffMode').onchange = syncOff;
  const today = todayIso();
  body.onclick = async e => {
    const t = e.target;
    let b;
    if ((b = t.closest('[data-rm-row]'))) return b.closest('.ed-row').remove();
    if ((b = t.closest('[data-add]'))) {
      const k = b.dataset.add;
      const box = { holiday: '#holList', blackout: '#blkList', closure: '#cloList' }[k];
      $(box).insertAdjacentHTML('beforeend', k === 'holiday' ? holidayRow({ rule: 'date', date: today }) : rangeRow({ start: today, end: today, mode: 'warn' }, k === 'blackout'));
      return $(box).lastElementChild.querySelector('input').focus();
    }
    if ((b = t.closest('[data-reset]'))) {
      if (!confirm('Go back to the values in config.json for this section?')) return;
      await saveSettings({ reset: b.dataset.reset.split(',') });
      return;
    }
    if ((b = t.closest('[data-save]'))) {
      const id = b.dataset.save;
      const list = s => s.split(/[,;\s]+/).map(x => x.trim()).filter(Boolean);
      const changes = {
        general: () => ({ org_name: $('#sOrg').value, staffing_alert: +$('#sAlert').value || 0 }),
        emails: () => ({ digest: { enabled: $('#sDigest').checked, weekday: $('#sDigestDay').value, recipients: list($('#sDigestTo').value), include_next_week: $('#sDigestNext').checked }, reminders: { enabled: $('#sRemind').checked } }),
        intl: () => {
          const all = $$('[data-intl-type]', body), on = all.filter(i => i.checked).map(i => i.dataset.intlType);
          return { international: { enabled: $('#sIntlOn').checked, label: $('#sIntlLabel').value, help: $('#sIntlHelp').value.trim(), link_url: $('#sIntlUrl').value.trim(), link_text: $('#sIntlLinkText').value, types: on.length === all.length ? [] : on } };
        },
        holidays: () => ({ holidays: readRows($('#holList'), 'holiday') }),
        blackouts: () => ({ blackouts: readRows($('#blkList'), 'blackout') }),
        closures: () => ({ closures: readRows($('#cloList'), 'closure') }),
        off: () => ({ off_fridays: { enabled: $('#sOffOn').checked, mode: $('#sOffMode').value, label: $('#sOffLabel').value, anchor: $('#sOffAnchor').value, nth: $$('[data-nth]:checked', body).map(i => +i.dataset.nth), dates: list($('#sOffDates').value), exclude: list($('#sOffSkip').value), skip_if_holiday: $('#sOffHol').checked } }),
      }[id]();
      b.disabled = true;
      try { await saveSettings({ changes }); } finally { b.disabled = false; }
    }
  };
  body.onchange = e => {
    const sel = e.target.closest('.hol-row [data-k="rule"]');
    if (sel) { const row = sel.closest('.hol-row'); $('.hol-fields', row).innerHTML = holidayFields({ rule: sel.value, date: today }); }
  };
}
async function saveSettings(payload) {
  try {
    await api('admin_settings', { method: 'POST', body: payload });
    toast(payload.reset ? 'Back to the config file values' : 'Saved. Everyone sees the change on their next refresh.', 'ok');
    await reloadAll();
    renderView();
  } catch (e) { toast(e.message, 'warn'); }
}

async function adminLog(body, fresh) {
  if (fresh) {
    body.innerHTML = `<div class="log-tools"><input type="search" id="logQ" placeholder="Filter by person or change…" value="${esc(A.q)}" aria-label="Filter the change log"></div><ol class="log" id="logList"></ol><div id="logMore"></div>`;
    $('#logQ').oninput = debounce(() => { A.q = $('#logQ').value.trim(); adminLog(body, true); }, 250);
    A.audit = [];
  }
  const before = A.audit.length ? A.audit[A.audit.length - 1].id : '';
  const res = await api('audit', { params: { before, q: A.q, limit: 50 } });
  A.audit.push(...res.entries); A.more = res.more;
  // A repeating booking writes one entry per repeat; show them as one row.
  const rows = [];
  for (const e of res.entries) {
    const prev = rows[rows.length - 1];
    if (prev && prev.at === e.at && prev.actor === e.actor && prev.action === e.action && prev.summary === e.summary) prev.times++;
    else rows.push({ ...e, times: 1 });
  }
  $('#logList').insertAdjacentHTML('beforeend', rows.map(e => `<li class="log-${esc(e.action)}">
    <span class="log-when" title="${esc(new Date(e.at).toLocaleString())}">${esc(new Date(e.at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }))}<span>${esc(new Date(e.at).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }))}</span></span>
    <span class="pill">${esc(ACTION_LABEL[e.action] || e.action)}</span>
    <span class="log-what"><span class="log-who"><b>${esc(whoName(e.actor))}</b>${e.request && e.request.name !== whoName(e.actor) ? ` · ${esc(e.request.name)}${e.request.deleted ? ' <span class="muted">(cancelled)</span>' : ''}` : ''}${e.times > 1 ? `<span class="times">× ${e.times}</span>` : ''}</span><span>${esc(e.summary)}</span></span>
  </li>`).join('') || (fresh ? `<li class="muted">Nothing here yet.</li>` : ''));
  $('#logMore').innerHTML = A.more ? `<button class="btn ghost sm" id="logMoreBtn">Load more</button>` : '';
  const m = $('#logMoreBtn'); if (m) m.onclick = () => adminLog(body, false);
}

async function adminDeleted(body) {
  const { requests } = await api('deleted');
  body.innerHTML = `<p class="hint">The last 100 cancelled requests. Restoring one puts it back on the calendar without emailing anyone.</p>` + (requests.length
    ? `<ul class="del-list">${requests.map(r => `<li>${avatar(r.name, r.email)}<span class="lmain"><b>${esc(r.name)}</b><span>${dot(typeOf(r.type))}${esc(typeOf(r.type).label)} · ${esc(rangeText(r))}</span></span><span class="muted small">Cancelled ${esc(ago(r.deleted_at))}</span><button class="btn ghost sm" data-restore="${r.id}">${icon('undo')} Restore</button></li>`).join('')}</ul>`
    : `<div class="empty">${icon('check')}<p>No cancelled requests.</p></div>`);
  body.onclick = async e => {
    const b = e.target.closest('[data-restore]'); if (!b) return;
    b.disabled = true;
    if (await restore([b.dataset.restore], false)) adminDeleted(body); else b.disabled = false;
  };
}

async function adminBackups(body) {
  const res = await api('backups');
  const kb = n => n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
  body.innerHTML = `<div class="pcard backup-card">
    <div class="backup-head"><div><h3>Database backups</h3><p class="muted small">${res.last_daily ? `Last scheduled backup: ${esc(D.fmt(res.last_daily, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }))}` : 'No scheduled backup has run yet. Set up <code>api/scheduled.py daily</code> (see the README).'}<br>Saved in <code>${esc(res.dir)}</code></p></div>
    <button class="btn primary sm" id="backupNow">${icon('download')} Back up now</button></div>
    ${res.backups.length ? `<ul class="backup-list">${res.backups.map(b => `<li><span><b>${esc(b.name)}</b><span class="muted small">${esc(new Date(b.modified).toLocaleString())} · ${kb(b.size)}</span></span><button class="btn ghost sm" data-dl="${esc(b.name)}">${icon('download')} Download</button></li>`).join('')}</ul>` : '<p class="muted">No backups yet.</p>'}
    <p class="hint">To restore, stop Apache (or just make sure nobody's saving), then copy a backup over <code>data/ooo.sqlite3</code>.</p></div>`;
  $('#backupNow').onclick = async e => {
    e.target.disabled = true;
    try { const r = await api('backup_now', { method: 'POST' }); toast(`Backed up to ${r.backup.name}`, 'ok'); adminBackups(body); }
    catch (err) { toast(err.message, 'warn'); e.target.disabled = false; }
  };
  body.onclick = e => { const b = e.target.closest('[data-dl]'); if (b) download('backup_download', { name: b.dataset.dl }); };
}

/* Chart tooltips: any [data-tip] gets a floating label on hover or focus. */
function bindTips() {
  const tip = $('#chartTip');
  const show = (el, x, y) => {
    tip.textContent = el.dataset.tip; tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.min(innerWidth - w - 8, Math.max(8, x - w / 2)) + 'px';
    tip.style.top = Math.max(8, y - h - 12) + 'px';
  };
  document.addEventListener('mousemove', e => { const el = e.target.closest?.('[data-tip]'); if (el) show(el, e.clientX, e.clientY); else tip.hidden = true; });
  document.addEventListener('focusin', e => { const el = e.target.closest?.('[data-tip]'); if (el) { const r = el.getBoundingClientRect(); show(el, r.left + r.width / 2, r.top); } });
  document.addEventListener('focusout', () => { tip.hidden = true; });
  document.addEventListener('scroll', () => { tip.hidden = true; }, true);
}

/* ------------------------------------------------------------------ view switch */
function setView(v) { if (v === 'reports') R.key = ''; S.view = v; if (!isPage(v)) LS.set('lastView', v); hidePopover(); document.body.classList.remove('side-open'); render(); }

/* ------------------------------------------------------------------ events */
function bind() {
  $('#brandLink').onclick = e => { e.preventDefault(); S.cursor = D.today(); render(); };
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
    if ((el = t.closest('[data-page]'))) return setView(el.dataset.page);
    if ((el = t.closest('[data-history]'))) return showHistory(el.dataset.history, el);
    if ((el = t.closest('[data-clear]'))) {
      const k = el.dataset.clear;
      if (k === 'person') S.person = null;
      if (k === 'mine') { S.mine = false; LS.set('mineOnly', false); }
      if (k === 'group') { S.group = ''; LS.set('group', ''); }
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
    else if (t.id === 'groupSel' || t.id === 'groupSelSide') setGroup(t.value);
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
    if (e.target.name === 'type') { updateSummary(); syncIntl(); }
    if (e.target.id === 'fIntl') syncIntl();
  });
  $('#quickDates').onclick = e => {
    const b = e.target.closest('[data-qa]'); if (!b) return;
    $('#fStart').value = b.dataset.qa; $('#fEnd').value = b.dataset.qb; renderHalf(); updateSummary();
  };
  $('#fEmail').addEventListener('input', updateSummary);
  $('#fRepeat').addEventListener('change', () => {
    const on = +$('#fRepeat').value > 0;
    $('#untilBox').hidden = !on;
    if (on && !$('#fUntil').value) $('#fUntil').value = D.iso(D.add(D.parse($('#fStart').value || todayIso()), 7 * 12));
    updateSummary();
  });
  $('#fUntil').addEventListener('change', updateSummary);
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
      if (S.view === 'tv' && !$('dialog[open]') && !drawerOpen()) return setView(LS.get('lastView', 'month'));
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
    else if (k === 'r' || k === 'R') setView('reports');
    else if (k === 'd' || k === 'D') setView('tv');
    else { const v = VIEWS.find(x => x.key === k); if (v) setView(v.id); }
  });

  addEventListener('resize', debounce(() => { if (S.view === 'month' || S.view === 'tv') renderView(); }, 150));
  addEventListener('hashchange', () => { if (readHash()) render(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
}

function readHash() {
  const m = location.hash.match(/^#\/(month|week|team|year|list|reports|admin|tv)(?:\/(\d{4}-\d{2}-\d{2}))?/);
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
  bindTips();
  applyTheme(LS.get('theme', document.documentElement.dataset.theme), false);
  try {
    const b = await api('bootstrap');
    S.cfg = b.config;
    S.identity = b.identity; S.identitySource = b.identity_source; S.isAdmin = b.is_admin;
    S.adminReady = b.admin_ready; S.adminNeedsKey = b.admin_needs_key;
  } catch (e) {
    showError(e);
    $('#rangeTitle').textContent = 'Offline';
    return;
  }
  const cfg = S.cfg;
  document.title = cfg.app_title || 'Elsewhere';
  $('#appTitle').textContent = cfg.app_title || 'Elsewhere';
  if (cfg.org_name) $('#appTitle').title = cfg.org_name;
  S.types = new Map(cfg.types.map(t => [t.id, t]));
  S.weekStart = LS.get('weekStart', cfg.week_start || 0);
  const wmap = { sun: 0, mon: 1, tue: 2, wed: 3, thu: 4, fri: 5, sat: 6 };
  S.weekend = new Set((cfg.weekend_days || []).map(d => wmap[String(d).slice(0, 3).toLowerCase()]).filter(x => x != null));
  if (!LS.get('theme', null)) applyTheme(cfg.default_theme || 'minimal', false);
  if (S.identitySource === 'server' && S.identity && (!S.me || S.me.email !== S.identity)) {
    S.me = { name: S.me?.name || '', email: S.identity }; LS.set('me', S.me);
  }
  renderProfileBtn();
  if (!readHash()) S.view = LS.get('defaultView', innerWidth < 720 ? 'list' : 'month');
  if (S.view === 'admin' && !S.isAdmin) S.view = 'month';
  await loadGroups();
  await render();
  loadContacts();
  if ((!S.me?.email || !S.me?.name) && S.view !== 'tv') openProfile(true);
  setInterval(() => { if (!document.hidden) refresh(); }, 120000);
}

init();
})();
