/* Contrail web UI. Vanilla JS, no build step. Talks only to the REST API (api/v1/...),
   so anything here can also be built by other tools. */
'use strict';

const API = 'api/v1';
const LS = { // same 'ooo.' keys as Elsewhere: shared theme + identity across the toolset
  get(k, d) { try { const v = localStorage.getItem('ooo.' + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('ooo.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const ICONS = {
  plus: '<path d="M12 5v14M5 12h14"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  palette: '<circle cx="13.5" cy="6.5" r="1.5"/><circle cx="17.5" cy="10.5" r="1.5"/><circle cx="8.5" cy="7.5" r="1.5"/><circle cx="6.5" cy="12.5" r="1.5"/><path d="M12 2a10 10 0 1 0 0 20c1.1 0 2-.9 2-2 0-.5-.2-1-.5-1.3-.3-.4-.5-.8-.5-1.3 0-1.1.9-2 2-2h2.4A5.6 5.6 0 0 0 22 9.8C22 5.5 17.5 2 12 2z"/>',
  sparkle: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
  tag: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0"/>',
  git: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="12" r="3"/><path d="M6 9v6M9 6h3a3 3 0 0 1 3 3v0"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  launch: '<path d="M7 17 17 7M8 7h9v9"/>',
  book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01"/>',
};
const icon = (n, cls = '') => `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n] || ''}</svg>`;

const THEMES = [ // ids match Elsewhere's themes.css
  ['minimal', 'Studio'], ['midnight', 'Midnight'], ['editorial', 'Headline'], ['space', 'Deep Space'],
  ['rockets', 'Launch Day'], ['science', 'Lab'], ['beach', 'Beach'], ['coding', 'Terminal'], ['synthwave', 'Synthwave'],
  ['aurora', 'Aurora'], ['mountains', 'Alpine'], ['ocean', 'Deep Sea'], ['forest', 'Forest'], ['coffee', 'Coffee'],
];

const S = { me: null, local: LS.get('me', null), tax: null, follows: null, tenants: [] };
const tenantName = id => S.tenants.find(t => t.id === id)?.name || id;
const KIND = { functional: 'Functional team', program: 'Program', group: 'Group' };
/* Restricted entries carry a lock and say who can see them. */
const lockHtml = e => e.visibility === 'restricted'
  ? `<span class="pill lock" title="Only visible to: ${esc((e.tenants || []).map(tenantName).join(', ') || 'the owner')}">${icon('lock')}${esc((e.tenants || []).length ? (e.tenants.length === 1 ? tenantName(e.tenants[0]) : e.tenants.length + ' teams') : 'Private')}</span>` : '';
/* Teams I can share with: my own, or all of them for admins. */
const shareable = () => S.tenants.filter(t => S.me?.is_admin || t.is_member);
const canRestrict = () => !(S.me?.source === 'browser' && S.me?.restricted_requires_sso);

/* ------------------------------------------------------------------ api */
async function api(method, path, body) {
  const headers = { 'X-Requested-With': 'contrail', Accept: 'application/json' };
  if (S.local?.email) headers['X-OOO-User'] = S.local.email;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const res = await fetch(`${API}${path}`, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined, credentials: 'same-origin', cache: 'no-store' });
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) {
    let msg = data?.detail || data?.error || `${res.status} ${res.statusText}`;
    if (Array.isArray(msg)) msg = msg.map(m => `${(m.loc || []).slice(1).join('.')}: ${m.msg}`).join('; ');
    throw new Error(msg);
  }
  return data;
}
const get = p => api('GET', p);
const post = (p, b = {}) => api('POST', p, b);

function toast(msg, err = false) {
  const t = document.createElement('div');
  t.className = 'toast' + (err ? ' err' : '');
  t.textContent = msg;
  $('#toasts').append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3000);
}
async function busy(btn, fn) {
  btn?.classList.add('busy');
  try { return await fn(); } catch (e) { toast(e.message, true); } finally { btn?.classList.remove('busy'); }
}
const qs = o => { const p = new URLSearchParams(); Object.entries(o).forEach(([k, v]) => { if (v !== '' && v != null && v !== false) p.set(k, v); }); const s = p.toString(); return s ? '?' + s : ''; };
const ago = iso => {
  if (!iso) return '';
  const d = (Date.now() - new Date(iso).getTime()) / 864e5;
  if (d < 1) return 'today'; if (d < 2) return 'yesterday'; if (d < 30) return `${Math.floor(d)} days ago`;
  if (d < 365) return `${Math.floor(d / 30)} mo ago`; return `${Math.floor(d / 365)} yr ago`;
};
const initials = s => (s || '?').replace(/@.*/, '').split(/[\s._-]+/).filter(Boolean).slice(0, 2).map(x => x[0].toUpperCase()).join('');
const label = s => String(s || '').replace(/-/g, ' ');

/* Tiny Markdown for release notes: headings, bullets, bold, links, quotes. Input is escaped first. */
function md(src) {
  const lines = esc(src || '').replace(/&lt;!--[\s\S]*?--&gt;/g, '').split('\n');
  let html = '', inList = false;
  const inline = s => s.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+|#[^)\s]*)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  for (const raw of lines) {
    const l = raw.trimEnd();
    if (/^- /.test(l)) { if (!inList) { html += '<ul>'; inList = true; } html += `<li>${inline(l.slice(2))}</li>`; continue; }
    if (inList) { html += '</ul>'; inList = false; }
    if (/^###? /.test(l)) html += `<h3>${inline(l.replace(/^#+ /, ''))}</h3>`;
    else if (/^&gt; /.test(l)) html += `<blockquote>${inline(l.slice(5))}</blockquote>`;
    else if (/^---$/.test(l)) html += '<hr>';
    else if (l) html += `<p>${inline(l)}</p>`;
  }
  return html + (inList ? '</ul>' : '');
}

/* ------------------------------------------------------------------ shared bits */
function tagsHtml(t = {}) {
  const out = [];
  if (t.type) out.push(`<span class="tag type">${esc(label(t.type))}</span>`);
  (t.discipline || []).forEach(x => out.push(`<span class="tag">${esc(label(x))}</span>`));
  (t.topics || []).slice(0, 4).forEach(x => out.push(`<span class="tag">#${esc(x)}</span>`));
  return `<div class="tags">${out.join('')}</div>`;
}
const matHtml = m => m ? `<span class="mat mat-${esc(m)}">${esc(label(m))}</span>` : '';
const riskHtml = (r, units) => `<span class="pill risk-${esc(r)}">${r === 'high' ? icon('alert') : ''}${esc(r)} risk${units ? ' · units/frames' : ''}</span>`;

/* Links: http(s) only (the API enforces this too). launch, repo and docs first, then any others. */
const safeUrl = u => /^https?:\/\//i.test(String(u || '')) ? String(u) : '';
const LINK_META = { launch: ['launch', 'Launch'], repo: ['git', 'Repo'], docs: ['book', 'Docs'] };
const linkRank = k => (k in LINK_META ? Object.keys(LINK_META).indexOf(k) : 9);
const linkList = e => Object.entries(e.links || {}).filter(([, v]) => safeUrl(v)).sort(([a], [b]) => linkRank(a) - linkRank(b));
const linkLabel = k => LINK_META[k]?.[1] || label(k).replace(/^\w/, c => c.toUpperCase());
const hostOf = u => { try { return new URL(u).host; } catch { return 'Open'; } };
function quickLinks(e) {
  const ls = linkList(e).filter(([k]) => LINK_META[k]);
  if (!ls.length) return '';
  return `<div class="quick">${ls.map(([k, v]) => `<a class="ql ${k === 'launch' ? 'ql-launch' : ''}" href="${esc(safeUrl(v))}" target="_blank" rel="noopener" title="${esc(linkLabel(k))}: ${esc(v)}" aria-label="${esc(linkLabel(k))}: ${esc(e.name)} (opens in a new tab)">${icon(LINK_META[k][0])}${k === 'launch' ? '<span>Launch</span>' : ''}</a>`).join('')}</div>`;
}

function card(e) {
  const rel = e.latest_release;
  /* The tile is an <article>; the title link stretches over it so the quick links can sit on top (no nested <a>). */
  return `<article class="card">
    <div class="row">${matHtml(e.tags?.maturity)}${e.status === 'draft' ? '<span class="pill status-draft">draft</span>' : ''}${lockHtml(e)}<span class="spacer"></span>${rel ? `<span class="faint small">${esc(rel.tag)}</span>` : ''}</div>
    <h3><a class="stretch" href="#/entry/${esc(e.id)}">${esc(e.name)}</a></h3>
    <p>${esc(e.summary)}</p>
    ${tagsHtml(e.tags)}
    <div class="meta"><span>${esc(e.owner_name || e.owner_username || 'unowned')}${e.owner_team ? ' · ' + esc(e.owner_team) : ''}</span>
    <span class="spacer"></span>${e.usage_count ? `<span title="People who said they use this">${icon('users')} ${e.usage_count}</span>` : ''}${quickLinks(e)}</div>
  </article>`;
}

function setTab(name) {
  $$('#tabs a').forEach(a => { if (a.dataset.tab === name) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
}
const main = () => $('#main');
const loading = () => { main().innerHTML = '<div class="cards">' + '<div class="skeleton"></div>'.repeat(6) + '</div>'; };
const needSignIn = () => { if (!S.me?.username) { profileDialog(true); return true; } return false; };

/* ------------------------------------------------------------------ discover */
let searchTimer = null;
async function viewDiscover(params) {
  setTab('discover');
  const st = { q: params.get('q') || '', discipline: params.get('discipline') || '', type: params.get('type') || '', maturity: params.get('maturity') || '', tenant: params.get('tenant') || '' };
  const myTeams = S.tenants.filter(t => t.is_member);
  const tax = S.tax;
  main().innerHTML = `
    <section class="hero">
      <span class="kicker">${esc(S.me?.org_name || 'Engineering')} · ${esc(S.me?.app_title || 'Contrail')}</span>
      <h1>Before you build it, see who's already flown it.</h1>
      <p>Tools, libraries, methods and datasets your colleagues already built. Search in plain words, or ask.</p>
      <form class="searchbar" id="searchForm" role="search">
        ${icon('search')}
        <input id="q" type="search" placeholder="e.g. convert wind tunnel data, loads from pressures, CI for C++" value="${esc(st.q)}" aria-label="Search the catalog" autocomplete="off">
        ${S.me?.ai ? `<button class="btn primary sm" id="askBtn" type="submit" title="Ask: the AI reads the best matches and tells you which fits">${icon('sparkle')}<span>Ask</span></button>` : ''}
      </form>
      <div class="filters" id="filters">
        <select class="chip" id="fDisc" aria-label="Discipline"><option value="">All disciplines</option>${tax.discipline.map(d => `<option value="${d}" ${d === st.discipline ? 'selected' : ''}>${label(d)}</option>`).join('')}</select>
        <select class="chip" id="fType" aria-label="Type"><option value="">Any type</option>${tax.type.map(d => `<option value="${d}" ${d === st.type ? 'selected' : ''}>${label(d)}</option>`).join('')}</select>
        <select class="chip" id="fMat" aria-label="Maturity"><option value="">Any maturity</option>${tax.maturity.map(d => `<option value="${d}" ${d === st.maturity ? 'selected' : ''}>${label(d)}</option>`).join('')}</select>
        ${myTeams.length ? `<select class="chip" id="fTenant" aria-label="Shared with team or program"><option value="">Everything I can see</option>
          ${['functional', 'program', 'group'].map(k => myTeams.filter(t => t.kind === k)).filter(g => g.length).map(g => `<optgroup label="${esc(KIND[g[0].kind])}s">${g.map(t => `<option value="${esc(t.id)}" ${t.id === st.tenant ? 'selected' : ''}>${esc(t.name)} only</option>`).join('')}</optgroup>`).join('')}</select>` : ''}
        <span class="spacer"></span><span class="muted small" id="count"></span>
      </div>
    </section>
    <div class="grid-2">
      <div><div id="answer"></div><div id="results"></div></div>
      <aside id="side"></aside>
    </div>`;

  const run = async () => {
    const p = { q: $('#q').value.trim(), discipline: $('#fDisc').value, type: $('#fType').value, maturity: $('#fMat').value, tenant: $('#fTenant')?.value || '' };
    history.replaceState(null, '', '#/' + qs(p));
    const res = await get('/entries' + qs({ ...p, limit: 60 }));
    $('#count').textContent = `${res.total} ${res.total === 1 ? 'entry' : 'entries'}${res.semantic ? ' · semantic' : ''}`;
    $('#results').innerHTML = res.results.length ? `<div class="cards">${res.results.map(h => card(h.entry)).join('')}</div>`
      : `<div class="empty"><h3>Nothing yet</h3><p>No one has shared this yet. If you build it, <a class="link" href="#/add">share it</a> so the next person doesn't have to.</p></div>`;
  };
  $('#q').addEventListener('input', () => { clearTimeout(searchTimer); $('#answer').innerHTML = ''; searchTimer = setTimeout(run, 250); });
  ['#fDisc', '#fType', '#fMat', '#fTenant'].forEach(s => $(s)?.addEventListener('change', run));
  $('#searchForm').addEventListener('submit', async ev => {
    ev.preventDefault();
    const q = $('#q').value.trim();
    if (!q || !S.me?.ai) return run();
    $('#answer').innerHTML = `<div class="answer"><span class="kicker">${icon('sparkle')} Thinking…</span><p class="muted">Reading the closest matches.</p></div>`;
    await busy($('#askBtn'), async () => {
      const tenant = $('#fTenant')?.value || '';
      const r = await post('/ai/ask', { question: q, ...(tenant ? { tenant } : {}) });
      const by = r.ai && r.ai_connection ? ` · ${esc(r.ai_connection)}` : '';
      const skipped = r.not_read ? `<p class="small faint" style="margin:6px 0 0">${icon('lock')} ${r.not_read} restricted ${r.not_read === 1 ? 'match is' : 'matches are'} listed below but ${r.not_read === 1 ? 'wasn\'t' : 'weren\'t'} read by this AI.${tenant ? '' : ' Pick a team above to ask with its own AI.'}</p>` : '';
      $('#answer').innerHTML = `<div class="answer"><span class="kicker">${icon('sparkle')} ${r.ai ? 'Answer' : 'Closest matches'}${by}</span><p>${esc(r.answer)}</p>${skipped}</div>`;
      if (r.entries.length) $('#results').innerHTML = `<div class="cards">${r.entries.map(card).join('')}</div>`;
    });
  });
  run().catch(e => toast(e.message, true));
  sidebar().catch(() => {});
}

async function sidebar() {
  const [stats, rels] = await Promise.all([get('/stats'), get('/releases?days=30&limit=6')]);
  $('#side').innerHTML = `
    <div class="panel"><div class="stat-row">
      <div class="stat"><b>${stats.entries}</b><span>entries</span></div>
      <div class="stat"><b>${stats.new_last_30_days}</b><span>new in 30 days</span></div>
      <div class="stat"><b>${stats.releases_last_30_days}</b><span>releases</span></div>
    </div></div>
    <div class="panel"><h3>Latest releases</h3>
      ${rels.length ? `<ul class="mini-list">${rels.map(r => `<li><a href="#/release/${r.id}">${esc(r.entry_name || r.gitlab_project)} ${esc(r.tag)}</a>
        <div class="row small"><span class="muted">${esc(r.summary?.headline || '')}</span></div>
        <div class="row small">${riskHtml(r.risk, r.units_flag)}<span class="faint">${ago(r.published_at)}</span></div></li>`).join('')}</ul>` : '<p class="muted small">No releases in the last 30 days.</p>'}
      <a class="link small" href="#/releases">All releases →</a></div>
    <div class="panel"><h3>Most reused</h3>
      ${stats.most_reused.length ? `<ul class="mini-list">${stats.most_reused.slice(0, 5).map(m => `<li><a href="#/entry/${esc(m.id)}">${esc(m.name)}</a><div class="small muted">${m.users} people · ${m.teams} teams</div></li>`).join('')}</ul>` : '<p class="muted small">Click “I use this” on an entry to count reuse.</p>'}
    </div>`;
}

/* ------------------------------------------------------------------ entry */
async function viewEntry(id) {
  setTab('discover');
  loading();
  let e, rels, deps, follows;
  try {
    [e, rels, deps] = await Promise.all([get(`/entries/${encodeURIComponent(id)}`), get(`/entries/${encodeURIComponent(id)}/releases`), get(`/entries/${encodeURIComponent(id)}/dependents`)]);
    follows = S.me?.username ? await loadFollows() : null;
  } catch (err) { main().innerHTML = `<div class="empty"><h3>Not found</h3><p>${esc(err.message)}</p><a class="link" href="#/">Back to Discover</a></div>`; return; }
  const iUse = deps.users.some(u => u.username === S.me?.username);
  const following = follows?.entries?.includes(e.id);
  const aiPending = e.ai?.drafted && !e.ai?.confirmed_by;
  const links = linkList(e);
  const launch = safeUrl(e.links?.launch);
  main().innerHTML = `
    ${aiPending && e.can_edit ? `<div class="banner info">${icon('sparkle')}<div><b>Drafted by AI. Is it right?</b>
      Check the details, fix anything that's off, then publish so others can find it.
      ${(e.ai.questions_for_owner || []).length ? `<ul>${e.ai.questions_for_owner.map(q => `<li>${esc(q)}</li>`).join('')}</ul>` : ''}</div></div>` : ''}
    ${e.status === 'archived' ? '<div class="banner">This entry is archived.</div>' : ''}
    ${e.visibility === 'restricted' ? `<div class="banner info restricted">${icon('lock')}<div><b>Restricted</b>Only ${(e.tenants || []).length ? 'members of ' + e.tenants.map(t => `<b class="inline">${esc(tenantName(t))}</b>`).join(', ') + ', the owner' : 'the owner'} and admins can see this. It won't appear in anyone else's search, digests or alerts.
      ${e.ai_route ? (e.ai_route.available ? `Only <b class="inline">${esc(e.ai_route.name)}</b>, which is cleared for ${(e.tenants || []).length > 1 ? 'all of these teams' : 'this team'}, reads it.` : 'No AI reads it: none is cleared for ' + ((e.tenants || []).length > 1 ? 'all of these teams' : 'this team') + '.') : ''}</div></div>` : ''}
    <div class="grid-2">
      <article>
        <div class="detail-head"><div style="flex:1;min-width:260px">
          <span class="kicker">${esc(label(e.tags?.type || 'entry'))}${e.status === 'draft' ? ' · draft' : ''}</span>
          <h1>${esc(e.name)}</h1>
          <p class="lead">${esc(e.summary)}</p>
          ${tagsHtml(e.tags)}
        </div></div>
        <div class="row" style="margin:18px 0 6px">
          ${launch ? `<a class="btn primary" href="${esc(launch)}" target="_blank" rel="noopener">${icon('launch')}<span>Launch</span></a>` : ''}
          ${e.status === 'published' ? `<button class="btn ${iUse ? 'on' : 'ghost'}" id="useBtn">${icon(iUse ? 'check' : 'users')}<span>${iUse ? 'You use this' : 'I use this'}</span></button>
          <button class="btn ${following ? 'on' : 'ghost'}" id="followBtn">${icon('bell')}<span>${following ? 'Following releases' : 'Follow releases'}</span></button>` : ''}
          ${e.can_edit ? `<a class="btn ghost" href="#/add?edit=${esc(e.id)}">Edit</a>
            ${e.status === 'draft' ? `<button class="btn primary" id="pubBtn">${icon('check')}<span>Looks right, publish</span></button><button class="btn danger" id="discardBtn">Discard</button>` : ''}
            ${e.status === 'published' ? '<button class="btn danger" id="archiveBtn">Archive</button>' : ''}` : ''}
        </div>
        <div class="prose">
          ${e.problem_solved ? `<h3>Problem it solves${aiMark(e, 'problem_solved')}</h3><p>${esc(e.problem_solved)}</p>` : ''}
          ${e.description ? `<h3>Details${aiMark(e, 'description')}</h3><p>${esc(e.description)}</p>` : ''}
          ${(e.inputs || []).length ? `<h3>Inputs</h3><ul>${e.inputs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
          ${(e.outputs || []).length ? `<h3>Outputs</h3><ul>${e.outputs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
        </div>
        <h3 style="margin-top:28px">Releases</h3>
        ${rels.length ? rels.map(relRow).join('') : `<p class="muted">No releases tracked yet.${e.gitlab_project ? ' Push a version tag (e.g. v1.2.0) and Contrail will summarise it.' : ''}</p>`}
      </article>
      <aside>
        <div class="panel"><dl class="kv">
          <dt>Owner</dt><dd>${esc(e.owner_name || e.owner_username || '—')}${e.owner_username && e.owner_name ? `<div class="small faint">${esc(e.owner_username)}</div>` : ''}</dd>
          ${e.owner_team ? `<dt>Team</dt><dd>${esc(e.owner_team)}</dd>` : ''}
          <dt>Maturity</dt><dd>${matHtml(e.tags?.maturity) || '—'}</dd>
          <dt>Visible to</dt><dd>${e.visibility === 'restricted' ? lockHtml(e) : `<span class="pill common">${icon('globe')}Everyone</span>`}</dd>
          ${e.latest_release ? `<dt>Latest</dt><dd><a class="link" href="#/release/${e.latest_release.release_id}">${esc(e.latest_release.tag)}</a> <span class="faint small">${esc(e.latest_release.date || '')}</span></dd>` : ''}
          ${e.gitlab_project ? `<dt>GitLab</dt><dd>${esc(e.gitlab_project)}</dd>` : ''}
          ${links.map(([k, v]) => `<dt>${esc(linkLabel(k))}</dt><dd><a class="link" href="${esc(safeUrl(v))}" target="_blank" rel="noopener" title="${esc(v)}">${esc(hostOf(v))} ↗</a></dd>`).join('')}
          ${e.ai_route && e.visibility === 'restricted' ? `<dt>AI</dt><dd>${e.ai_route.available ? esc(e.ai_route.name) : '<span class="faint">None cleared</span>'}</dd>` : ''}
          <dt>Used by</dt><dd>${e.usage_count} ${e.usage_count === 1 ? 'person' : 'people'}${e.usage_teams ? `, ${e.usage_teams} teams` : ''}</dd>
          <dt>Updated</dt><dd>${ago(e.updated_at)}</dd>
        </dl>
        ${e.access_note ? `<div class="banner" style="margin:14px 0 0">${icon('alert')}<div>${esc(e.access_note)}</div></div>` : ''}</div>
        <div class="panel"><h3>Depends on it</h3>
          ${deps.entries.length || deps.users.length ? `<ul class="mini-list">
            ${deps.entries.map(d => `<li><a href="#/entry/${esc(d.id)}">${esc(d.name)}</a><div class="small muted">${esc(d.owner_name || d.owner_username)}</div></li>`).join('')}
            ${deps.users.map(u => `<li>${esc(u.username)}<div class="small muted">${esc(u.team || '')}${u.project ? ' · ' + esc(u.project) : ''}${u.source === 'scan' ? ' · found in repo' : ''}</div></li>`).join('')}
          </ul><p class="small faint">These people hear about breaking releases.</p>` : '<p class="muted small">Nobody yet.</p>'}
        </div>
        ${(e.depends_on || []).length ? `<div class="panel"><h3>Built on</h3><ul class="mini-list">${e.depends_on.map(d => `<li><a href="#/entry/${esc(d)}">${esc(d)}</a></li>`).join('')}</ul></div>` : ''}
      </aside>
    </div>`;

  $('#useBtn')?.addEventListener('click', ev => { if (needSignIn()) return; busy(ev.currentTarget, async () => {
    if (iUse) await api('DELETE', `/entries/${e.id}/usage`); else await post(`/entries/${e.id}/usage`, { team: S.local?.team || '' });
    toast(iUse ? 'Removed' : 'Thanks! The owner can see their work is reused, and you\'ll hear about breaking changes.'); viewEntry(id);
  }); });
  $('#followBtn')?.addEventListener('click', ev => { if (needSignIn()) return; busy(ev.currentTarget, async () => {
    const f = await loadFollows();
    f.entries = following ? f.entries.filter(x => x !== e.id) : [...f.entries, e.id];
    S.follows = await api('PUT', '/me/follows', f); viewEntry(id);
  }); });
  $('#pubBtn')?.addEventListener('click', ev => busy(ev.currentTarget, async () => { await post(`/entries/${e.id}/publish`); toast('Published. Thanks for sharing!'); viewEntry(id); refreshInbox(); }));
  $('#archiveBtn')?.addEventListener('click', ev => confirm('Archive this entry? It disappears from search but its history is kept.') && busy(ev.currentTarget, async () => { await post(`/entries/${e.id}/archive`); viewEntry(id); }));
  $('#discardBtn')?.addEventListener('click', ev => confirm('Discard this draft?') && busy(ev.currentTarget, async () => { await api('DELETE', `/entries/${e.id}`); toast('Draft discarded'); location.hash = '#/me'; refreshInbox(); }));
}
const aiMark = (e, f) => (e.ai?.drafted && !e.ai?.confirmed_by && (e.ai.fields || []).includes(f)) ? '<span class="ai-mark">AI</span>' : '';

function relRow(r) {
  return `<a class="rel" href="#/release/${r.id}">
    <h3>${esc(r.entry_name || r.gitlab_project)} ${esc(r.tag)} ${r.status !== 'published' ? `<span class="pill status-draft">${esc(r.status)}</span>` : ''}</h3>
    <div class="row">${riskHtml(r.risk, r.units_flag)}${r.breaking ? '<span class="pill risk-high">breaking</span>' : ''}</div>
    <p>${esc(r.summary?.headline || r.error || '')}</p>
    <div class="small faint" style="grid-column:1/-1">${r.previous_tag ? `${esc(r.previous_tag)} → ${esc(r.tag)} · ` : ''}${r.stats?.commits ?? '?'} commits · ${r.stats?.merge_requests ?? '?'} MRs · ${ago(r.published_at || r.created_at)}</div>
  </a>`;
}

/* ------------------------------------------------------------------ releases */
async function viewReleases(params) {
  setTab('releases');
  const filter = params.get('f') || 'all';
  main().innerHTML = `<div class="page-head"><div><span class="kicker">GitLab tags, summarised</span><h1>Releases</h1></div><span class="spacer"></span>
    <div class="tabs-inline" role="tablist">${[['all', 'All'], ['breaking', 'Breaking'], ['mine', 'Awaiting approval']].map(([k, l]) => `<button role="tab" aria-selected="${k === filter}" data-f="${k}">${l}</button>`).join('')}</div></div>
    <div id="rels"><div class="skeleton"></div></div>`;
  $$('[data-f]').forEach(b => b.addEventListener('click', () => { location.hash = '#/releases?f=' + b.dataset.f; }));
  let rows;
  if (filter === 'mine') rows = S.me?.username ? (await get('/me/inbox')).releases : [];
  else rows = await get('/releases' + qs({ days: 180, limit: 100, breaking: filter === 'breaking' ? 'true' : '' }));
  $('#rels').innerHTML = rows.length ? rows.map(relRow).join('') : `<div class="empty"><h3>${filter === 'mine' ? 'Nothing to approve' : 'No releases yet'}</h3><p>When someone pushes a version tag to a tracked GitLab project, Contrail compares it with the previous release and writes the notes.</p></div>`;
}

async function viewRelease(id) {
  setTab('releases');
  loading();
  let r;
  try { r = await get(`/releases/${id}`); } catch (err) { main().innerHTML = `<div class="empty"><h3>Not found</h3><p>${esc(err.message)}</p></div>`; return; }
  const draft = r.status === 'draft' && r.can_approve;
  main().innerHTML = `
    ${r.units_flag ? `<div class="banner danger">${icon('alert')}<div><b>Units or coordinate frames changed</b>Check the breaking changes before you upgrade. Silent unit changes cause real engineering errors.</div></div>` : ''}
    ${draft ? `<div class="banner info">${icon('sparkle')}<div><b>AI-drafted notes are waiting for your approval</b>Edit anything that's off. Approving writes these notes to the GitLab release, updates the catalog card and alerts the people who depend on it.</div></div>` : ''}
    <div class="grid-2"><article>
      <span class="kicker">${esc(r.gitlab_project)}</span>
      <h1 style="margin:4px 0 8px;font:var(--display-weight) 28px/1.15 var(--font-display);letter-spacing:var(--display-track)">${esc(r.entry_name || r.gitlab_project)} ${esc(r.tag)}</h1>
      <div class="row" style="margin-bottom:16px">${riskHtml(r.risk, r.units_flag)}${r.breaking ? '<span class="pill risk-high">breaking</span>' : ''}<span class="pill status-draft">${esc(r.status)}</span></div>
      ${r.error ? `<div class="banner danger">${icon('alert')}<div><b>Summary failed</b><pre class="small" style="white-space:pre-wrap">${esc(r.error.slice(0, 600))}</pre></div></div>` : ''}
      ${draft ? `<div class="field"><label for="notes">Release notes (Markdown)</label><textarea class="input mono" id="notes">${esc(r.notes_md)}</textarea></div>
        <div class="row" style="margin-top:12px"><button class="btn primary" id="approveBtn">${icon('check')}<span>Approve and publish</span></button>
        <button class="btn ghost" id="regenBtn">${icon('sparkle')}<span>Regenerate</span></button><button class="btn ghost" id="previewBtn">Preview</button></div>
        <div class="prose panel" id="preview" style="margin-top:16px" hidden></div>`
      : `<div class="prose">${md(r.notes_md)}</div>`}
    </article><aside><div class="panel"><dl class="kv">
      <dt>Compared</dt><dd>${esc(r.previous_tag || 'first release')} → ${esc(r.tag)}</dd>
      <dt>Change</dt><dd>${esc(r.stats?.bump || '')}</dd>
      <dt>Commits</dt><dd>${r.stats?.commits ?? '—'}</dd><dt>MRs</dt><dd>${r.stats?.merge_requests ?? '—'}</dd>
      <dt>Files</dt><dd>${r.stats?.files ?? '—'} ${r.stats?.additions != null ? `<span class="faint small">+${r.stats.additions} −${r.stats.deletions}</span>` : ''}</dd>
      ${r.approved_by ? `<dt>Approved</dt><dd>${esc(r.approved_by)}</dd>` : ''}
      <dt>Links</dt><dd><a class="link" href="${esc(r.compare_url)}" target="_blank" rel="noopener">Diff ↗</a> · <a class="link" href="${esc(r.web_url)}" target="_blank" rel="noopener">GitLab ↗</a>${r.entry_id ? ` · <a class="link" href="#/entry/${esc(r.entry_id)}">Entry</a>` : ''}</dd>
    </dl></div>
    ${(r.stats?.unit_lines_sample || []).length ? `<div class="panel"><h3>Lines mentioning units or frames</h3><pre class="small" style="white-space:pre-wrap;margin:0;font-family:var(--font-mono)">${esc(r.stats.unit_lines_sample.join('\n'))}</pre></div>` : ''}
    </aside></div>`;
  $('#previewBtn')?.addEventListener('click', () => { const p = $('#preview'); p.hidden = !p.hidden; p.innerHTML = md($('#notes').value); });
  $('#approveBtn')?.addEventListener('click', ev => busy(ev.currentTarget, async () => {
    const res = await post(`/releases/${r.id}/approve`, { notes_md: $('#notes').value });
    toast(`Published${res.gitlab_updated ? ' to GitLab' : ''}. ${res.notified ? res.notified + ' people alerted.' : ''}`);
    if (res.gitlab_error) toast('GitLab: ' + res.gitlab_error, true);
    viewRelease(id); refreshInbox();
  }));
  $('#regenBtn')?.addEventListener('click', ev => busy(ev.currentTarget, async () => { await post(`/releases/${r.id}/regenerate`); toast('Regenerating. Refresh in a minute.'); }));
}

/* ------------------------------------------------------------------ add / edit */
async function viewAdd(params) {
  setTab('');
  if (needSignIn()) { main().innerHTML = '<div class="empty"><h3>Tell us who you are first</h3><p>So your work is credited to you.</p></div>'; return; }
  const editId = params.get('edit');
  if (editId) {
    const e = await get(`/entries/${encodeURIComponent(editId)}`);
    return renderForm(e, { edit: true });
  }
  const audienceOpts = canRestrict() ? shareable() : [];
  main().innerHTML = `
    <div class="page-head"><div><span class="kicker">Share your work</span><h1>What did you build?</h1></div></div>
    <div class="grid-2"><div class="panel">
      ${S.me?.ai ? `<p class="muted" style="margin-top:0">Point Contrail at a GitLab project or describe it in a few sentences. The AI drafts the card and you check it. It takes about a minute.</p>
      <div class="tabs-inline" role="tablist"><button role="tab" aria-selected="true" data-src="gitlab">${icon('git')} GitLab project</button><button role="tab" aria-selected="false" data-src="text">Describe it</button></div>
      <div id="srcGitlab" class="field"><label for="proj">Project path or URL</label><input class="input" id="proj" placeholder="aero/tools/wt-convert"><div class="hint">Contrail reads the README, layout, dependency files and recent commits.</div></div>
      <div id="srcText" class="field" hidden><label for="desc">Describe it, or paste a Confluence page or slide notes</label><textarea class="input" id="desc" placeholder="I wrote a MATLAB script that takes 6-DOF sim telemetry and makes the standard quick-look plots as a PDF…"></textarea></div>
      ${audienceOpts.length ? `<div class="field" style="margin-top:14px"><label for="aud">Who is it for?</label><select class="input" id="aud"><option value="">Everyone</option>
        ${audienceOpts.map(t => `<option value="${esc(t.id)}">${esc(t.name)} only</option>`).join('')}</select><div class="hint" id="audHint"></div></div>` : ''}
      <div class="row" style="margin-top:14px"><button class="btn primary" id="draftBtn">${icon('sparkle')}<span>Draft it for me</span></button><span class="spacer"></span><button class="link" id="manualBtn">Or fill it in yourself</button></div>`
      : `<p class="muted">AI drafting is switched off on this server.</p><button class="btn primary" id="manualBtn">Fill in the card</button>`}
    </div><aside class="panel"><h3>Why bother?</h3><p class="muted small" style="margin:0">Around 280 engineers can find your work instead of rebuilding it. You get credit (“used by 4 teams”), and people who depend on it hear about breaking releases automatically.</p></aside></div>`;
  let src = 'gitlab';
  $$('[data-src]').forEach(b => b.addEventListener('click', () => {
    src = b.dataset.src; $$('[data-src]').forEach(x => x.setAttribute('aria-selected', x === b));
    $('#srcGitlab').hidden = src !== 'gitlab'; $('#srcText').hidden = src !== 'text';
  }));
  const audHint = () => {
    const t = S.tenants.find(x => x.id === $('#aud')?.value);
    if (!$('#audHint')) return;
    $('#audHint').innerHTML = !t ? (S.me.ai_common ? 'Drafted by the company AI. Program-only work? Pick the program so its own AI reads it.' : 'There is no AI for work everyone can see on this server.')
      : t.ai?.available ? `${icon('lock')} Kept to ${esc(t.name)} and drafted by <b>${esc(t.ai.name)}</b>, which is cleared for it.`
      : `${icon('alert')} No AI is cleared for ${esc(t.name)} yet, so nothing will be sent to an AI. Fill it in yourself instead.`;
    $('#draftBtn').disabled = t ? !t.ai?.available : !S.me.ai_common;
  };
  $('#aud')?.addEventListener('change', audHint);
  if ($('#draftBtn')) audHint();
  $('#manualBtn').addEventListener('click', () => { const a = $('#aud')?.value; renderForm({ tags: {}, links: {}, ...(a ? { visibility: 'restricted', tenants: [a] } : {}) }, {}); });
  $('#draftBtn')?.addEventListener('click', ev => busy(ev.currentTarget, async () => {
    const body = src === 'gitlab'
      ? { gitlab_project: $('#proj').value.trim().replace(/^https?:\/\/[^/]+\//, '').replace(/\/-\/.*$/, '').replace(/\.git$/, '') }
      : { text: $('#desc').value.trim() };
    if ($('#aud')?.value) body.tenants = [$('#aud').value];
    if (!body.gitlab_project && !body.text) throw new Error('Enter a project or a description first');
    ev.currentTarget.querySelector('span').textContent = 'Reading and drafting…';
    const res = await post('/ai/draft', body);
    if (res.source?.existing_entry_id) { toast('That project is already in Contrail'); location.hash = '#/entry/' + res.source.existing_entry_id; return; }
    if (res.ai?.connection && res.ai.connection !== 'default') toast(`Drafted by ${res.ai.name}`);
    renderForm({ ...res.draft, owner_username: S.me.username, owner_name: S.local?.name || '', owner_team: S.local?.team || '' }, { similar: res.similar, fromAi: true });
  }));
}

const linkRow = (k, v) => `<div class="link-row"><input class="input lk" aria-label="Link label" placeholder="Label, e.g. dashboard" value="${esc(k)}">
  <input class="input lv" type="url" aria-label="Link address" placeholder="https://…" value="${esc(v)}"><button type="button" class="icon-btn" data-drop-link aria-label="Take this link off">${icon('x')}</button></div>`;

/* Plain-language help for the two required choices. */
const TYPE_HELP = {
  tool: 'An app or program people run', library: 'Code other people import', script: 'A script you run on your own data',
  method: 'A documented way of doing something', dataset: 'Data others can use', model: 'A simulation or analysis model',
  template: 'A starting point to copy', service: 'Something running that people call', 'test-setup': 'A rig, fixture or test harness',
};
const MATURITY_HELP = {
  experimental: 'Works on my machine', 'team-use': 'Used by my team', 'multi-team': 'Used by several teams',
  supported: 'Someone answers questions and fixes bugs', deprecated: "Don't start using it",
};
/* "Where can people get it?" Each choice shows only its own box. */
const SOURCES = [
  ['launch', 'launch', 'Open or run it', 'Web app, notebook, dashboard, install page'],
  ['repo', 'git', 'Code in GitLab', 'Its releases get summarised automatically'],
  ['docs', 'book', 'Docs or Confluence', 'How to use it, the method write-up'],
  ['other', 'link', 'Something else', 'Video, Teams channel, example data'],
];
/* What a type usually comes with, so the right box is already open. */
const TYPE_SOURCES = { tool: ['launch'], service: ['launch'], model: ['repo'], library: ['repo'], script: ['repo'], template: ['repo'],
  'test-setup': ['docs'], method: ['docs'], dataset: ['docs'] };

function renderForm(e, { edit = false, similar = [], fromAi = false } = {}) {
  const tax = S.tax, t = e.tags || {}, L = e.links || {};
  const chips = (cat, sel) => `<div class="tagpick" data-cat="${cat}">${tax[cat].map(v => `<button type="button" class="chip" aria-pressed="${(sel || []).includes(v)}" data-v="${v}">${label(v)}</button>`).join('')}</div>`;
  const pick = (cat, sel, help) => `<div class="choice" role="radiogroup" data-one="${cat}">${tax[cat].map(v => `<button type="button" class="chip" role="radio" aria-checked="${v === sel}" data-v="${v}" title="${esc(help[v] || '')}">${esc(label(v).replace(/^\w/, c => c.toUpperCase()))}</button>`).join('')}</div>`;
  const others = Object.entries(L).filter(([k]) => !LINK_META[k]);
  const on = new Set([...['launch', 'repo', 'docs'].filter(k => L[k]), ...(others.length ? ['other'] : [])]);
  let sourcesTouched = on.size > 0;
  const owner = edit || e.owner_username
    ? { name: e.owner_name || '', team: e.owner_team || '', user: e.owner_username || S.me.username }
    : { name: S.local?.name || '', team: S.local?.team || '', user: S.me.username };
  const ownerIsMe = owner.user === S.me.username;
  const findCount = (e.problem_solved ? 1 : 0) + (t.discipline || []).length + (t.topics || []).length;
  const extraCount = [e.description, (e.package_names || []).length, (e.depends_on || []).length, e.access_note].filter(Boolean).length;
  const tenantOpts = [...shareable(), ...S.tenants.filter(x => (e.tenants || []).includes(x.id) && !shareable().includes(x))];

  main().innerHTML = `
    <div class="page-head"><div><span class="kicker">${edit ? 'Edit entry' : fromAi ? 'AI draft: check it' : 'New entry'}</span><h1>${edit ? esc(e.name) : 'Share your work'}</h1></div></div>
    ${similar.length ? `<div class="banner">${icon('alert')}<div><b>This looks similar to work that already exists</b>Worth a quick look, or a chat with the owner, before going further:
      <ul>${similar.slice(0, 4).map(h => `<li><a class="link" href="#/entry/${esc(h.entry.id)}" target="_blank">${esc(h.entry.name)}</a> by ${esc(h.entry.owner_name || h.entry.owner_username)}: ${esc(h.entry.summary)}</li>`).join('')}</ul></div></div>` : ''}
    ${fromAi && (e.ai?.questions_for_owner || []).length ? `<div class="banner info">${icon('sparkle')}<div><b>The AI wasn't sure about:</b><ul>${e.ai.questions_for_owner.map(q => `<li>${esc(q)}</li>`).join('')}</ul></div></div>` : ''}
    <form class="form panel entry-form" id="entryForm" novalidate>

      <section class="fsec"><h2><span class="num">1</span>What is it?</h2>
        <div class="field"><label for="f_name">Name</label><input class="input" id="f_name" required value="${esc(e.name)}" placeholder="e.g. Wind tunnel CSV converter"></div>
        <div class="field"><label for="f_summary">One line on what it does</label><input class="input" id="f_summary" maxlength="300" value="${esc(e.summary)}" placeholder="e.g. Converts tunnel CSV exports to the standard HDF5 layout">
          <div class="hint">Shown on the card, in search results and in people's weekly digest.</div></div>
        <div class="field"><label id="l_type">Type</label>${pick('type', t.type, TYPE_HELP)}<div class="hint" id="typeHelp">${esc(TYPE_HELP[t.type] || 'Pick the closest one.')}</div></div>
        <div class="field"><label id="l_maturity">How ready is it?</label>${pick('maturity', t.maturity, MATURITY_HELP)}<div class="hint" id="matHelp">${esc(MATURITY_HELP[t.maturity] || 'So people know what they are getting.')}</div></div>
      </section>

      <section class="fsec"><h2><span class="num">2</span>Where can people get it?</h2>
        <div class="src-opts">${SOURCES.map(([k, ic, name, sub]) => `<button type="button" class="src-opt" data-src="${k}" aria-pressed="${on.has(k)}">${icon(ic)}<b>${name}</b><small>${sub}</small></button>`).join('')}</div>
        <div class="field" data-box="launch" ${on.has('launch') ? '' : 'hidden'}><label for="f_launch">Launch link</label><input class="input" id="f_launch" type="url" value="${esc(L.launch || '')}" placeholder="https://…"><div class="hint">Shows as a <b>Launch</b> button on the card.</div></div>
        <div class="field" data-box="repo" ${on.has('repo') ? '' : 'hidden'}><label for="f_repo">GitLab repo</label><input class="input" id="f_repo" type="url" value="${esc(L.repo || '')}" placeholder="https://gitlab…/group/project">
          <div class="hint" id="repoHint">${e.gitlab_project ? `Release tags on <b>${esc(e.gitlab_project)}</b> get summarised automatically.` : 'Paste the project page. New release tags then get summarised for you.'}</div></div>
        <div class="field" data-box="docs" ${on.has('docs') ? '' : 'hidden'}><label for="f_docs">Docs link</label><input class="input" id="f_docs" type="url" value="${esc(L.docs || '')}" placeholder="https://confluence…"></div>
        <div class="field" data-box="other" ${on.has('other') ? '' : 'hidden'}><label>Other links</label>
          <div id="moreLinks">${(others.length ? others : [['', '']]).map(([k, v]) => linkRow(k, v)).join('')}</div>
          <button type="button" class="link small" id="addLink">${icon('plus')} Add another</button></div>
      </section>

      <section class="fsec"><h2><span class="num">3</span>Who can see it?</h2>
        <div class="vis-opts">
          <label class="vis-opt"><input type="radio" name="vis" value="common" ${e.visibility !== 'restricted' ? 'checked' : ''}><span>${icon('globe')}<b>Everyone</b><small>The whole org can find and reuse it</small></span></label>
          <label class="vis-opt ${canRestrict() ? '' : 'disabled'}"><input type="radio" name="vis" value="restricted" ${e.visibility === 'restricted' ? 'checked' : ''} ${canRestrict() ? '' : 'disabled'}><span>${icon('lock')}<b>Only certain teams</b><small>Hidden from everyone else. Only an AI cleared for those teams reads it</small></span></label>
        </div>
        <div id="visTenants" ${e.visibility === 'restricted' ? '' : 'hidden'}>
          ${tenantOpts.length ? ['functional', 'program', 'group'].map(k => tenantOpts.filter(x => x.kind === k)).filter(g => g.length).map(g =>
            `<div class="hint" style="margin:10px 0 4px">${esc(KIND[g[0].kind])}s</div><div class="tagpick">${g.map(x => `<button type="button" class="chip" data-tenant="${esc(x.id)}" aria-pressed="${(e.tenants || []).includes(x.id)}">${esc(x.name)}</button>`).join('')}</div>`).join('')
            : '<div class="hint">You are not in any teams or programs yet, so only you (and admins) will see it.</div>'}
          <div class="hint">Pick none to keep it to yourself. You can only share with teams you belong to.</div>
          <div class="hint" id="visAi"></div>
        </div>
        ${canRestrict() ? '' : '<div class="hint">Restricting needs company sign-in (SSO).</div>'}
        <div class="owner-line">${icon('users')}<span>Owner: <b id="ownerShow">${esc(owner.name || owner.user)}</b>${owner.team ? ` · <span id="ownerTeamShow">${esc(owner.team)}</span>` : ''}${ownerIsMe ? ' <span class="faint">(you)</span>' : ''}</span>
          <button type="button" class="link small" id="ownerEdit">Change</button></div>
        <div id="ownerBox" hidden>
          <div class="two">
            <div class="field"><label for="f_owner_name">Owner name</label><input class="input" id="f_owner_name" value="${esc(owner.name)}"></div>
            <div class="field"><label for="f_owner_team">Their team</label><input class="input" id="f_owner_team" value="${esc(owner.team)}"></div>
          </div>
          <div class="field"><label for="f_owner">Their username or email</label><input class="input" id="f_owner" value="${esc(owner.user)}"><div class="hint">The person who answers questions and approves release notes.</div></div>
        </div>
      </section>

      <details class="fsec more">
        <summary><span><b>Help people find it</b> <span class="faint">optional${findCount ? ` · ${findCount} filled in${fromAi ? ' by AI' : ''}` : ''}</span></span><small>Better search matches, and the right people see it in their digest</small></summary>
        <div class="field"><label for="f_problem">The problem it solves</label><input class="input" id="f_problem" value="${esc(e.problem_solved)}" placeholder="How would someone describe their need?"><div class="hint">Search matches people's own words against this.</div></div>
        <div class="field"><label>Disciplines</label>${chips('discipline', t.discipline)}<div class="hint">People who follow these get it in their weekly digest.</div></div>
        <div class="field"><label>Topics</label>${chips('topics', t.topics)}</div>
        ${(e.suggested_tags || []).length ? `<div class="hint">Suggested tags not in the vocabulary yet: ${e.suggested_tags.map(esc).join(', ')}. Ask an admin to add them if they matter.</div>` : ''}
      </details>

      <details class="fsec more">
        <summary><span><b>Extras</b> <span class="faint">optional${extraCount ? ` · ${extraCount} filled in` : ''}</span></span><small>More detail, and who to warn when it changes</small></summary>
        <div class="field"><label for="f_desc">More detail</label><textarea class="input" id="f_desc" placeholder="How it works, limits, what it doesn't do">${esc(e.description)}</textarea></div>
        <div class="two">
          <div class="field"><label for="f_pkgs">Package names</label><input class="input" id="f_pkgs" value="${esc((e.package_names || []).join(', '))}" placeholder="e.g. wt-convert"><div class="hint">The pip/npm/conda name. Finds projects that use it, so they hear about breaking releases.</div></div>
          <div class="field"><label for="f_deps">Built on</label><input class="input" id="f_deps" value="${esc((e.depends_on || []).join(', '))}" placeholder="e.g. aero-loads-lib"><div class="hint">Other Contrail entries this uses (their ids, comma separated).</div></div>
        </div>
        <div class="field"><label for="f_access">Access note</label><input class="input" id="f_access" value="${esc(e.access_note || '')}" placeholder="e.g. Export controlled: ask the owner for access"><div class="hint">Shown on the card. Never paste controlled data here; point to the system that controls access.</div></div>
      </details>

      <div class="row form-actions">
        ${edit ? '<button class="btn primary" type="submit" data-act="save">Save changes</button>'
          : '<button class="btn primary" type="submit" data-act="publish">Publish</button><button class="btn ghost" type="submit" data-act="draft">Save as draft</button>'}
        <span class="spacer"></span><a class="link" href="${edit ? '#/entry/' + esc(e.id) : '#/'}">Cancel</a>
      </div>
    </form>`;

  const form = $('#entryForm');
  $$('.tagpick .chip', form).forEach(c => c.addEventListener('click', () => c.setAttribute('aria-pressed', c.getAttribute('aria-pressed') !== 'true')));
  const oneOf = cat => $(`.choice[data-one="${cat}"] [aria-checked="true"]`)?.dataset.v || null;
  const setSource = (k, val) => {
    $(`.src-opt[data-src="${k}"]`).setAttribute('aria-pressed', val);
    const box = $(`[data-box="${k}"]`); box.hidden = !val;
    return box;
  };
  $$('.choice .chip', form).forEach(c => c.addEventListener('click', () => {
    const grp = c.parentElement;
    $$('.chip', grp).forEach(x => x.setAttribute('aria-checked', x === c));
    if (grp.dataset.one === 'type') {
      $('#typeHelp').textContent = TYPE_HELP[c.dataset.v] || '';
      if (!sourcesTouched) (TYPE_SOURCES[c.dataset.v] || []).forEach(k => setSource(k, true));
    } else $('#matHelp').textContent = MATURITY_HELP[c.dataset.v] || '';
    grp.closest('.field').classList.remove('missing');
  }));
  $$('.src-opt', form).forEach(b => b.addEventListener('click', () => {
    sourcesTouched = true;
    const box = setSource(b.dataset.src, b.getAttribute('aria-pressed') !== 'true');
    if (!box.hidden) $('input', box)?.focus();
  }));
  $('#f_repo').addEventListener('input', ev => {
    const m = ev.target.value.trim().match(/^https?:\/\/[^/]+\/(.+?)(?:\.git)?(?:\/-\/.*)?\/?$/);
    if (!e.gitlab_project) $('#repoHint').innerHTML = m && m[1].includes('/') ? `Release tags on <b>${esc(m[1])}</b> will get summarised automatically.` : 'Paste the project page. New release tags then get summarised for you.';
  });
  form.addEventListener('input', ev => ev.target.closest('.field.missing')?.classList.remove('missing'));
  $('#addLink').addEventListener('click', () => { $('#moreLinks').insertAdjacentHTML('beforeend', linkRow('', '')); $('#moreLinks .link-row:last-child .lk').focus(); });
  $('#moreLinks').addEventListener('click', ev => { const b = ev.target.closest('[data-drop-link]'); if (b) b.closest('.link-row').outerHTML = ''; });
  $('#ownerEdit').addEventListener('click', ev => { $('#ownerBox').hidden = false; ev.currentTarget.closest('.owner-line').hidden = true; $('#f_owner_name').focus(); });
  $$('input[name="vis"]').forEach(r => r.addEventListener('change', () => { $('#visTenants').hidden = $('input[name="vis"]:checked').value !== 'restricted'; }));
  const visAi = () => {
    const sel = $$('[data-tenant][aria-pressed="true"]').map(c => S.tenants.find(t => t.id === c.dataset.tenant)).filter(Boolean);
    const none = sel.filter(t => !t.ai?.available);
    $('#visAi').innerHTML = !sel.length ? '' : none.length ? `${icon('alert')} No AI is cleared for ${none.map(t => esc(t.name)).join(', ')}, so the AI won't summarise or tag this card.`
      : sel.length === 1 ? `${icon('sparkle')} ${esc(sel[0].ai.name)} handles AI help for this card.`
      : `${icon('sparkle')} AI help needs one AI cleared for all of these teams. If there isn't one, it's simply skipped.`;
  };
  $('#visTenants')?.addEventListener('click', ev => { if (ev.target.closest('[data-tenant]')) setTimeout(visAi); });
  visAi();

  let act = edit ? 'save' : 'publish';
  $$('#entryForm [data-act]').forEach(b => b.addEventListener('click', () => { act = b.dataset.act; }));
  form.addEventListener('submit', ev => {
    ev.preventDefault();
    const picked = cat => $$(`.tagpick[data-cat="${cat}"] .chip[aria-pressed="true"]`).map(c => c.dataset.v);
    const list = id => $(id).value.split(',').map(x => x.trim()).filter(Boolean);
    const val = id => $(id).value.trim();
    const srcOn = k => $(`.src-opt[data-src="${k}"]`).getAttribute('aria-pressed') === 'true';
    // Only what's needed to publish is checked here; everything else is optional.
    const missing = [];
    if (!val('#f_name')) missing.push(['#f_name', 'a name']);
    if (act !== 'draft' && (!edit || e.status === 'published')) {
      if (!val('#f_summary')) missing.push(['#f_summary', 'a one-line summary']);
      if (!oneOf('type')) missing.push(['#l_type', 'a type']);
      if (!oneOf('maturity')) missing.push(['#l_maturity', 'how ready it is']);
    }
    $$('.field.missing', form).forEach(f => f.classList.remove('missing'));
    if (missing.length) {
      missing.forEach(([sel]) => $(sel).closest('.field').classList.add('missing'));
      $(missing[0][0]).closest('.field').scrollIntoView({ block: 'center', behavior: 'smooth' });
      const words = missing.map(m => m[1]);
      return toast(`Add ${words.length > 1 ? words.slice(0, -1).join(', ') + ' and ' + words.at(-1) : words[0]}${act === 'publish' ? ' to publish (or save a draft)' : ''}`, true);
    }
    const body = {
      name: val('#f_name'), summary: val('#f_summary'), problem_solved: val('#f_problem'), description: val('#f_desc'),
      owner_name: val('#f_owner_name') || S.local?.name || '', owner_team: val('#f_owner_team'), owner_username: val('#f_owner') || S.me.username,
      links: Object.fromEntries([
        ['launch', srcOn('launch') ? val('#f_launch') : ''], ['repo', srcOn('repo') ? val('#f_repo') : ''], ['docs', srcOn('docs') ? val('#f_docs') : ''],
        ...(srcOn('other') ? $$('#moreLinks .link-row').map(r => [$('.lk', r).value.trim(), $('.lv', r).value.trim()]) : [])].filter(([k, v]) => k && v)),
      package_names: list('#f_pkgs'), depends_on: list('#f_deps'), access_note: val('#f_access'),
      visibility: $('input[name="vis"]:checked')?.value || 'common',
      tenants: $('input[name="vis"]:checked')?.value === 'restricted' ? $$('[data-tenant][aria-pressed="true"]').map(c => c.dataset.tenant) : [],
      tags: { type: oneOf('type'), maturity: oneOf('maturity'), discipline: picked('discipline'), topics: picked('topics') },
    };
    busy(ev.submitter, async () => {
      if (S.local && body.owner_team && !S.local.team) { S.local.team = body.owner_team; LS.set('me', S.local); }
      let saved;
      if (edit) saved = await api('PATCH', `/entries/${e.id}`, body);
      else saved = await post('/entries', { ...body, publish: act === 'publish', gitlab_project: e.gitlab_project || undefined, ai: e.ai || undefined, suggested_tags: e.suggested_tags || undefined, gitlab_project_id: e.gitlab_project_id || undefined });
      toast(edit ? 'Saved' : act === 'publish' ? 'Published. Thanks for sharing!' : 'Draft saved');
      location.hash = '#/entry/' + saved.id; refreshInbox();
    });
  });
}

/* ------------------------------------------------------------------ me */
async function loadFollows() { if (!S.follows) S.follows = await get('/me/follows'); return S.follows; }

async function viewMe() {
  setTab('me');
  if (needSignIn()) { main().innerHTML = '<div class="empty"><h3>Who are you?</h3><p>Sign in to see your drafts, approvals and what you follow.</p></div>'; return; }
  loading();
  const [inbox, follows, mine] = await Promise.all([get('/me/inbox'), loadFollows(), get('/entries?mine=true&status=all&limit=100')]);
  const tax = S.tax;
  const sel = new Set(follows.tags);
  const group = cat => `<div class="field"><label>${label(cat)}</label><div class="tagpick">${tax[cat].map(v => `<button type="button" class="chip" data-t="${cat}:${v}" aria-pressed="${sel.has(cat + ':' + v)}">${label(v)}</button>`).join('')}</div></div>`;
  main().innerHTML = `
    <div class="page-head"><div><span class="kicker">${esc(S.me.username)}</span><h1>My stuff</h1></div></div>
    <div class="grid-2"><div>
      <div class="panel"><h3>${icon('check')} Waiting for you</h3>
        ${inbox.drafts.length || inbox.releases.length ? `
          ${inbox.drafts.length ? `<p class="small muted" style="margin:0 0 8px">Drafted cards to confirm:</p><div class="cards">${inbox.drafts.map(card).join('')}</div>` : ''}
          ${inbox.releases.length ? `<p class="small muted" style="margin:16px 0 8px">Release notes to approve:</p>${inbox.releases.map(relRow).join('')}` : ''}`
        : '<p class="muted small" style="margin:0">All caught up.</p>'}
      </div>
      <div class="panel"><h3>${icon('tag')} What I follow</h3>
        <p class="small muted" style="margin-top:0">New entries and releases with these tags go in your weekly digest.</p>
        ${group('discipline')}${group('topics')}
        <label class="row small" style="margin-top:6px"><input type="checkbox" id="digestOn" ${follows.digest ? 'checked' : ''}> Email me the weekly digest</label>
        <div class="row" style="margin-top:12px"><button class="btn primary sm" id="saveFollows">Save</button><button class="btn ghost sm" id="previewDigest">Preview this week</button></div>
        <div id="digestPreview"></div>
      </div>
    </div><aside>
      <div class="panel"><h3>My entries</h3>${mine.results.length ? `<ul class="mini-list">${mine.results.map(h => `<li><a href="#/entry/${esc(h.entry.id)}">${esc(h.entry.name)}</a><div class="small muted">${esc(h.entry.status)} · used by ${h.entry.usage_count}</div></li>`).join('')}</ul>` : '<p class="muted small">Nothing yet. <a class="link" href="#/add">Share something</a>.</p>'}</div>
      <div class="panel"><h3>${icon('users')} My teams &amp; programs</h3>
        ${(() => {
          const mine = S.tenants.filter(t => t.is_member);
          const oooUrl = (S.apps || []).find(a => a.id === 'elsewhere')?.url;
          if (!mine.length) return `<p class="small muted" style="margin:0">${S.me.source === 'browser' && S.me.restricted_requires_sso ? 'Team membership comes from company sign-in (SSO).' : 'You are not in any teams or programs yet.'}</p>`;
          return ['functional', 'program', 'group'].map(k => mine.filter(t => t.kind === k)).filter(g => g.length).map(g => `<div class="hint" style="margin:6px 0 2px">${esc(KIND[g[0].kind])}s</div>
            <ul class="mini-list">${g.map(t => `<li><a href="#/?tenant=${esc(t.id)}">${esc(t.name)}</a><div class="small muted">${t.member_count} ${t.member_count === 1 ? 'member' : 'members'}${t.my_role === 'admin' ? ' · you manage it' : ''}${oooUrl ? ` · <a class="link" href="${esc(oooUrl)}#/team" data-ooo-group="${esc(t.id)}">who's out</a>` : ''}</div></li>`).join('')}</ul>`).join('');
        })()}
        ${S.tenants.some(t => t.can_manage) ? '<button class="link small" id="manageTeams" style="margin-top:8px">Manage teams &amp; members</button>' : ''}</div>
      <div class="panel"><h3>Signed in as</h3><p class="small" style="margin:0">${esc(S.me.username)} <span class="faint">(${esc(S.me.source)})</span></p>
        ${S.me.source === 'browser' ? '<button class="link small" id="changeMe">Change</button>' : ''}</div>
      <div class="panel"><h3>Build on Contrail</h3><p class="small muted" style="margin:0 0 8px">Everything here is available through the REST API, with signed webhooks for new entries and releases.</p><a class="link small" href="api/docs" target="_blank">API docs →</a></div>
    </aside></div>`;
  $$('[data-t]').forEach(c => c.addEventListener('click', () => c.setAttribute('aria-pressed', c.getAttribute('aria-pressed') !== 'true')));
  $('#saveFollows').addEventListener('click', ev => busy(ev.currentTarget, async () => {
    S.follows = await api('PUT', '/me/follows', { ...follows, tags: $$('[data-t][aria-pressed="true"]').map(c => c.dataset.t), digest: $('#digestOn').checked });
    toast('Saved');
  }));
  $('#previewDigest').addEventListener('click', ev => busy(ev.currentTarget, async () => {
    const d = await get('/me/digest-preview');
    $('#digestPreview').innerHTML = d.items?.length ? `<ul class="mini-list" style="margin-top:14px">${d.items.map(i => `<li><a href="${esc(i.url.replace(/^.*#/, '#'))}">${esc(i.title)}</a><div class="small muted">${i.breaking ? '⚠️ breaking · ' : ''}${esc(i.text)}</div></li>`).join('')}</ul>` : '<p class="small muted">Nothing new this week for your tags (save them first).</p>';
  }));
  $('#changeMe')?.addEventListener('click', () => profileDialog(false));
  $('#manageTeams')?.addEventListener('click', () => teamsDialog());
  // Elsewhere reads the same 'ooo.group' key, so this opens its calendar filtered to that team or program.
  $$('[data-ooo-group]').forEach(a => a.addEventListener('click', () => LS.set('group', a.dataset.oooGroup)));
}

/* Admins and team admins: members, plus (admins) new teams/programs. */
async function teamsDialog(sel) {
  const d = $('#dlg');
  const manageable = S.tenants.filter(t => t.can_manage);
  sel = sel || manageable[0]?.id;
  const t = sel ? await get(`/tenants/${encodeURIComponent(sel)}`) : null;
  d.innerHTML = `<form method="dialog" class="body form" style="min-width:min(520px,90vw)">
    <h2>Teams &amp; programs</h2>
    <div class="field"><select class="input" id="tSel">${manageable.map(x => `<option value="${esc(x.id)}" ${x.id === sel ? 'selected' : ''}>${esc(x.name)} · ${esc(KIND[x.kind])}</option>`).join('')}</select></div>
    ${t ? `<p class="small muted" style="margin:0 0 6px">${esc(t.description || '')}${(t.sso_groups || []).length ? ` · synced from SSO groups: ${t.sso_groups.map(esc).join(', ')}` : ''}</p>
      <ul class="mini-list">${(t.members || []).map(m => `<li class="row"><span>${esc(m.username)}</span><span class="faint small">${esc(m.role)}${m.source === 'sso' ? ' · SSO' : ''}</span><span class="spacer"></span>${m.source === 'manual' ? `<button type="button" class="link small" data-rm="${esc(m.username)}">Remove</button>` : ''}</li>`).join('') || '<li class="muted small">No members yet.</li>'}</ul>
      <div class="row" style="margin-top:10px"><input class="input" id="tAdd" placeholder="username or email" style="flex:1"><select class="input" id="tRole" style="width:auto"><option value="member">member</option><option value="admin">admin</option></select><button type="button" class="btn primary sm" id="tAddBtn">Add</button></div>` : ''}
    ${S.me.is_admin ? `<details style="margin-top:18px"><summary class="small">New team or program</summary>
      <div class="two" style="margin-top:10px"><input class="input" id="nId" placeholder="id, e.g. program-heron"><input class="input" id="nName" placeholder="Name"></div>
      <div class="two" style="margin-top:8px"><select class="input" id="nKind"><option value="functional">Functional team</option><option value="program">Program</option><option value="group">Group</option></select><input class="input" id="nSso" placeholder="SSO groups (comma separated)"></div>
      <label class="row small" style="margin-top:8px"><input type="checkbox" id="nPriv"> Hide the member list from non-members</label>
      <button type="button" class="btn sm" id="nBtn" style="margin-top:8px">Create</button></details>` : ''}
    <div class="row" style="margin-top:18px"><span class="spacer"></span><button class="btn ghost">Close</button></div></form>`;
  if (!d.open) d.showModal();
  const reload = async id => { S.tenants = await get('/tenants'); teamsDialog(id); };
  $('#tSel')?.addEventListener('change', ev => teamsDialog(ev.target.value));
  $('#tAddBtn')?.addEventListener('click', ev => busy(ev.currentTarget, async () => {
    const u = $('#tAdd').value.trim(); if (!u) return;
    await api('PUT', `/tenants/${encodeURIComponent(sel)}/members/${encodeURIComponent(u)}`, { role: $('#tRole').value });
    toast('Added'); reload(sel);
  }));
  $$('[data-rm]').forEach(b => b.addEventListener('click', () => busy(b, async () => {
    await api('DELETE', `/tenants/${encodeURIComponent(sel)}/members/${encodeURIComponent(b.dataset.rm)}`); reload(sel);
  })));
  $('#nBtn')?.addEventListener('click', ev => busy(ev.currentTarget, async () => {
    const x = await post('/tenants', { id: $('#nId').value.trim(), name: $('#nName').value.trim(), kind: $('#nKind').value,
      private_members: $('#nPriv').checked, sso_groups: $('#nSso').value.split(',').map(v => v.trim()).filter(Boolean) });
    toast('Created'); reload(x.id);
  }));
}

/* ------------------------------------------------------------------ admin
   For the people who run Contrail (admins come from AD groups set by DevOps). Teams and programs, which
   AD and GitLab groups feed them, and which AI may read each team's restricted cards. */
const csv = v => String(v || '').split(',').map(x => x.trim()).filter(Boolean);
const groupChips = (list, empty = '—') => (list || []).length ? (list).map(g => `<span class="gchip">${esc(g)}</span>`).join('') : `<span class="faint">${empty}</span>`;
const KEY_STATUS = { set: ['ok', 'Key set on server'], missing: ['bad', 'Key missing on server'], 'Entra ID (managed identity)': ['ok', 'Managed identity'],
  'not needed': ['', 'No key needed'], 'server settings': ['', 'Key in server settings'], 'no key': ['bad', 'No key set'] };
const PROVIDERS = { litellm: 'LiteLLM gateway', azure: 'Azure OpenAI', fake: 'Offline test AI', off: 'Switched off', env: 'Server settings' };

async function viewAdmin() {
  setTab('admin');
  if (!S.me?.is_admin) { main().innerHTML = '<div class="empty"><h3>Admins only</h3><p>Admin rights come from an AD group your DevOps team sets up (CONTRAIL_ADMIN_GROUPS).</p></div>'; return; }
  loading();
  const [ov, conns, tenants] = await Promise.all([get('/admin/overview'), get('/admin/ai-connections'), get('/tenants')]);
  S.tenants = tenants;
  const dir = ov.directory, sync = dir.last_sync, locked = dir.locked;
  const ro = x => x.managed || locked;
  const noAi = tenants.filter(t => !t.ai?.available);
  main().innerHTML = `
    <div class="page-head"><div><span class="kicker">Admin</span><h1>Teams, AD groups and AI</h1>
      <p class="lead" style="max-width:760px">People join teams and programs automatically from their AD groups when they sign in. Restricted cards are only ever read by an AI that is cleared for <i>every</i> team on the card; if none is, the AI isn't used and people fill the card in themselves.</p></div></div>

    ${dir.file ? `<div class="banner ${sync?.error ? 'danger' : 'info'}">${icon(sync?.error ? 'alert' : 'git')}<div style="flex:1">
        <b>${sync?.error ? 'The directory file could not be applied' : 'Managed as code by DevOps'}</b>
        <span class="small">${esc(dir.file)}${sync?.at ? ` · applied ${ago(sync.at)}` : ''}${locked ? ' · locked: change it with a merge request' : ''}</span>
        ${sync?.error ? `<div class="small" style="margin-top:6px">${esc(sync.error)}</div>` : ''}
        ${(sync?.warnings || []).length ? `<ul class="small">${sync.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul>` : ''}</div>
        <button class="btn sm" id="reloadDir">Reload file</button></div>` : ''}
    ${noAi.length ? `<div class="banner">${icon('alert')}<div><b>${noAi.length} ${noAi.length === 1 ? 'team has' : 'teams have'} no AI for restricted cards</b>
      <span class="small">${noAi.slice(0, 8).map(t => esc(t.name)).join(', ')}${noAi.length > 8 ? '…' : ''}. Their members can still share; the AI just won't draft, tag or summarise their restricted work.</span></div></div>` : ''}

    <section class="admin-sec">
      <div class="row"><h2>Teams &amp; programs</h2><span class="spacer"></span>${locked ? '' : `<button class="btn primary sm" id="newTenant">${icon('plus')}<span>New team or program</span></button>`}</div>
      <div class="table-wrap"><table class="admin-table">
        <thead><tr><th>Name</th><th>Members from AD groups</th><th>Team admins from</th><th>GitLab groups</th><th>AI for restricted cards</th><th></th></tr></thead>
        <tbody>${tenants.map(t => `<tr>
          <td><b>${esc(t.name)}</b>${t.managed ? ` <span class="pill common" title="Defined in the directory file">${icon('git')}file</span>` : ''}<div class="small faint">${esc(KIND[t.kind])} · ${t.member_count} ${t.member_count === 1 ? 'person' : 'people'}${t.private_members ? ' · member list hidden' : ''}</div></td>
          <td>${groupChips(t.sso_groups, 'manual only')}</td>
          <td>${groupChips(t.admin_sso_groups)}</td>
          <td>${groupChips(t.gitlab_groups)}</td>
          <td>${t.ai?.available ? `<span class="ai-ok">${icon('check')}${esc(t.ai.name)}</span>` : '<span class="ai-none">None cleared</span>'}</td>
          <td class="actions"><button class="link small" data-members="${esc(t.id)}">Members</button>${ro(t) ? '' : ` <button class="link small" data-edit-tenant="${esc(t.id)}">Edit</button>`}</td>
        </tr>`).join('') || '<tr><td colspan="6" class="muted">No teams yet.</td></tr>'}</tbody></table></div>
    </section>

    <section class="admin-sec">
      <div class="row"><h2>AI connections</h2><span class="spacer"></span>${locked ? '' : `<button class="btn primary sm" id="newConn">${icon('plus')}<span>Add an AI</span></button>`}</div>
      <p class="muted small" style="margin:0 0 12px">For example, an Azure OpenAI deployment inside a program's enclave. Keys never go in here: DevOps puts them in an <code>AI_KEY_…</code> environment variable on the server, and you pick that name.</p>
      <div class="conn-grid">${conns.map(c => {
        const [kcls, ktxt] = KEY_STATUS[c.key] || ['', c.key];
        return `<div class="panel conn ${c.enabled ? '' : 'off'}">
          <div class="row"><b>${esc(c.name)}</b>${c.managed ? ` <span class="pill common">${icon('git')}file</span>` : ''}<span class="spacer"></span>${c.enabled ? '' : '<span class="pill common">Off</span>'}</div>
          <div class="small muted">${esc(PROVIDERS[c.provider] || c.provider)}${c.provider_detail ? ' · ' + esc(c.provider_detail) : ''}${c.model && c.model !== 'unset' ? ' · ' + esc(c.model) : ''}${c.embedding_model || ['env', 'fake', 'off'].includes(c.provider) ? '' : ' · keyword search only'}</div>
          <div class="cleared"><span class="small faint">Reads</span> <span class="gchip common">Common cards</span>${c.cleared_for_all ? '<span class="gchip">All restricted cards</span>' : c.cleared_for.map(x => `<span class="gchip lockchip">${icon('lock')}${esc(x.name)}</span>`).join('')}</div>
          ${c.notes ? `<p class="small" style="margin:8px 0 0">${esc(c.notes)}</p>` : ''}
          <div class="row" style="margin-top:12px"><span class="kstat ${kcls}">${esc(ktxt)}</span><span class="spacer"></span>
            <button class="btn ghost sm" data-test-conn="${esc(c.id)}">Test</button>${ro(c) ? '' : `<button class="btn ghost sm" data-edit-conn="${esc(c.id)}">Edit</button>`}</div>
        </div>`;
      }).join('')}</div>
    </section>

    <div class="grid-2" style="margin-top:8px">
      <section class="panel"><h3>Who is an admin</h3>
        <dl class="kv"><dt>AD groups</dt><dd>${groupChips(ov.admin_groups, 'none set')}</dd><dt>Named people</dt><dd>${groupChips(ov.admins, 'none')}</dd></dl>
        <p class="small faint" style="margin:10px 0 0">Set by DevOps with <code>CONTRAIL_ADMIN_GROUPS</code> and <code>CONTRAIL_ADMINS</code>. Team admins (who can add members by hand) come from each team's “team admins from” groups.</p></section>
      <section class="panel"><h3>Keep it as code</h3>
        <p class="small muted" style="margin:0 0 10px">Download the current setup as <code>directory.yaml</code>, commit it, and point <code>CONTRAIL_DIRECTORY_FILE</code> at it. Changes then go through merge requests and anything in the file is read-only here.</p>
        <div class="row"><a class="btn sm" href="${API}/admin/directory/export" download>Download directory.yaml</a></div></section>
    </div>`;

  $('#reloadDir')?.addEventListener('click', ev => busy(ev.currentTarget, async () => { const r = await post('/admin/directory/reload'); toast(`Applied: ${r.tenants.length} teams, ${r.ai_connections.length} AIs`); viewAdmin(); }));
  $('#newTenant')?.addEventListener('click', () => tenantDialog(null, conns));
  $$('[data-edit-tenant]').forEach(b => b.addEventListener('click', () => tenantDialog(tenants.find(t => t.id === b.dataset.editTenant), conns)));
  $$('[data-members]').forEach(b => b.addEventListener('click', () => teamsDialog(b.dataset.members)));
  $('#newConn')?.addEventListener('click', () => connDialog(null, tenants));
  $$('[data-edit-conn]').forEach(b => b.addEventListener('click', () => connDialog(conns.find(c => c.id === b.dataset.editConn), tenants)));
  $$('[data-test-conn]').forEach(b => b.addEventListener('click', () => busy(b, async () => {
    const r = await post(`/admin/ai-connections/${encodeURIComponent(b.dataset.testConn)}/test`);
    toast(r.ok ? `Works${r.embeddings ? ', including search embeddings' : ''}${r.detail ? '. ' + r.detail : ''}` : r.detail, !r.ok);
  })));
}

function tenantDialog(t, conns) {
  const d = $('#dlg');
  const isNew = !t;
  t = t || { kind: 'functional', sso_groups: [], admin_sso_groups: [], gitlab_groups: [], ai_connection: '' };
  d.innerHTML = `<form method="dialog" class="body form wide" id="tf">
    <h2>${isNew ? 'New team or program' : esc(t.name)}</h2>
    <div class="two">
      <div class="field"><label for="tName">Name</label><input class="input" id="tName" required value="${esc(t.name || '')}" placeholder="Program Heron"></div>
      ${isNew ? '<div class="field"><label for="tId">Short id</label><input class="input" id="tId" required pattern="[a-z0-9][a-z0-9-]*" placeholder="program-heron"><div class="hint">Lowercase, used in links. Can\'t change later.</div></div>'
        : `<div class="field"><label>Short id</label><input class="input" disabled value="${esc(t.id)}"></div>`}
    </div>
    <div class="field"><label>Kind</label><div class="seg-pick">${Object.entries(KIND).map(([k, v]) => `<label><input type="radio" name="tKind" value="${k}" ${t.kind === k ? 'checked' : ''}><span>${esc(v)}</span></label>`).join('')}</div></div>
    <div class="field"><label for="tSso">Members come from these AD groups</label><input class="input" id="tSso" value="${esc((t.sso_groups || []).join(', '))}" placeholder="GRP-Heron, GRP-Heron-Contractors">
      <div class="hint">Anyone in one of these groups joins when they next sign in, and leaves when they're taken out. Comma separated.</div></div>
    <div class="field"><label for="tAdm">Team admins come from</label><input class="input" id="tAdm" value="${esc((t.admin_sso_groups || []).join(', '))}" placeholder="GRP-Heron-Leads">
      <div class="hint">Team admins can add people by hand (e.g. someone not in AD yet).</div></div>
    <div class="field"><label for="tGl">GitLab groups</label><input class="input" id="tGl" value="${esc((t.gitlab_groups || []).join(', '))}" placeholder="programs/heron">
      <div class="hint">Repos under these are treated as this team's: new cards and release notes from them are kept to the team and use its AI.</div></div>
    <div class="field"><label for="tAi">AI for restricted cards</label><select class="input" id="tAi">
      <option value="">Automatic: any AI cleared for this team</option>
      ${conns.map(c => `<option value="${esc(c.id)}" ${t.ai_connection === c.id ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select>
      <div class="hint">The AI must also list this team under “cleared for”. Clearance is set on the AI, so it can't be granted by accident here.</div></div>
    <label class="row small"><input type="checkbox" id="tPriv" ${t.private_members ? 'checked' : ''}> Hide the member list from people outside the team</label>
    <div class="row" style="margin-top:18px"><span class="spacer"></span><button class="btn ghost" value="cancel" formnovalidate>Cancel</button><button class="btn primary" value="ok">${isNew ? 'Create' : 'Save'}</button></div></form>`;
  d.showModal();
  $('#tf').addEventListener('submit', ev => {
    if (ev.submitter?.value !== 'ok') return;
    ev.preventDefault();
    const body = { name: $('#tName').value.trim(), kind: $('input[name="tKind"]:checked').value, private_members: $('#tPriv').checked,
      sso_groups: csv($('#tSso').value), admin_sso_groups: csv($('#tAdm').value), gitlab_groups: csv($('#tGl').value), ai_connection: $('#tAi').value };
    busy(ev.submitter, async () => {
      if (isNew) await post('/tenants', { ...body, id: $('#tId').value.trim() });
      else await api('PATCH', `/tenants/${encodeURIComponent(t.id)}`, body);
      d.close(); toast(isNew ? 'Created' : 'Saved'); viewAdmin();
    });
  });
}

function connDialog(c, tenants) {
  const d = $('#dlg');
  const isNew = !c, isDefault = c?.is_default;
  c = c || { provider: 'azure', cleared_for: [], enabled: true };
  const cleared = new Set((c.cleared_for || []).map(x => x.id || x));
  const field = (id, lab, val, ph, hint = '') => `<div class="field"><label for="${id}">${lab}</label><input class="input" id="${id}" value="${esc(val || '')}" placeholder="${esc(ph)}">${hint ? `<div class="hint">${hint}</div>` : ''}</div>`;
  d.innerHTML = `<form method="dialog" class="body form wide" id="cf">
    <h2>${isNew ? 'Add an AI' : esc(c.name)}</h2>
    ${isDefault ? `<p class="small muted" style="margin:0">This is the AI from the server settings (${esc(PROVIDERS[c.provider_detail] || c.provider_detail || '')}). It always handles cards everyone can see. You can also clear it for some teams' restricted cards.</p>` : `
    <div class="two">
      ${field('cName', 'Name people will see', c.name, 'Heron enclave AI')}
      ${isNew ? field('cId', 'Short id', '', 'heron-enclave', 'Lowercase, can\'t change later.') : `<div class="field"><label>Short id</label><input class="input" disabled value="${esc(c.id)}"></div>`}
    </div>
    <div class="field"><label>Kind</label><div class="seg-pick">${['azure', 'litellm', 'off'].map(k => `<label><input type="radio" name="cProv" value="${k}" ${c.provider === k ? 'checked' : ''}><span>${esc(PROVIDERS[k])}</span></label>`).join('')}</div></div>
    ${field('cEnd', 'Endpoint', c.endpoint, 'https://heron-aoai.openai.azure.us')}
    <div class="two">${field('cModel', 'Chat model or deployment', c.model, 'gpt-4o')}${field('cEmb', 'Embedding model (optional)', c.embedding_model, 'text-embedding-3-large', 'Leave empty for keyword search only.')}</div>
    <div class="two">${field('cKey', 'Key environment variable', c.api_key_env, 'AI_KEY_HERON', 'Must start with AI_KEY_. Empty on Azure = managed identity.')}${field('cVer', 'Azure API version (optional)', c.api_version, '2024-10-21')}</div>`}
    <div class="field"><label>Cleared to read restricted cards of</label>
      <div class="tagpick">${tenants.map(t => `<button type="button" class="chip" data-clear="${esc(t.id)}" aria-pressed="${cleared.has(t.id)}">${esc(t.name)}</button>`).join('') || '<span class="faint small">No teams yet.</span>'}</div>
      <div class="hint">Only tick teams whose data this AI is approved for (e.g. by the program's security plan). A card shared with several teams needs an AI cleared for all of them.</div></div>
    ${field('cNotes', 'Notes', c.notes, 'Approved for Heron CUI, ATO 2026-201', 'Why it\'s allowed. Shown to admins.')}
    <label class="row small"><input type="checkbox" id="cOn" ${c.enabled ? 'checked' : ''}> Switched on</label>
    <div class="row" style="margin-top:18px">${isNew || isDefault ? '' : '<button type="button" class="btn danger" id="cDel">Remove</button>'}<span class="spacer"></span>
      <button class="btn ghost" value="cancel" formnovalidate>Cancel</button><button class="btn primary" value="ok">${isNew ? 'Add' : 'Save'}</button></div></form>`;
  d.showModal();
  $$('[data-clear]', d).forEach(b => b.addEventListener('click', () => b.setAttribute('aria-pressed', b.getAttribute('aria-pressed') !== 'true')));
  $('#cDel')?.addEventListener('click', ev => confirm(`Remove ${c.name}? Teams using it fall back to any other cleared AI, or none.`) && busy(ev.currentTarget, async () => {
    await api('DELETE', `/admin/ai-connections/${encodeURIComponent(c.id)}`); d.close(); toast('Removed'); viewAdmin();
  }));
  $('#cf').addEventListener('submit', ev => {
    if (ev.submitter?.value !== 'ok') return;
    ev.preventDefault();
    const v = id => $(id)?.value.trim() ?? '';
    const body = { cleared_for: $$('[data-clear][aria-pressed="true"]', d).map(b => b.dataset.clear), notes: v('#cNotes'), enabled: $('#cOn').checked };
    if (!isDefault) Object.assign(body, { name: v('#cName'), provider: $('input[name="cProv"]:checked').value, endpoint: v('#cEnd'), model: v('#cModel'),
      embedding_model: v('#cEmb'), api_key_env: v('#cKey'), api_version: v('#cVer') });
    busy(ev.submitter, async () => {
      if (isNew) await post('/admin/ai-connections', { ...body, id: v('#cId') });
      else await api('PATCH', `/admin/ai-connections/${encodeURIComponent(c.id)}`, body);
      d.close(); toast('Saved. Search is re-indexing in the background.'); viewAdmin();
    });
  });
}

async function refreshInbox() {
  if (!S.me?.username) return;
  try {
    const i = await get('/me/inbox');
    const n = i.drafts.length + i.releases.length;
    $('#inboxBadge').hidden = !n; $('#inboxBadge').textContent = n;
  } catch { /* ignore */ }
}

/* ------------------------------------------------------------------ dialogs */
function profileDialog(required) {
  if (S.me?.source === 'proxy' || S.me?.source === 'api') return;
  const d = $('#dlg');
  d.innerHTML = `<form class="body form" method="dialog" id="pf"><h2>Who are you?</h2>
    <p class="muted small" style="margin:0">Shared with the other team tools (like Elsewhere) on this server. ${required ? 'Needed to share work, follow tags and approve releases.' : ''}</p>
    <div class="field"><label for="pName">Name</label><input class="input" id="pName" required value="${esc(S.local?.name || '')}"></div>
    <div class="field"><label for="pEmail">Work email</label><input class="input" id="pEmail" type="email" required value="${esc(S.local?.email || '')}"></div>
    <div class="field"><label for="pTeam">Team</label><input class="input" id="pTeam" value="${esc(S.local?.team || '')}" placeholder="e.g. Loads"></div>
    <div class="row"><button class="btn primary" value="ok">Save</button><button class="btn ghost" value="cancel" formnovalidate>Not now</button></div></form>`;
  d.showModal();
  $('#pf').addEventListener('submit', ev => {
    if (ev.submitter?.value !== 'ok') return;
    S.local = { ...(S.local || {}), name: $('#pName').value.trim(), email: $('#pEmail').value.trim().toLowerCase(), team: $('#pTeam').value.trim() };
    LS.set('me', S.local); S.follows = null;
    boot().then(route);
  });
}

function themeDialog() {
  const d = $('#dlg');
  const cur = document.documentElement.dataset.theme;
  d.innerHTML = `<div class="body"><h2>Theme</h2><p class="muted small" style="margin-top:0">Shared with Elsewhere.</p><div class="theme-grid" role="radiogroup">
    ${THEMES.map(([id, n]) => `<button data-theme="${id}" role="radio" aria-checked="${id === cur}"><i></i>${n}</button>`).join('')}</div>
    <div class="row" style="margin-top:16px"><button class="btn ghost" id="closeDlg">Done</button></div></div>`;
  d.showModal();
  $$('.theme-grid button', d).forEach(b => b.addEventListener('click', () => {
    document.documentElement.dataset.theme = b.dataset.theme; LS.set('theme', b.dataset.theme);
    $$('.theme-grid button', d).forEach(x => x.setAttribute('aria-checked', x === b));
  }));
  $('#closeDlg').addEventListener('click', () => d.close());
}

/* ------------------------------------------------------------------ toolset switcher */
async function loadSwitcher() {
  try {
    const res = await fetch('/toolset/apps.json', { cache: 'no-cache' });
    if (!res.ok) return;
    const cfg = await res.json();
    S.apps = cfg.apps || [];
    const others = (cfg.apps || []).filter(a => a.id !== 'contrail');
    const title = cfg.title || 'Hangar';
    $('#switcher').innerHTML = `<a href="/" class="home" title="${esc(title)}: all tools"><img src="/toolset/hangar.svg" alt="">${esc(title)}</a>` +
      others.map(a => `<a href="${esc(a.url)}" title="${esc(a.description || '')}">${esc(a.name)}</a>`).join('');
    $('#switcher').hidden = false;
  } catch { /* standalone install: no switcher */ }
}

/* ------------------------------------------------------------------ router + boot */
function route() {
  const h = location.hash.replace(/^#\/?/, '');
  const [path, query] = h.split('?');
  const params = new URLSearchParams(query || '');
  const [a, b] = path.split('/');
  window.scrollTo(0, 0);
  const go = { '': () => viewDiscover(params), entry: () => viewEntry(decodeURIComponent(b)), releases: () => viewReleases(params),
    release: () => viewRelease(b), add: () => viewAdd(params), me: () => viewMe(), admin: () => viewAdmin() }[a] || (() => viewDiscover(params));
  Promise.resolve(go()).catch(e => { toast(e.message, true); });
}

async function boot() {
  S.me = await get('/me');
  if (!S.tax) S.tax = await get('/taxonomy');
  S.tenants = await get('/tenants').catch(() => []);
  document.title = S.me.app_title || 'Contrail';
  $('#appTitle').textContent = S.me.app_title || 'Contrail';
  const who = S.local?.name || S.me.username;
  $('#profileBtn').innerHTML = `<span class="av">${esc(initials(who))}</span>`;
  $('#profileBtn').title = S.me.username ? `Signed in as ${S.me.username}` : 'Tell us who you are';
  $('#adminTab').hidden = !S.me.is_admin;
  refreshInbox();
}

$$('.ic-slot').forEach(el => { el.outerHTML = icon(el.dataset.icon); });
$('#themeBtn').innerHTML = icon('palette');
$('#themeBtn').addEventListener('click', themeDialog);
$('#profileBtn').addEventListener('click', () => (S.me?.username ? (location.hash = '#/me') : profileDialog(false)));
window.addEventListener('hashchange', route);
boot().then(async () => { await loadSwitcher(); route(); }).catch(e => { main().innerHTML = `<div class="empty"><h3>Can't reach the Contrail API</h3><p>${esc(e.message)}</p></div>`; });
