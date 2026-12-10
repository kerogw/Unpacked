// Shell helpers shared by every view: routing, page head, drawer, tiles, tabs, filter bars.
import { h, $, fmt, qs, api, debounce, initials, spinner, errorBox, store } from './util.js';
import { info, helpAttrs } from './help.js';
export { info, helpAttrs };

// ---- routing -------------------------------------------------------------------------
export function parseHash() {
  let raw = location.hash.replace(/^#\/?/, '');
  try { raw = decodeURI(raw); } catch { /* keep it encoded */ }
  const qi = raw.indexOf('?');
  const path = qi >= 0 ? raw.slice(0, qi) : raw;
  const query = qi >= 0 ? location.hash.slice(location.hash.indexOf('?') + 1) : '';
  const [section = 'overview', sub = ''] = path.split('/').filter(Boolean);
  return { section, sub, params: Object.fromEntries(new URLSearchParams(query)) };
}
export const href = (section, sub, params) => '#/' + section + (sub ? '/' + sub : '') + qs(params);
export function go(section, sub, params, replace = false) {
  const url = href(section, sub, params);
  if (url === location.hash) return;
  if (replace) location.replace(url); else location.hash = url;
}
/** Merge params into the current route and navigate. */
export function setParams(route, changes, replace = false) {
  const p = { ...route.params, ...changes };
  for (const k of Object.keys(p)) if (p[k] === '' || p[k] === null || p[k] === undefined) delete p[k];
  go(route.section, route.sub, p, replace);
}

// ---- page head ---------------------------------------------------------------------------
export function setHead(title, sub, ...tools) {
  const head = $('#main-head');
  head.replaceChildren(h('h1', title || ''), sub ? h('span.sub', sub) : null, h('span.spacer'), ...tools.flat().filter(Boolean));
  document.title = (title ? title + ' · ' : '') + 'Discord Data Viewer';
}

// ---- drawer ------------------------------------------------------------------------------
export function openDrawer(title, body, tools = []) {
  const d = $('#drawer');
  $('.d-head h2', d).textContent = title;
  $('.d-tools', d).replaceChildren(...tools);
  $('.d-body', d).replaceChildren(body);
  $('.d-body', d).scrollTop = 0;
  d.classList.add('open');
  $('#veil').classList.add('open');
}
export function closeDrawer() {
  $('#drawer').classList.remove('open');
  $('#veil').classList.remove('open');
}

// ---- building blocks ---------------------------------------------------------------------------
export function page(...children) { return h('div.page', ...children); }

/** tiles([{label, value, sub, title, info}]): `info` is a glossary key shown as an (i) icon by the label. */
export function tiles(items) {
  return h('div.tiles', items.filter(Boolean).map(t => h('div.tile', t.title ? { 'data-tip': t.title } : null,
    h('div.t-label', t.label, t.info ? info(t.info) : null), h('div.t-value', t.value ?? '–'), t.sub ? h('div.t-sub', t.sub) : null)));
}

/** tabs([{label, href|onclick, active, disabled, title, gloss}]): `gloss` is a glossary key explained on hover. */
export function tabs(items) {
  return h('div.tabs', items.map(t => {
    const help = helpAttrs(t.gloss, t.title);
    // A disabled tab is a span, not a disabled button: browsers send no hover events to disabled buttons.
    if (t.disabled) return h('span.tab.disabled', { 'aria-disabled': 'true', tabindex: 0, ...help }, t.label);
    if (!t.href) return h('button.tab' + (t.active ? '.active' : ''), { onclick: t.onclick, ...help }, t.label);
    return h('a.tab' + (t.active ? '.active' : ''), { href: t.href, onclick: t.onclick, ...help }, t.label);
  }));
}

export function card(title, desc, ...children) {
  return h('div.card', title ? h('div.card-head', h('div.titles', h('h2', title), desc ? h('div.desc', desc) : null)) : null, ...children);
}

export function sectionTitle(title, desc) {
  return h('div.section-title', h('h2', title), desc ? h('span.muted.small', desc) : null);
}

export function note(text, warn = false) { return h('div.note' + (warn ? '.warn' : ''), text); }

export function kv(pairs) {
  const dl = h('dl.kv');
  for (const [k, v] of pairs) {
    if (v === undefined || v === null || v === '') continue;
    dl.append(h('dt', k), h('dd', v instanceof Node ? v : String(v)));
  }
  return dl;
}

export const mediaUrl = path => '/media/' + String(path).split('/').map(encodeURIComponent).join('/');

export function avatar(name, path, cls = 'nav-avatar') {
  const el = h('span.' + cls);
  if (path) el.append(h('img', { src: mediaUrl(path), alt: '', loading: 'lazy' }));
  else el.textContent = initials(name);
  return el;
}

/** Card whose content loads asynchronously; the slot keeps its place in the grid. */
export function asyncSlot(fn, cls = '') {
  const slot = h('div' + cls, h('div.card', spinner()));
  // The data can arrive before the caller has put the slot on the page (it may still be awaiting
  // other parts); replaceWith() on a parentless node does nothing, so wait until it has a parent.
  const put = (node, tries = 0) => {
    if (!slot.parentNode) { if (tries < 400) setTimeout(() => put(node, tries + 1), 25); return; }
    if (node) slot.replaceWith(node); else slot.remove();
  };
  Promise.resolve().then(fn).then(node => put(node))
    .catch(err => slot.replaceChildren(h('div.card', errorBox(err))));
  return slot;
}

/** Wrap an async render so errors show in place. */
export async function guard(content, fn) {
  try { await fn(); } catch (err) { console.error(err); content.replaceChildren(page(errorBox(err))); }
}

// ---- shared data -----------------------------------------------------------------------------
let treePromise = null;
export function getTree() {
  if (!treePromise) treePromise = api('messages/tree').then(t => {
    t.byId = new Map();
    for (const c of t.dms) t.byId.set(c.id, c);
    for (const c of t.groups) t.byId.set(c.id, c);
    for (const s of t.servers) for (const c of s.channels) t.byId.set(c.id, c);
    t.serverByKey = new Map(t.servers.map(s => [s.key, s]));
    return t;
  }).catch(e => { treePromise = null; throw e; });
  return treePromise;
}
export function channelTitle(c) {
  if (!c) return 'Unknown conversation';
  if (c.kind === 'guild') return '#' + c.display;
  return c.display;
}
export function channelWhere(c) {
  if (!c) return '';
  return c.kind === 'dm' ? 'Direct message' : c.kind === 'group_dm' ? 'Group DM' : (c.guild_name || 'Server');
}

export const me = () => {
  const u = store.overview?.user || {};
  return { name: u.global_name || u.username || 'You', avatar: u.avatar };
};

// ---- filter bars -----------------------------------------------------------------------------
export function dateInputs(route, opts = {}) {
  const from = h('input', { type: 'date', value: route.params.from || '', title: 'From (inclusive)' });
  const to = h('input', { type: 'date', value: route.params.to || '', title: 'To (inclusive)' });
  from.addEventListener('change', () => setParams(route, { from: from.value, page: '', cursor: '' }));
  to.addEventListener('change', () => setParams(route, { to: to.value, page: '', cursor: '' }));
  return h('span.filter-group', h('span.lbl', opts.label || 'Dates'), from, h('span.muted', '–'), to);
}

export function selectInput(route, key, options, label, title) {
  const sel = h('select', { title: title || label || '' }, options.map(([v, text]) =>
    h('option', { value: v, selected: String(route.params[key] || '') === String(v) }, text)));
  sel.addEventListener('change', () => setParams(route, { [key]: sel.value, page: '', cursor: '' }));
  return label ? h('span.filter-group', h('span.lbl', label), sel) : sel;
}

export function resetButton(route, keep = []) {
  const active = Object.keys(route.params).some(k => !keep.includes(k));
  if (!active) return null;
  const p = {};
  for (const k of keep) if (route.params[k]) p[k] = route.params[k];
  return h('a.btn.small.ghost', { href: href(route.section, route.sub, p), title: 'Clear all filters' }, 'Reset');
}

/** Free-text box that navigates on Enter (and after a pause when live=true). */
export function textFilter(route, key, placeholder, live = false) {
  const box = h('input.grow', { type: 'search', placeholder, value: route.params[key] || '' });
  const apply = () => { if ((route.params[key] || '') !== box.value.trim()) setParams(route, { [key]: box.value.trim(), page: '', cursor: '' }); };
  box.addEventListener('keydown', e => { if (e.key === 'Enter') apply(); });
  if (live) box.addEventListener('input', debounce(apply, 500));
  else box.addEventListener('search', apply);
  return box;
}

export function fmtRange(a, b) {
  if (!a && !b) return '–';
  return `${fmt.date(a)} – ${fmt.date(b)}`;
}
