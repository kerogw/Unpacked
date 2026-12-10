// Small DOM, formatting and API helpers. No third-party code.

export const $ = (sel, el = document) => el.querySelector(sel);
export const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];

/** True only for http(s) addresses. Anything else from the package is shown as text, never as a link. */
export const webUrl = u => /^https?:\/\/[^\s]+$/i.test(String(u ?? ''));

/** Hyperscript: h('div.card#id', {onclick, title, dataset:{...}}, children...) */
export function h(tag, attrs, ...children) {
  let [name, ...rest] = tag.split(/(?=[.#])/);
  const el = document.createElement(name || 'div');
  for (const r of rest) {
    if (r[0] === '.') el.classList.add(r.slice(1));
    else if (r[0] === '#') el.id = r.slice(1);
  }
  if (attrs && (typeof attrs !== 'object' || attrs instanceof Node || Array.isArray(attrs))) {
    children.unshift(attrs);
    attrs = null;
  }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k === 'class') el.className += ' ' + v;
    else if (k === 'html') el.innerHTML = v;
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  append(el, children);
  return el;
}

export function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function clear(el) { while (el.firstChild) el.firstChild.remove(); return el; }

export function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

export function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) {
    if (v === undefined || v === null || v === '' || v === false) continue;
    p.set(k, v === true ? '1' : String(v));
  }
  const s = p.toString();
  return s ? '?' + s : '';
}

const inflight = new Map();
export async function api(path, params) {
  const url = '/api/' + path + qs(params);
  if (inflight.has(url)) return inflight.get(url);
  const p = fetch(url, { headers: { Accept: 'application/json' } }).then(async r => {
    let body;
    try { body = await r.json(); } catch { body = { error: `HTTP ${r.status}` }; }
    if (!r.ok || body?.error) throw new Error(body?.error || `HTTP ${r.status}`);
    return body;
  }).finally(() => inflight.delete(url));
  inflight.set(url, p);
  return p;
}
export const apiUrl = (path, params) => '/api/' + path + qs(params);
export async function apiPost(path, body) {
  const r = await fetch('/api/' + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const out = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok || out.error) throw new Error(out.error || `HTTP ${r.status}`);
  return out;
}

// ---- formatting --------------------------------------------------------------
const nf = new Intl.NumberFormat(undefined);
const nf1 = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
export const fmt = {
  num: v => (v === null || v === undefined || v === '') ? '–' : (typeof v === 'number' ? nf.format(v) : v),
  dec: v => (v === null || v === undefined) ? '–' : nf1.format(v),
  compact(v) {
    if (v === null || v === undefined) return '–';
    const a = Math.abs(v);
    if (a >= 1e9) return nf1.format(v / 1e9) + 'B';
    if (a >= 1e6) return nf1.format(v / 1e6) + 'M';
    if (a >= 1e4) return nf1.format(v / 1e3) + 'K';
    return nf.format(Math.round(v * 10) / 10);
  },
  bytes(n) {
    if (n === null || n === undefined) return '–';
    const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return (i ? nf1.format(n) : n) + ' ' + u[i];
  },
  // ms are UTC; they are shown in the time zone you were in (tz = a message's own offset in minutes)
  date: (ms, tz) => ms ? wall(ms, tz).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : '–',
  datetime: (ms, tz) => ms ? wall(ms, tz).toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '–',
  time: (ms, tz) => wall(ms, tz).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }),
  day(s) { if (!s) return '–'; const d = new Date(s + (s.length === 7 ? '-01' : '') + 'T00:00:00'); return isNaN(d) ? s : d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: s.length === 7 ? undefined : 'numeric' }); },
  dur(ms) {
    if (!ms && ms !== 0) return '–';
    const s = Math.round(ms / 1000);
    if (s < 60) return s + 's';
    if (s < 3600) return Math.floor(s / 60) + 'm ' + (s % 60) + 's';
    if (s < 86400) return Math.floor(s / 3600) + 'h ' + Math.floor((s % 3600) / 60) + 'm';
    return Math.floor(s / 86400) + 'd ' + Math.floor((s % 86400) / 3600) + 'h';
  },
  age(ms) {
    if (!ms) return '–';
    const days = Math.floor((Date.now() - ms) / 86400000);
    const y = Math.floor(days / 365.25), m = Math.floor((days - y * 365.25) / 30.44);
    return (y ? `${y} year${y > 1 ? 's' : ''}` : '') + (m ? `${y ? ', ' : ''}${m} month${m > 1 ? 's' : ''}` : (y ? '' : `${days} days`));
  },
  pct: v => nf1.format(v) + '%',
};

// ---- local time as you saw it --------------------------------------------------
// The server sends the UTC offsets of the time zones you sent from (see app/tz.py).
let SPAN_START = [], SPAN_OFF = [];
export function setClock(tz) {
  SPAN_START = (tz?.spans || []).map(s => s[0]);
  SPAN_OFF = (tz?.spans || []).map(s => s[1]);
}
export function offsetAt(ms) {
  if (!SPAN_START.length) return -new Date(ms).getTimezoneOffset();
  let lo = 0, hi = SPAN_START.length - 1;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (SPAN_START[mid] <= ms) lo = mid; else hi = mid - 1; }
  return SPAN_OFF[lo];
}
/** A Date whose ordinary (local) fields show the wall-clock time you saw at UTC `ms`. */
export function wall(ms, tz) {
  const u = new Date(ms + (tz ?? offsetAt(ms)) * 60000);
  return new Date(u.getUTCFullYear(), u.getUTCMonth(), u.getUTCDate(), u.getUTCHours(), u.getUTCMinutes(), u.getUTCSeconds(), u.getUTCMilliseconds());
}
/** UTC ms of a local 'YYYY-MM-DD' midnight. */
export function fromWall(day) {
  const w = Date.parse(day + 'T00:00:00Z');
  return w - offsetAt(w - offsetAt(w) * 60000) * 60000;
}

export function periodLabel(p, bucket) {
  if (!p) return '';
  if (bucket === 'month') { const d = new Date(p + '-01T00:00:00'); return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short' }); }
  if (bucket === 'year') return p;
  const d = new Date(p + 'T00:00:00');
  const s = d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
  return bucket === 'week' ? 'Week of ' + s : s;
}

// ---- downloads -----------------------------------------------------------------
export function download(filename, data, type = 'text/plain') {
  const blob = data instanceof Blob ? data : new Blob([data], { type });
  const a = h('a', { href: URL.createObjectURL(blob), download: filename });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

export function toCSV(columns, rows) {
  const cell = v => {
    if (v === null || v === undefined) return '';
    if (typeof v === 'object') v = JSON.stringify(v);
    v = String(v).replace(/[\x02\x03]/g, '');
    if (/^[=+\-@]/.test(v) && !/^-?\d/.test(v)) v = "'" + v;
    return /[",\n\r]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
  };
  const lines = [columns.map(c => cell(c.label)).join(',')];
  for (const r of rows) lines.push(columns.map(c => cell(r[c.key])).join(','));
  return '﻿' + lines.join('\r\n');
}

export function slug(s) { return String(s || 'export').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'export'; }

export function toast(msg, ms = 2200) {
  const t = h('div.toast', msg);
  document.body.append(t);
  setTimeout(() => t.remove(), ms);
}

export function debounce(fn, ms = 250) {
  let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

// ---- JSON viewer ---------------------------------------------------------------
export function jsonView(obj) {
  const json = JSON.stringify(obj, null, 2) ?? 'null';
  const html = esc(json).replace(/(&quot;(?:\\.|[^\\&]|&(?!quot;))*?&quot;)(\s*:)?|\b(true|false)\b|\bnull\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g,
    (m, str, colon, bool) => {
      if (str) return colon ? `<span class="k">${str}</span>${colon}` : `<span class="s">${str}</span>`;
      if (bool) return `<span class="b">${m}</span>`;
      if (m === 'null') return `<span class="z">${m}</span>`;
      return `<span class="n">${m}</span>`;
    });
  return h('pre.json', { html });
}

// ---- blurred values ----------------------------------------------------------------------------
// Personal values (e-mail, phone, IP, card details…) are blurred until clicked. "Unblur all" in the page
// head reveals every one on the page; leaving the page blurs them again.
const SECRET_TIP = { hidden: 'Blurred – click or press Enter to reveal', shown: 'Click to blur again' };
export function secret(text) {
  if (text === null || text === undefined || text === '') return h('span.muted', '–');
  const s = h('span.secret', { tabindex: 0, role: 'button', 'aria-pressed': 'false', 'data-tip': SECRET_TIP.hidden }, String(text));
  const toggle = e => {
    e.preventDefault();
    e.stopPropagation();
    const shown = s.classList.toggle('shown');
    s.setAttribute('aria-pressed', String(shown));
    s.dataset.tip = shown ? SECRET_TIP.shown : SECRET_TIP.hidden;
  };
  s.addEventListener('click', toggle);
  s.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') toggle(e); });
  return s;
}

/** Blur a whole card except its head, for charts whose labels are personal values. A click reveals it. */
export function secretBlock(card) {
  card.classList.add('secret-block');
  card.addEventListener('click', e => {
    if (card.classList.contains('shown') || document.body.classList.contains('reveal-secrets') || e.target.closest('.card-head')) return;
    e.stopPropagation();
    card.classList.add('shown');
  });
  return card;
}

const revealBtn = h('button.btn.small#reveal-all', { type: 'button' });
// an eye (values hidden) or a crossed-out eye (values showing), drawn inline so no icon font or file is needed
function eyeIcon(crossed) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>' + (crossed ? '<path d="M4 4l16 16"/>' : '');
  return svg;
}
const revealed = () => document.body.classList.contains('reveal-secrets');
export function setRevealAll(on) {
  document.body.classList.toggle('reveal-secrets', on);
  if (!on) {
    document.querySelectorAll('span.secret.shown').forEach(s => { s.classList.remove('shown'); s.setAttribute('aria-pressed', 'false'); s.dataset.tip = SECRET_TIP.hidden; });
    document.querySelectorAll('.secret-block.shown').forEach(b => b.classList.remove('shown'));
  }
  syncRevealButton();
}
function syncRevealButton() {
  const on = revealed();
  const label = on ? 'Blur all' : 'Unblur all';
  if (revealBtn.lastChild?.textContent !== label) revealBtn.replaceChildren(eyeIcon(on), h('span', label));
  revealBtn.setAttribute('aria-pressed', String(on));
  revealBtn.classList.toggle('ghost', !on);
  revealBtn.dataset.tip = on ? 'Blur every personal value on this page again' : 'Show every blurred value on this page (e-mail, phone, IP…). They blur again when you leave the page.';
  const head = $('#main-head');
  const any = !!document.querySelector('#content span.secret, #content .secret-block');
  if (any && revealBtn.parentNode !== head) head.append(revealBtn);
  else if (!any && revealBtn.parentNode) revealBtn.remove();
}
/** Keep the "Unblur all" button in the page head whenever the page shows blurred values. */
export function installRevealAll() {
  revealBtn.addEventListener('click', () => setRevealAll(!revealed()));
  const sync = debounce(syncRevealButton, 30);
  const mo = new MutationObserver(sync);
  mo.observe($('#content'), { childList: true, subtree: true });
  mo.observe($('#main-head'), { childList: true });
}

export function initials(name) {
  return String(name || '?').replace(/[^\p{L}\p{N} ]/gu, '').split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase() || '#';
}

export function spinner(text = 'Loading…') { return h('div.loader', h('span.spinner'), ' ', text); }

export function errorBox(err) { return h('div.error-box', 'Could not load this view: ', String(err?.message || err)); }

export const store = { meta: null, overview: null };
