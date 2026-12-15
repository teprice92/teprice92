/* Hangar: the toolset's front door. Plain JS, no build step.
   Apps come from /toolset/apps.json. Each app can show a live line or two on its tile:
     "status": "contrail" | "elsewhere"   built-in readers for the bundled apps, or
     "status_url": "/myapp/api/status"     any app: GET returns {"lines": [{"text": "...", "tone": "warn|ok", "href": "..."}]}
   Everything degrades quietly: if an app is down or not installed, its tile just shows its description. */
'use strict';

const LS = {
  get(k, d) { try { const v = localStorage.getItem('ooo.' + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('ooo.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;
const THEMES = [['minimal', 'Studio'], ['midnight', 'Midnight'], ['editorial', 'Headline'], ['space', 'Deep Space'],
  ['rockets', 'Launch Day'], ['science', 'Lab'], ['beach', 'Beach'], ['coding', 'Terminal'], ['synthwave', 'Synthwave'],
  ['aurora', 'Aurora'], ['mountains', 'Alpine'], ['ocean', 'Deep Sea'], ['forest', 'Forest'], ['coffee', 'Coffee']];

const H = { cfg: { apps: [] }, local: LS.get('me', null), group: LS.get('group', ''), status: {}, contrail: null, elsewhere: null };

async function getJson(url, extra = {}) {
  const headers = { Accept: 'application/json', 'X-Requested-With': extra.xrw || 'hangar' };
  if (H.local?.email) headers['X-OOO-User'] = H.local.email;
  const res = await fetch(url, { headers, credentials: 'same-origin', cache: 'no-store' });
  if (!res.ok) throw new Error(`${res.status}`);
  return res.json();
}
const base = app => app.url.replace(/\/?$/, '/');
const isoDay = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const ago = iso => { const d = (Date.now() - new Date(iso).getTime()) / 864e5; return d < 1 ? 'today' : d < 2 ? 'yesterday' : `${Math.floor(d)} days ago`; };
const initials = s => (s || '?').replace(/@.*/, '').split(/[\s._-]+/).filter(Boolean).slice(0, 2).map(x => x[0].toUpperCase()).join('');

/* ------------------------------------------------------------------ readers for the bundled apps */
const READERS = {
  async contrail(app) {
    const api = base(app) + 'api/v1';
    const me = await getJson(`${api}/me`);
    const [rels, inbox, teams] = await Promise.all([
      getJson(`${api}/releases?days=7&limit=8`).catch(() => []),
      me.username ? getJson(`${api}/me/inbox`).catch(() => null) : null,
      getJson(`${api}/tenants?mine=true&members=true`).catch(() => []),
    ]);
    const waiting = inbox ? inbox.drafts.length + inbox.releases.length : 0;
    H.contrail = { app, me, rels, inbox, teams };
    const lines = [];
    if (waiting) lines.push({ text: `${plural(waiting, 'thing')} waiting for you`, tone: 'warn', href: base(app) + '#/me' });
    lines.push({ text: rels.length ? `${plural(rels.length, 'new release')} this week` : 'No new releases this week', href: base(app) + '#/releases' });
    return lines;
  },

  async elsewhere(app) {
    const api = base(app) + 'api/ooo.cgi';
    const today = new Date();
    const range = `from=${isoDay(today)}&to=${isoDay(addDays(today, 30))}`;
    const [boot, reqs, cal] = await Promise.all([
      getJson(`${api}?action=bootstrap`, { xrw: 'ooo' }),
      getJson(`${api}?action=requests&${range}`, { xrw: 'ooo' }),
      getJson(`${api}?action=calendar&${range}`, { xrw: 'ooo' }).catch(() => ({ days: {} })),
    ]);
    // Days nobody works (holidays, closures, off Fridays), so "back on" skips them.
    const closed = new Set(Object.entries(cal.days || {}).filter(([, v]) => v.some(x => ['holiday', 'closure', 'offday'].includes(x.kind))).map(([d]) => d));
    H.elsewhere = { app, boot, closed, reqs: reqs.requests || [], today: boot.today || isoDay(today) };
    return () => {  // worked out at render time, so it follows the team filter
      const { out } = whoIsOut();
      const t = currentTeam();
      const lines = [{ text: out.length ? `${plural(out.length, 'person', 'people')} out today${t ? ' in ' + t.name : ''}` : `Everyone${t ? ' in ' + t.name : ''} is in today` }];
      const email = (H.local?.email || boot.identity || '').toLowerCase();
      const mine = H.elsewhere.reqs.filter(r => r.email.toLowerCase() === email && r.end >= H.elsewhere.today).sort((a, b) => a.start.localeCompare(b.start))[0];
      if (mine) lines.push({ text: mine.start <= H.elsewhere.today ? `You're off until ${fmtDay(mine.end)}` : `Your next time off: ${fmtDay(mine.start)}`, tone: 'ok' });
      return lines;
    };
  },
};

async function readStatus(app) {
  if (READERS[app.status]) return READERS[app.status](app);
  if (app.status_url) return ((await getJson(app.status_url)).lines || []).slice(0, 3);
  return null;
}

/* ------------------------------------------------------------------ teams (shared with Elsewhere and Contrail) */
function myTeams() {
  const byId = new Map();
  for (const t of H.contrail?.teams || []) {
    if (Array.isArray(t.members)) byId.set(t.id, { id: t.id, name: t.name, kind: t.kind, members: t.members.map(m => String(m.username).toLowerCase()) });
  }
  const email = (H.local?.email || H.contrail?.me?.username || '').toLowerCase();
  for (const g of H.elsewhere?.boot?.config?.groups?.list || []) {
    if (!byId.has(g.id) && email && g.members.includes(email)) byId.set(g.id, g);
  }
  return [...byId.values()].sort((a, b) => (a.kind === 'functional' ? 0 : 1) - (b.kind === 'functional' ? 0 : 1) || a.name.localeCompare(b.name));
}
const currentTeam = () => myTeams().find(t => t.id === H.group) || null;

function renderTeams() {
  const teams = myTeams();
  if (H.group && !teams.some(t => t.id === H.group) && (H.contrail || H.elsewhere)) H.group = '';
  $('#teams').hidden = !teams.length;
  $('#teams').innerHTML = `<span class="lbl">Show</span>` +
    [{ id: '', name: 'Everyone' }, ...teams].map(t => `<button type="button" class="chip" data-team="${esc(t.id)}" aria-pressed="${t.id === H.group}">${esc(t.name)}</button>`).join('');
}

/* ------------------------------------------------------------------ out today */
function fmtDay(iso) {
  const d = new Date(iso + 'T12:00:00');
  const diff = Math.round((d - new Date(new Date().toDateString())) / 864e5);
  if (diff === 0) return 'today';
  if (diff === 1) return 'tomorrow';
  return d.toLocaleDateString(undefined, diff > 0 && diff < 7 ? { weekday: 'long' } : { weekday: 'short', day: 'numeric', month: 'short' });
}
const DOW = { sun: 0, mon: 1, tue: 2, wed: 3, thu: 4, fri: 5, sat: 6 };
function backOn(endIso) {
  const wk = (H.elsewhere?.boot?.config?.weekend_days || ['sat', 'sun']).map(x => DOW[String(x).toLowerCase().slice(0, 3)] ?? Number(x));
  const weekend = new Set(wk), closed = H.elsewhere?.closed || new Set();
  let d = addDays(new Date(endIso + 'T12:00:00'), 1);
  for (let i = 0; i < 40 && (weekend.has(d.getDay()) || closed.has(isoDay(d))); i++) d = addDays(d, 1);
  return fmtDay(isoDay(d));
}
function whoIsOut() {
  const E = H.elsewhere;
  if (!E) return { out: [], remote: [], later: [] };
  const types = Object.fromEntries((E.boot.config?.types || []).map(t => [t.id, t]));
  const team = currentTeam();
  const inTeam = r => !team || team.members.includes(r.email.toLowerCase());
  const offType = r => types[r.type]?.counts_as_time_off !== false;
  const now = E.reqs.filter(r => r.start <= E.today && r.end >= E.today && inTeam(r));
  const weekEnd = isoDay(addDays(new Date(E.today + 'T12:00:00'), 7));
  return {
    out: now.filter(offType), remote: now.filter(r => !offType(r)), types,
    later: E.reqs.filter(r => r.start > E.today && r.start <= weekEnd && inTeam(r) && offType(r)),
  };
}
function renderOut() {
  if (!H.elsewhere) return;
  const { out, remote, later, types } = whoIsOut();
  const team = currentTeam();
  const E = H.elsewhere;
  const row = r => {
    const t = types[r.type] || {};
    const half = (r.half_start && r.start === E.today) || (r.half_end && r.end === E.today);
    return `<li><span class="av" style="--c:${esc(t.color || 'var(--accent)')}">${esc(initials(r.name))}</span>
      <span class="person"><b>${esc(r.name)}</b><small>${esc(t.label || r.type)}${half ? ' · half day' : ''}${r.tentative ? ' · tentative' : ''}</small></span>
      <span class="when">back ${esc(backOn(r.end))}</span></li>`;
  };
  $('#outPanel').hidden = false;
  $('#out').innerHTML = (out.length ? `<ul class="people">${out.slice(0, 8).map(row).join('')}</ul>${out.length > 8 ? `<p class="more">and ${out.length - 8} more</p>` : ''}`
    : `<p class="empty">${team ? `Everyone in ${esc(team.name)} is in today.` : 'Everyone is in today.'}</p>`) +
    `<p class="foot-line">${[remote.length ? `${plural(remote.length, 'person', 'people')} working remotely` : '', later.length ? `${later.length} more out later this week` : ''].filter(Boolean).join(' · ')}
      <a href="${esc(base(E.app))}">Open the calendar →</a></p>`;
}

/* ------------------------------------------------------------------ waiting on you + new releases (Contrail) */
function renderContrail() {
  const C = H.contrail;
  if (!C) return;
  const b = base(C.app);
  $('#search').hidden = false;
  $('#needsPanel').hidden = false;
  if (!C.me.username) {
    $('#needs').innerHTML = `<p class="empty">Tell us who you are to see drafts and release notes waiting for you. <button class="link" type="button" data-who>Set it up</button></p>`;
  } else {
    const items = [
      ...(C.inbox?.releases || []).map(r => ({ href: `${b}#/release/${r.id}`, title: `${r.entry_name || r.gitlab_project} ${r.tag}`, sub: r.status === 'failed' ? 'Release notes failed: retry or write them' : 'Release notes to approve', tone: r.breaking ? 'warn' : '' })),
      ...(C.inbox?.drafts || []).map(e => ({ href: `${b}#/entry/${encodeURIComponent(e.id)}`, title: e.name, sub: e.ai?.drafted ? 'AI drafted this card: check it and publish' : 'Draft card to finish' })),
    ];
    $('#needs').innerHTML = items.length ? `<ul class="links">${items.slice(0, 6).map(i => `<li><a href="${esc(i.href)}"><b>${esc(i.title)}</b><small class="${i.tone}">${esc(i.sub)}</small></a></li>`).join('')}</ul>`
      : '<p class="empty ok">Nothing waiting on you.</p>';
  }
  $('#relPanel').hidden = false;
  $('#rels').innerHTML = C.rels.length ? `<ul class="links">${C.rels.slice(0, 5).map(r => `<li><a href="${b}#/release/${r.id}">
      <b>${esc(r.entry_name || r.gitlab_project)} <span class="tag">${esc(r.tag)}</span></b>
      <small>${r.breaking ? '<span class="warn">Breaking changes</span> · ' : ''}${esc(r.summary?.headline || '')}${r.summary?.headline ? ' · ' : ''}${ago(r.published_at || r.created_at)}</small></a></li>`).join('')}</ul>
      <p class="foot-line"><a href="${b}#/releases">All releases →</a></p>`
    : `<p class="empty">No new releases this week.</p><p class="foot-line"><a href="${b}#/releases">All releases →</a></p>`;
}

/* ------------------------------------------------------------------ page */
function renderApps() {
  const team = currentTeam();
  $('#apps').innerHTML = H.cfg.apps.map(a => {
    const raw = H.status[a.id];
    const st = typeof raw === 'function' ? raw() : raw;
    let href = a.url;
    if (a.status === 'contrail' && team && H.contrail?.teams?.some(t => t.id === team.id)) href = base(a) + '#/?tenant=' + encodeURIComponent(team.id);
    const lines = st === undefined ? '<li class="loading">Checking…</li>' : (st || []).map(l => `<li class="${esc(l.tone || '')}">${esc(l.text)}</li>`).join('');
    return `<a class="app" href="${esc(href)}" style="--app:${esc(a.color || 'var(--accent)')}">
      <img src="${esc(a.icon)}" alt="">
      <div class="txt"><b>${esc(a.name)}</b><span>${esc(a.description)}</span>${lines ? `<ul class="status">${lines}</ul>` : ''}</div>
      <svg class="go" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M8 7h9v9"/></svg></a>`;
  }).join('');
}

function renderHello() {
  const name = H.local?.name || (H.contrail?.me?.source === 'proxy' ? H.contrail.me.username : '') || '';
  const first = name.replace(/@.*/, '').split(/[\s._]+/)[0];
  const h = new Date().getHours();
  const hi = h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
  $('#greet').textContent = first ? `${hi}, ${first[0].toUpperCase() + first.slice(1)}.` : `${hi}.`;
  const org = H.contrail?.me?.org_name || H.elsewhere?.boot?.config?.org_name || '';
  $('#today').textContent = [org, new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })].filter(Boolean).join(' · ');
  const bits = [];
  if (H.elsewhere) { const { out } = whoIsOut(); const t = currentTeam(); bits.push(out.length ? `${plural(out.length, 'person', 'people')} ${out.length === 1 ? 'is' : 'are'} out${t ? ' in ' + t.name : ''} today` : `everyone${t ? ' in ' + t.name : ''} is in today`); }
  const waiting = H.contrail?.inbox ? H.contrail.inbox.drafts.length + H.contrail.inbox.releases.length : 0;
  if (waiting) bits.push(`${plural(waiting, 'thing')} ${waiting === 1 ? 'is' : 'are'} waiting on you`);
  else if (H.contrail?.rels?.length) bits.push(`${plural(H.contrail.rels.length, 'new release')} landed this week`);
  $('#summary').textContent = bits.length ? bits.join(', and ').replace(/^./, c => c.toUpperCase()) + '.' : (H.cfg.tagline || "The team's tools, all in one place.");
  const sso = H.contrail?.me?.source === 'proxy';
  const who = H.local?.name || (sso ? H.contrail.me.username : '');
  $('#meBtn').innerHTML = who ? `<span class="av">${esc(initials(who))}</span><span class="nm">${esc(who)}</span>` : '<span class="nm">Who are you?</span>';
  $('#meBtn').title = sso ? `Signed in as ${H.contrail.me.username}` : 'Set your name and email (shared with every tool)';
}

function renderAll() { renderHello(); renderTeams(); renderApps(); renderOut(); renderContrail(); }

function whoDialog() {
  if (H.contrail?.me?.source === 'proxy') return;
  const d = $('#who');
  $('#wName').value = H.local?.name || ''; $('#wEmail').value = H.local?.email || ''; $('#wTeam').value = H.local?.team || '';
  d.showModal();
}
$('#who').addEventListener('close', () => {
  if ($('#who').returnValue !== 'ok') return;
  H.local = { ...(H.local || {}), name: $('#wName').value.trim(), email: $('#wEmail').value.trim().toLowerCase(), team: $('#wTeam').value.trim() };
  LS.set('me', H.local);
  load();
});

async function load() {
  try {
    H.cfg = await getJson('/toolset/apps.json');
  } catch { H.cfg = { apps: [] }; }
  document.title = H.cfg.title || 'Hangar';
  H.status = {};
  renderAll();
  await Promise.all(H.cfg.apps.map(async a => {
    try { H.status[a.id] = await readStatus(a); } catch { H.status[a.id] = null; }
    renderAll();
  }));
}

/* ------------------------------------------------------------------ wiring */
$('#theme').innerHTML = THEMES.map(([id, n]) => `<option value="${id}">${n}</option>`).join('');
$('#theme').value = document.documentElement.dataset.theme;
$('#theme').addEventListener('change', e => { document.documentElement.dataset.theme = e.target.value; LS.set('theme', e.target.value); });
$('#meBtn').addEventListener('click', whoDialog);
document.addEventListener('click', e => {
  const chip = e.target.closest('[data-team]');
  if (chip) { H.group = chip.dataset.team; LS.set('group', H.group); renderAll(); }  // Elsewhere opens on the same team
  if (e.target.closest('[data-who]')) whoDialog();
});
$('#search').addEventListener('submit', e => {
  e.preventDefault();
  const q = $('#q').value.trim();
  if (H.contrail) location.href = base(H.contrail.app) + '#/' + (q ? '?q=' + encodeURIComponent(q) : '');
});
document.addEventListener('keydown', e => { if (e.key === '/' && document.activeElement?.tagName !== 'INPUT' && !$('#search').hidden) { e.preventDefault(); $('#q').focus(); } });
load();
