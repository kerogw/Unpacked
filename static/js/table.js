// Tables: client-side (sort / filter / paginate) and server-paged (keyset "load more").
import { h, fmt, esc, secret, download, toCSV, slug, debounce, spinner, webUrl } from './util.js';
import { info } from './help.js';
import { mediaUrl } from './ui.js';

export function renderCell(col, v, row) {
  if (col.render) return col.render(v, row);
  switch (col.kind) {
    case 'num': return typeof v === 'number' ? fmt.num(v) : (v ?? '–');
    case 'secret': return secret(v);
    case 'links': {
      const urls = Array.isArray(v) ? v : String(v || '').split(/\s+/).filter(Boolean);
      if (!urls.length) return '';
      return h('div', urls.map(u => h('div', !webUrl(u) ? String(u) : h('a', { href: u, target: '_blank', rel: 'noopener noreferrer', title: 'Opens on Discord\'s CDN in your browser. A file deleted on Discord will not open.' }, fileName(u)))));
    }
    case 'message': {
      const span = h('span');
      span.innerHTML = highlight(row.snippet || v || '');
      return span;
    }
    case 'server': return h('span', row.icon ? h('img.cell-icon', { src: mediaUrl(row.icon), alt: '' }) : null, v ?? '');
    default:
      if (v === true) return 'yes';
      if (v === false) return 'no';
      if (Array.isArray(v)) return v.join(', ');
      if (v && typeof v === 'object') return JSON.stringify(v);
      if (typeof v === 'string' && DATE_RX.test(v)) return h('span.nw', v);  // keep dates on one line
      return v ?? '';
  }
}

// The cell gets its column kind as a class (num, code…), except 'secret': that class blurs, and only the value inside should.
// Text followed by an (i) icon, with the icon glued to the last word so it never wraps onto a line of its own.
function withInfo(content, key) {
  const icon = info(key);
  if (!icon) return content;
  const m = typeof content === 'string' && content.match(/^([\s\S]*\s)?(\S+)$/);
  return m ? [m[1] || '', h('span.nw', m[2], icon)] : [content, icon];
}

const DATE_RX = /^\d{4}-\d{2}(-\d{2})?([ T]\d{2}:\d{2}(:\d{2})?)?$/;
const cellClass = c => (c.kind === 'secret' ? 'secret-cell' : c.kind || '');

export function fileName(url) {
  try {
    const u = new URL(url);
    return decodeURIComponent(u.pathname.split('/').pop() || u.hostname);
  } catch { return url; }
}

export function highlight(text) {
  return esc(text).replace(/\x02/g, '<mark>').replace(/\x03/g, '</mark>');
}

function cmp(a, b) {
  if (a === b) return 0;
  if (a === null || a === undefined || a === '') return 1;
  if (b === null || b === undefined || b === '') return -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: 'base' });
}

/**
 * dataTable(payload, {pageSize, search, filename, onRow, csvUrl, maxHeight, columns override, emptyText, title, tips, cellTips})
 * payload = {columns:[{key,label,kind}], rows:[...]}
 * tips = {columnKey: glossaryKey} puts an (i) icon in that column's header;
 * cellTips = {columnKey: row => glossaryKey} puts one after a cell's value.
 */
export function dataTable(payload, opts = {}) {
  let columns = (opts.columns || payload.columns).filter(c => !c.hidden);
  let all = payload.rows || [];
  let filtered = all;
  let sortKey = null, sortDir = 1, page = 0, text = '';
  const pageSize = opts.pageSize || 50;
  const wrap = h('div');
  const tbl = h('table.data');
  const foot = h('div.table-foot');
  const countEl = h('span');
  const prev = h('button.btn.small', { onclick: () => { page--; draw(); } }, '‹ Prev');
  const next = h('button.btn.small', { onclick: () => { page++; draw(); } }, 'Next ›');
  const csv = h('button.btn.small.ghost', { title: 'Download all rows as CSV', onclick: () => {
    if (opts.csvUrl) { const a = h('a', { href: opts.csvUrl }); document.body.append(a); a.click(); a.remove(); return; }
    download(slug(opts.filename || opts.title || 'table') + '.csv', toCSV(columns, sortKey ? filtered : filtered), 'text/csv');
  } }, 'CSV');
  const tools = h('div.table-tools');
  if (opts.search !== false && all.length > 10) {
    const box = h('input', { type: 'search', placeholder: 'Filter rows…', class: 'grow' });
    box.addEventListener('input', debounce(() => { text = box.value.trim().toLowerCase(); apply(); }, 150));
    tools.append(box);
  }
  if (opts.toolbar) tools.append(...[].concat(opts.toolbar));
  if (tools.childElementCount) wrap.append(tools);
  const scroller = h('div.table-wrap', opts.maxHeight ? { style: { maxHeight: opts.maxHeight, overflowY: 'auto' } } : null, tbl);
  wrap.append(scroller, foot);
  foot.append(countEl, h('span.spacer'), prev, next, csv);

  function apply() {
    filtered = text ? all.filter(r => columns.some(c => String(r[c.key] ?? '').toLowerCase().includes(text))) : all;
    if (sortKey) filtered = [...filtered].sort((a, b) => sortDir * cmp(a[sortKey], b[sortKey]));
    page = 0;
    draw();
  }
  function draw() {
    const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
    page = Math.max(0, Math.min(page, pages - 1));
    const head = h('tr', columns.map(c => {
      const th = h('th', { class: c.kind === 'num' ? 'num' : '', title: 'Sort by ' + c.label }, c.label,
        opts.tips && opts.tips[c.key] ? info(opts.tips[c.key]) : null,
        sortKey === c.key ? h('span.arrow', sortDir > 0 ? '▲' : '▼') : null);
      th.addEventListener('click', () => {
        if (sortKey === c.key) sortDir = -sortDir; else { sortKey = c.key; sortDir = c.kind === 'num' ? -1 : 1; }
        apply();
      });
      return th;
    }));
    const body = h('tbody');
    const slice = filtered.slice(page * pageSize, (page + 1) * pageSize);
    if (!slice.length) body.append(h('tr', h('td', { colspan: columns.length, class: 'muted' }, opts.emptyText || 'Nothing here.')));
    for (const r of slice) {
      const tr = h('tr', columns.map(c => h('td', { class: cellClass(c) },
        opts.cellTips && opts.cellTips[c.key] ? withInfo(renderCell(c, r[c.key], r), opts.cellTips[c.key](r)) : renderCell(c, r[c.key], r))));
      if (opts.onRow) { tr.classList.add('clickable'); tr.addEventListener('click', e => { if (e.target.closest('a,.secret')) return; opts.onRow(r, tr, e); }); }
      body.append(tr);
    }
    tbl.replaceChildren(h('thead', head), body);
    const from = filtered.length ? page * pageSize + 1 : 0;
    countEl.textContent = `${fmt.num(from)}–${fmt.num(Math.min(filtered.length, (page + 1) * pageSize))} of ${fmt.num(filtered.length)}` +
      (filtered.length !== all.length ? ` (filtered from ${fmt.num(all.length)})` : '');
    prev.disabled = page === 0;
    next.disabled = page >= pages - 1;
    prev.style.display = next.style.display = pages > 1 ? '' : 'none';
  }
  wrap.setData = (p) => { all = p.rows || []; if (p.columns && !opts.columns) columns = p.columns; apply(); };
  apply();
  return wrap;
}

/**
 * pagedTable({columns, fetchPage(cursor) -> payload{rows,total,cursor}, csvUrl, expand(row) -> Promise<Node>, title, hide, render})
 * hide = column keys to leave out; render = {columnKey: (value, row) => Node} to draw a column differently.
 * Rows load in pages with a "Load more" button (keyset pagination on the server).
 */
export function pagedTable(opts) {
  const wrap = h('div');
  const tbl = h('table.data');
  const body = h('tbody');
  const foot = h('div.table-foot');
  const countEl = h('span');
  const more = h('button.btn.small', { onclick: () => load() }, 'Load more');
  const csv = h('button.btn.small.ghost', { title: 'Download as CSV (server-side, all matching rows up to the limit)', onclick: () => {
    const a = h('a', { href: opts.csvUrl() }); document.body.append(a); a.click(); a.remove();
  } }, 'CSV');
  let cursor = null, total = null, count = 0, loading = false;
  let columns = opts.columns;
  wrap.append(h('div.table-wrap', tbl), foot);
  foot.append(countEl, h('span.spacer'), more, csv);

  function header() {
    if (!columns) { tbl.replaceChildren(body); return; }
    tbl.replaceChildren(h('thead', h('tr', columns.map(c => h('th', { class: c.kind === 'num' ? 'num' : '' }, c.label)))), body);
  }
  async function load(reset) {
    if (loading) return;
    loading = true;
    more.disabled = true;
    if (reset) { cursor = null; count = 0; total = null; body.replaceChildren(h('tr', h('td', { colspan: 20 }, spinner()))); }
    try {
      const p = await opts.fetchPage(cursor);
      if (reset) { body.replaceChildren(); if (p.columns) columns = p.columns.filter(c => !(opts.hide || []).includes(c.key)).map(c => (opts.render && opts.render[c.key] ? { ...c, render: opts.render[c.key] } : c)); header(); }
      if (p.total !== null && p.total !== undefined) total = p.total;
      for (const r of p.rows) {
        const tr = h('tr', columns.map(c => h('td', { class: cellClass(c) }, renderCell(c, r[c.key], r))));
        if (opts.expand) {
          tr.classList.add('clickable');
          tr.addEventListener('click', async e => {
            if (e.target.closest('a,.secret')) return;
            const nx = tr.nextElementSibling;
            if (nx && nx.classList.contains('expanded')) { nx.remove(); return; }
            const cell = h('td', { colspan: columns.length }, spinner());
            tr.after(h('tr.expanded', cell));
            try { cell.replaceChildren(await opts.expand(r)); } catch (err) { cell.replaceChildren(String(err.message || err)); }
          });
        }
        body.append(tr);
      }
      count += p.rows.length;
      if (!count) body.replaceChildren(h('tr', h('td', { colspan: columns.length, class: 'muted' }, 'No events match these filters.')));
      cursor = p.cursor;
      countEl.textContent = `Showing ${fmt.num(count)}${total !== null ? ' of ' + fmt.num(total) : ''}` + (opts.expand ? ' · click a row for the raw JSON' : '');
      more.style.display = cursor ? '' : 'none';
    } catch (err) {
      body.replaceChildren(h('tr', h('td', { colspan: 20, class: 'muted' }, 'Error: ' + (err.message || err))));
    } finally { loading = false; more.disabled = false; }
  }
  header();
  wrap.reload = () => load(true);
  load(true);
  return wrap;
}
