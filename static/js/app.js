// App shell: rail, sidebar, hash router. Every view lives in ./views/*.js.
import { h, $, api, store, errorBox, spinner, installRevealAll, setRevealAll, setClock, toast } from './util.js';
import { parseHash, closeDrawer, page } from './ui.js';
import { hideTip } from './charts.js';
import { installHelp } from './help.js';
import overview from './views/overview.js';
import messages from './views/messages.js';
import recap from './views/recap.js';
import activity from './views/activity.js';
import servers from './views/servers.js';
import ads from './views/ads.js';
import account from './views/account.js';

const VIEWS = [overview, messages, recap, activity, servers, ads, account];
const byId = Object.fromEntries(VIEWS.map(v => [v.id, v]));

const svg = paths => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor');
  s.setAttribute('stroke-width', '1.8'); s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round');
  s.innerHTML = paths;
  return s;
};
const ICONS = {
  logo: '<ellipse cx="12" cy="6" rx="7" ry="2.6"/><path d="M5 6v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6V6"/><path d="M5 12v6c0 1.4 3.1 2.6 7 2.6 1 0 2-.1 2.8-.2"/><circle cx="18" cy="18" r="2.6"/><path d="M20 20l2 2"/>',
  overview: '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
  messages: '<path d="M4 5h16v11H9l-5 4z"/><path d="M8 9h8M8 12h5"/>',
  recap: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/><path d="M9 15l2 2 4-4"/>',
  activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  servers: '<rect x="4" y="4" width="16" height="6" rx="2"/><rect x="4" y="14" width="16" height="6" rx="2"/><path d="M8 7h.01M8 17h.01"/>',
  ads: '<path d="M4 10v4h3l6 4V6L7 10z"/><path d="M17 9a4 4 0 010 6"/>',
  account: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
};

let current = { id: null, side: null, page: null };
let renderSeq = 0;

function buildRail() {
  const rail = $('#rail');
  const tip = h('div.rail-tip.hidden');
  document.body.append(tip);
  const btn = (id, label, icon, extra = '') => {
    const b = h('a.rail-btn' + extra, { href: '#/' + id, 'aria-label': label, dataset: { id } }, svg(icon));
    b.addEventListener('mouseenter', () => { const r = b.getBoundingClientRect(); tip.textContent = label; tip.style.left = r.right + 12 + 'px'; tip.style.top = r.top + r.height / 2 - 14 + 'px'; tip.classList.remove('hidden'); });
    b.addEventListener('mouseleave', () => tip.classList.add('hidden'));
    return b;
  };
  rail.append(btn('overview', 'Discord Data Viewer', ICONS.logo, '.rail-logo'), h('div.rail-sep'));
  for (const v of VIEWS.slice(1)) rail.append(btn(v.id, v.label, ICONS[v.id] || ICONS.overview));
}

function buildFoot() {
  const u = store.overview?.user || {};
  const name = u.global_name || u.username || 'You';
  $('#side-foot').replaceChildren(
    u.avatar ? h('img', { src: '/media/' + u.avatar.split('/').map(encodeURIComponent).join('/'), alt: '' }) : h('span.nav-avatar', name[0] || '?'),
    h('div.who', h('b', name), h('span', 'Offline · local data only')));
}

async function route() {
  closeDrawer();
  hideTip();
  const r = parseHash();
  const view = byId[r.section] || overview;
  if (!byId[r.section]) r.section = 'overview';
  document.querySelectorAll('.rail-btn').forEach(b => b.classList.toggle('active', b.dataset.id === view.id));
  if (current.id !== view.id) {
    current.id = view.id;
    $('#side-head').textContent = view.sideTitle || view.label;
    const body = $('#side-body');
    body.replaceChildren();
    body.scrollTop = 0;
    current.side = view.sidebar ? view.sidebar(body, r) : null;
  }
  current.side?.update?.(r);
  // values revealed with "Unblur all" blur again on another page (paging or filtering the same page keeps them)
  if (current.page !== r.section + '/' + (r.sub || '')) { current.page = r.section + '/' + (r.sub || ''); setRevealAll(false); }
  const content = $('#content');
  const seq = ++renderSeq;
  // render into a detached holder so a slow, superseded view never overwrites a newer one
  const holder = h('div', { style: { height: '100%' } });
  const proxy = { content: holder };
  content.replaceChildren(page(spinner()));
  content.scrollTop = 0;
  try {
    await view.render(r, proxy);
  } catch (err) {
    console.error(err);
    holder.replaceChildren(page(errorBox(err)));
  }
  if (seq !== renderSeq) return;
  content.replaceChildren(...holder.childNodes);
  if (!content.firstChild) content.append(page());
  document.body.dataset.rendered = location.hash;
}

// Record uncaught errors on <body data-errors> (handy for automated checks; nothing is sent anywhere).
const noteError = msg => { document.body.dataset.errors = ((document.body.dataset.errors || '') + ' | ' + msg).slice(-4000); };
window.addEventListener('error', e => { if (!/ResizeObserver loop/.test(e.message)) noteError(`${e.message} @ ${e.filename?.split('/').pop()}:${e.lineno}`); });
window.addEventListener('unhandledrejection', e => noteError('promise: ' + (e.reason?.message || e.reason)));

function toggleFocus(on) {
  const v = document.body.classList.toggle('focus', on);
  if (v) toast('Focus mode: press F or Esc to show the sidebar again');
}

async function start() {
  buildRail();
  installHelp();
  installRevealAll();
  $('#veil').addEventListener('click', closeDrawer);
  $('#drawer-close').addEventListener('click', closeDrawer);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { if (document.body.classList.contains('focus') && !document.querySelector('#drawer.open')) toggleFocus(false); closeDrawer(); }
    // F toggles focus mode, unless you are typing
    const t = e.target;
    if ((e.key === 'f' || e.key === 'F') && !e.ctrlKey && !e.metaKey && !e.altKey && !(t.closest && t.closest('input, textarea, select, [contenteditable]'))) toggleFocus();
  });
  try {
    [store.meta, store.overview] = await Promise.all([api('meta'), api('overview')]);
    setClock(store.meta.tz);
  } catch (err) {
    $('#content').replaceChildren(page(errorBox(err), h('p.muted', 'Is the viewer still running? Open it again from the Discord Data Viewer window (or start.bat).')));
    return;
  }
  buildFoot();
  window.addEventListener('hashchange', route);
  if (!location.hash) location.replace('#/overview');
  route();
}

start();
