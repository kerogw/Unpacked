// Messages: conversation tree, chat-style reader, full-text search and statistics.
import { h, fmt, api, apiUrl, apiPost, esc, debounce, spinner, errorBox, toast, store, wall, webUrl } from '../util.js';
import {
  page, tiles, setHead, card, note, href, go, setParams, avatar, mediaUrl, asyncSlot, getTree, channelTitle,
  channelWhere, me, dateInputs, selectInput, resetButton, tabs, info,
} from '../ui.js';
import { timeCard, hbarCard, heatCard, chartCard, Calendar, Columns } from '../charts.js';
import { dataTable, fileName } from '../table.js';

const FILTER_KEYS = ['channel', 'guild', 'kind', 'from', 'to', 'has_att'];
const pick = (p, keys) => Object.fromEntries(keys.filter(k => p[k]).map(k => [k, p[k]]));
const GROUP_GAP = 7 * 60 * 1000;

// ============================================================================================
// sidebar
// ============================================================================================
function sidebar(el) {
  const state = { items: new Map(), openServer: null, route: null };
  const search = h('input.side-search', { type: 'search', placeholder: 'Find a conversation…' });
  const fixed = [
    ['browse', 'All conversations', '☰'], ['search', 'Search messages', '⌕'], ['stats', 'Stats', '▤'], ['attachments', 'Attachments', '⎙'], ['compare', 'Compare periods', '⇄'],
  ].map(([sub, label, glyph]) => h('a.nav-item', { href: href('messages', sub), dataset: { sub } }, h('span.glyph', glyph), h('span.label', label)));
  const list = h('div', spinner());
  el.append(search, ...fixed, list);

  let tree = null;
  const item = (c, glyph) => {
    const a = h('a.nav-item', { href: href('messages', 'browse', { channel: c.id }), title: `${channelTitle(c)} · ${fmt.num(c.n_msgs)} messages` },
      glyph ? h('span.glyph', glyph) : avatar(c.display, c.icon),
      h('span.label', c.display), h('span.badge', fmt.compact(c.n_msgs)));
    state.items.set(c.id, a);
    return a;
  };
  const section = (title, count, children, open = true, gloss = null) => {
    const body = h('div', open ? children() : null);
    const head = h('div.nav-sec.toggle', { title: 'Show / hide' }, h('span', open ? '▾' : '▸'), title, gloss ? info(gloss) : null, h('span.count', fmt.num(count)));
    let built = open;
    head.addEventListener('click', () => {
      const hidden = body.classList.toggle('hidden');
      if (!built) { body.append(...children()); built = true; body.classList.remove('hidden'); }
      head.firstChild.textContent = hidden && built && body.classList.contains('hidden') ? '▸' : '▾';
    });
    if (!open) body.classList.add('hidden');
    return [head, body];
  };
  const serverBlock = s => {
    const kids = h('div.server-children.hidden');
    const headEl = h('div.server-head', { title: s.name },
      h('span.caret', '▸'), avatar(s.name, s.icon), h('span.label', { style: { flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } }, s.name),
      h('span.badge.small.muted', fmt.compact(s.n_msgs)));
    let built = false;
    const open = (v) => {
      if (v && !built) {
        kids.append(h('a.nav-item', { href: href('messages', 'stats', { guild: s.key }) }, h('span.glyph', '▤'), h('span.label', 'Server stats')),
          ...s.channels.filter(c => c.n_msgs > 0).map(c => item(c, '#')));
        built = true;
      }
      kids.classList.toggle('hidden', !v);
      headEl.classList.toggle('open', v);
    };
    headEl.addEventListener('click', () => open(kids.classList.contains('hidden')));
    s._open = open;
    return [headEl, kids];
  };

  function full() {
    state.items.clear();
    const dms = tree.dms.filter(c => c.n_msgs > 0), groups = tree.groups.filter(c => c.n_msgs > 0);
    list.replaceChildren(
      ...section('Direct messages', dms.length, () => dms.map(c => item(c)), true, 'dm'),
      ...section('Group DMs', groups.length, () => groups.map(c => item(c)), groups.length < 40, 'group_dm'),
      ...section('Servers', tree.servers.length, () => tree.servers.flatMap(serverBlock)));
    highlight();
  }
  function filtered(text) {
    state.items.clear();
    const t = text.toLowerCase();
    const hits = [];
    for (const c of tree.byId.values()) {
      if (!c.n_msgs) continue;
      const hay = (c.display + ' ' + (c.guild_name || '')).toLowerCase();
      if (hay.includes(t)) hits.push(c);
    }
    hits.sort((a, b) => b.n_msgs - a.n_msgs);
    const servers = tree.servers.filter(s => (s.name || '').toLowerCase().includes(t));
    list.replaceChildren(
      h('div.nav-sec', 'Conversations', h('span.count', fmt.num(hits.length))),
      ...hits.slice(0, 300).map(c => {
        const a = item(c, c.kind === 'guild' ? '#' : null);
        if (c.kind === 'guild') a.querySelector('.label').textContent = `${c.display} · ${c.guild_name || ''}`;
        return a;
      }),
      servers.length ? h('div.nav-sec', 'Servers', h('span.count', fmt.num(servers.length))) : null,
      ...servers.slice(0, 50).map(s => h('a.nav-item', { href: href('messages', 'stats', { guild: s.key }) }, avatar(s.name, s.icon), h('span.label', s.name), h('span.badge', fmt.compact(s.n_msgs)))));
    highlight();
  }
  function highlight() {
    const r = state.route;
    if (!r) return;
    fixed.forEach(a => a.classList.toggle('active', !r.params.channel && a.dataset.sub === (r.sub || 'browse') && !(r.sub === 'stats' && r.params.guild)));
    for (const [id, a] of state.items) a.classList.toggle('active', id === r.params.channel);
    const c = tree?.byId.get(r.params.channel);
    if (c && c.kind === 'guild' && !search.value) {
      const s = tree.serverByKey.get(c.guild_key || 'former:(unknown server)');
      if (s?._open) { s._open(true); state.items.get(c.id)?.classList.add('active'); }
    }
    const act = state.items.get(r.params.channel);
    const sb = act?.closest('#side-body');
    if (act && sb && act.offsetParent) {
      const top = act.offsetTop;
      if (top < sb.scrollTop || top > sb.scrollTop + sb.clientHeight - 40) sb.scrollTop = Math.max(0, top - sb.clientHeight / 3);
    }
  }
  getTree().then(t => { tree = t; full(); }).catch(err => list.replaceChildren(errorBox(err)));
  search.addEventListener('input', debounce(() => { if (!tree) return; search.value.trim() ? filtered(search.value.trim()) : full(); }, 150));
  return { update(r) { state.route = r; if (tree) highlight(); } };
}

// ============================================================================================
// markdown-lite renderer (Discord flavoured, escaped first)
// ============================================================================================
const mentionCache = new Map();
async function resolveMentions(texts) {
  const ids = new Set();
  for (const t of texts) for (const m of String(t || '').matchAll(/<(?:@!?|#)(\d{5,25})>/g)) if (!mentionCache.has(m[1])) ids.add(m[1]);
  const list = [...ids];
  for (let i = 0; i < list.length; i += 150) {
    const chunk = list.slice(i, i + 150);
    try {
      const res = await api('messages/mentions', { ids: chunk.join(',') });
      for (const id of chunk) mentionCache.set(id, res[id] || null);
    } catch { /* unresolved mentions just show the id */ }
  }
}
const URL_RX = /\bhttps?:\/\/[^\s<]+[^\s<.,:;"')\]!?]/g;
export function renderMarkdown(text) {
  const slots = [];
  const keep = html => `\u0000${slots.push(html) - 1}\u0000`;
  let s = String(text || '');
  // code first, on raw text
  s = s.replace(/```(?:[\w+-]{1,20}\n)?([\s\S]*?)```/g, (_, code) => keep(`<pre>${esc(code.replace(/^\n|\n$/g, ''))}</pre>`));
  s = s.replace(/`([^`\n]+)`/g, (_, code) => keep(`<code>${esc(code)}</code>`));
  // links before escaping (so & stays intact in hrefs)
  s = s.replace(/<(https?:\/\/[^\s>]+)>/g, (_, u) => keep(`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u)}</a>`));
  s = s.replace(/\[([^\]\n]{1,200})\]\((https?:\/\/[^\s)]+)\)/g, (_, t, u) => keep(`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer" title="${esc(u)}">${esc(t)}</a>`));
  s = s.replace(URL_RX, u => keep(`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u)}</a>`));
  // mentions, emoji, timestamps
  s = s.replace(/<@!?(\d{5,25})>/g, (_, id) => { const m = mentionCache.get(id); return keep(`<span class="mention" title="${id}">@${esc(m?.name || 'user ' + id.slice(-4))}</span>`); });
  s = s.replace(/<#(\d{5,25})>/g, (_, id) => { const m = mentionCache.get(id); return keep(`<span class="mention" title="${id}">${esc(m?.name || '#channel')}</span>`); });
  s = s.replace(/<@&(\d{5,25})>/g, (_, id) => keep(`<span class="mention" title="role ${id}">@role</span>`));
  s = s.replace(/<a?:(\w{1,40}):(\d{5,25})>/g, (_, name) => keep(`<span class="cemoji" title="Custom emoji">:${esc(name)}:</span>`));
  s = s.replace(/<t:(-?\d{1,13})(?::([tTdDfFR]))?>/g, (_, sec) => keep(`<span class="mention" title="Timestamp">${esc(fmt.datetime(Number(sec) * 1000))}</span>`));
  s = esc(s);
  // inline formatting
  s = s.replace(/\|\|([\s\S]+?)\|\|/g, '<span class="spoiler" title="Spoiler – click to reveal">$1</span>');
  s = s.replace(/\*\*\*(.+?)\*\*\*/g, '<b><i>$1</i></b>').replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/__(.+?)__/g, '<u>$1</u>');
  s = s.replace(/(^|[^\w*])\*(?!\s)([^*\n]+?)\*(?!\w)/g, '$1<i>$2</i>').replace(/(^|[^\w])_(?!\s)([^_\n]+?)_(?!\w)/g, '$1<i>$2</i>');
  s = s.replace(/~~(.+?)~~/g, '<s>$1</s>');
  s = s.replace(/^(#{1,3}) (.+)$/gm, (_, hs, t) => `<b style="font-size:${[0, 18, 16, 15][hs.length]}px">${t}</b>`);
  s = s.replace(/^-# (.+)$/gm, '<span class="muted small">$1</span>');
  s = s.replace(/^&gt; (.*)$/gm, '<blockquote>$1</blockquote>').replace(/<\/blockquote>\n<blockquote>/g, '\n');
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => slots[+i]);
}

function attachmentEl(url, compact = false) {
  const name = fileName(url);
  const ext = (name.match(/\.(\w{1,5})$/) || [])[1] || 'file';
  const cls = compact ? '.compact' : '';
  if (!webUrl(url)) return h('span.att' + cls, { title: String(url) }, h('span.ext', ext), h('span.att-name', name));
  return h('a.att' + cls, { href: url, target: '_blank', rel: 'noopener noreferrer', title: 'Opens on Discord\'s CDN in your browser. A file deleted on Discord will not open.' },
    h('span.ext', ext), h('span.att-name', name), compact ? null : h('small', 'Discord CDN'));
}

// ============================================================================================
// chat reader
// ============================================================================================
function dayKey(m) { const d = wall(m.ts, m.tz); return d.getFullYear() * 10000 + d.getMonth() * 100 + d.getDate(); }
const longDay = m => wall(m.ts, m.tz).toLocaleDateString(undefined, { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });

function msgNodes(m, prev, hitId) {
  const nodes = [];
  const newDay = !prev || dayKey(prev) !== dayKey(m);
  const head = newDay || m.ts - prev.ts > GROUP_GAP;
  if (newDay) { const d = h('div.chat-day', longDay(m)); d._day = true; nodes.push(d); }
  const who = me();
  const body = h('div.body', { html: renderMarkdown(m.content) });
  const el = h('div.msg' + (head ? '.head' : '') + (m.id === hitId ? '.hit' : ''), { dataset: { id: m.id } },
    head ? h('div.av', who.avatar ? h('img', { src: mediaUrl(who.avatar), alt: '' }) : avatar(who.name, null)) : h('div.av', h('span.side-ts', fmt.time(m.ts, m.tz))),
    h('div', { style: { minWidth: 0 } },
      head ? h('div.hdr', h('b', who.name), h('span.ts', fmt.datetime(m.ts, m.tz))) : null,
      m.content ? body : null,
      m.attachments.length ? h('div.atts', m.attachments.map(attachmentEl)) : null,
      !m.content && !m.attachments.length ? h('div.body.muted', '(no text – probably a sticker, embed or call)') : null));
  el._m = m;
  nodes.push(el);
  return nodes;
}

async function reader(route, content) {
  const cid = route.params.channel;
  const tree = await getTree().catch(() => null);
  const c = tree?.byId.get(cid);
  const scroll = h('div.chat-scroll');
  const list = h('div');
  const topLoad = h('div.loader.hidden', spinner('Loading older messages…'));
  const botLoad = h('div.loader.hidden', spinner('Loading newer messages…'));
  scroll.append(topLoad, list, botLoad);
  const dateBox = h('input', { type: 'date', title: 'Jump to a date', value: route.params.date || '' });
  dateBox.addEventListener('change', () => dateBox.value && go('messages', 'browse', { channel: cid, date: dateBox.value }));
  const findBox = h('input', { type: 'search', placeholder: 'Search this conversation…', style: { width: '220px' } });
  findBox.addEventListener('keydown', e => { if (e.key === 'Enter' && findBox.value.trim()) go('messages', 'search', { q: findBox.value.trim(), channel: cid }); });
  const bar = h('div.chat-bar',
    h('a.btn.small', { href: href('messages', 'browse', { channel: cid, after: '0' }), title: 'Jump to your first message here' }, '⇤ First'),
    h('a.btn.small', { href: href('messages', 'browse', { channel: cid }), title: 'Jump to your latest message here' }, 'Latest ⇥'),
    h('span.filter-group', h('span.lbl', 'Jump to'), dateBox),
    h('span', { style: { flex: 1 } }),
    findBox,
    h('a.btn.small', { href: href('messages', 'stats', { channel: cid }) }, 'Stats'),
    h('a.btn.small.ghost', { href: apiUrl('messages/export', { channel: cid, as: 'txt' }), title: 'Download this whole conversation as a plain text file' }, 'TXT'),
    h('a.btn.small.ghost', { href: apiUrl('messages/export', { channel: cid, as: 'html' }), title: 'Download this whole conversation as one HTML file that opens offline in any browser' }, 'HTML'));
  content.replaceChildren(h('div.page.full', h('div.chat', bar, scroll)));
  list.append(spinner());

  const params = { channel: cid, limit: 100 };
  if (route.params.around) params.around = route.params.around;
  else if (route.params.date) params.date = route.params.date;
  else if (route.params.after !== undefined) params.after = route.params.after;
  const first = await api('messages/list', params);
  const ch = first.channel || c || {};
  const title = ch.kind === 'guild' ? '#' + ch.display : (ch.display || 'Conversation');
  const where = ch.kind === 'guild' ? (ch.guild_label || ch.guild_name || 'Server') : ch.kind === 'dm' ? 'Direct message' : 'Group DM';
  const others = (ch.recipient_names || []).filter(Boolean);
  if (ch.kind === 'dm' || ch.kind === 'group_dm') bar.append(renameButton(ch));
  setHead(title, `${where}${ch.kind === 'group_dm' && others.length ? ' with ' + others.slice(0, 6).join(', ') + (others.length > 6 ? '…' : '') : ''} · ${fmt.num(ch.n_msgs)} messages · ${fmt.date(ch.first_ts)} – ${fmt.date(ch.last_ts)}`);
  if (!first.messages.length) { list.replaceChildren(h('div.empty', 'No messages in this conversation.')); return; }

  let msgs = first.messages, hasOlder = first.has_older, hasNewer = first.has_newer, busy = false;
  await resolveMentions(msgs.map(m => m.content));
  list.replaceChildren();
  let prev = null;
  for (const m of msgs) { list.append(...msgNodes(m, prev, route.params.around)); prev = m; }
  let oldest = msgs[0], newest = msgs[msgs.length - 1];

  // initial position
  requestAnimationFrame(() => {
    let target = null;
    if (route.params.around) target = list.querySelector(`.msg[data-id="${CSS.escape(route.params.around)}"]`);
    else if (route.params.date) {
      target = [...list.querySelectorAll('.msg')].find(e => ymd(wall(e._m.ts, e._m.tz)) >= route.params.date);
      if (target?.previousElementSibling?._day) target = target.previousElementSibling;
    }
    if (target) scroll.scrollTop = route.params.around ? target.offsetTop - scroll.clientHeight / 2 + target.offsetHeight / 2 : target.offsetTop - 8;
    else if (route.params.after === undefined) scroll.scrollTop = scroll.scrollHeight;
    else scroll.scrollTop = 0;
  });

  async function older() {
    if (busy || !hasOlder) return;
    busy = true; topLoad.classList.remove('hidden');
    try {
      const r = await api('messages/list', { channel: cid, before: oldest.id, limit: 100 });
      await resolveMentions(r.messages.map(m => m.content));
      hasOlder = r.has_older;
      if (!r.messages.length) { hasOlder = false; return; }
      const prevH = scroll.scrollHeight, prevTop = scroll.scrollTop;
      // remove the old first message (and its day divider) and re-render it with the right predecessor
      const firstMsg = list.querySelector('.msg');
      if (firstMsg?.previousElementSibling?._day) firstMsg.previousElementSibling.remove();
      firstMsg?.remove();
      const frag = document.createDocumentFragment();
      let p = null;
      for (const m of r.messages) { frag.append(...msgNodes(m, p, route.params.around)); p = m; }
      frag.append(...msgNodes(oldest, p, route.params.around));
      list.prepend(frag);
      oldest = r.messages[0];
      scroll.scrollTop = prevTop + (scroll.scrollHeight - prevH);
    } catch (err) { toast('Could not load older messages: ' + err.message); }
    finally { busy = false; topLoad.classList.add('hidden'); }
  }
  async function newer() {
    if (busy || !hasNewer) return;
    busy = true; botLoad.classList.remove('hidden');
    try {
      const r = await api('messages/list', { channel: cid, after: newest.id, limit: 100 });
      await resolveMentions(r.messages.map(m => m.content));
      hasNewer = r.has_newer;
      if (!r.messages.length) { hasNewer = false; return; }
      let p = newest;
      for (const m of r.messages) { list.append(...msgNodes(m, p, route.params.around)); p = m; }
      newest = r.messages[r.messages.length - 1];
    } catch (err) { toast('Could not load newer messages: ' + err.message); }
    finally { busy = false; botLoad.classList.add('hidden'); }
  }
  scroll.addEventListener('scroll', () => {
    if (scroll.scrollTop < 600) older();
    if (scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 600) newer();
  }, { passive: true });
  list.addEventListener('click', e => { const sp = e.target.closest('.spoiler'); if (sp) sp.classList.toggle('shown'); });
}

// ============================================================================================
// browse index (all conversations)
// ============================================================================================
async function browseIndex(route, content) {
  const tree = await getTree();
  setHead('All conversations', 'Every DM, group DM and server channel you have messages in');
  const kind = route.params.kind || '';
  const rows = [];
  for (const c of tree.byId.values()) {
    if (!c.n_msgs || (kind && c.kind !== kind)) continue;
    rows.push({ id: c.id, name: channelTitle(c), where: channelWhere(c), kind: { dm: 'DM', group_dm: 'Group DM', guild: 'Server' }[c.kind],
      n_msgs: c.n_msgs, n_att: c.n_att, first: c.first_ts ? ymd(wall(c.first_ts)) : '', last: c.last_ts ? ymd(wall(c.last_ts)) : '' });
  }
  rows.sort((a, b) => b.n_msgs - a.n_msgs);
  const t = tabs([['', 'All'], ['dm', 'DMs'], ['group_dm', 'Group DMs'], ['guild', 'Server channels']].map(([k, l]) =>
    ({ label: l, href: href('messages', 'browse', k ? { kind: k } : {}), active: kind === k, gloss: { dm: 'dm', group_dm: 'group_dm' }[k] })));
  if (!rows.length) { content.replaceChildren(page(note('This package has no messages (the Messages folder is missing or empty).', true))); return; }
  content.replaceChildren(page(h('div.filters', t, h('span.muted.small', 'Click a row to open the chat. Unnamed DMs are people Discord did not name in the export.', info('unknown_dm'))),
    h('div.card', dataTable({
      columns: [{ key: 'name', label: 'Conversation' }, { key: 'where', label: 'Where' }, { key: 'kind', label: 'Type' },
        { key: 'n_msgs', label: 'Your messages', kind: 'num' }, { key: 'n_att', label: 'Attachments', kind: 'num' },
        { key: 'first', label: 'First' }, { key: 'last', label: 'Last' }], rows,
    }, { filename: 'conversations', pageSize: 100, onRow: r => go('messages', 'browse', { channel: r.id }) }))));
}

// ============================================================================================
// filters shared by search and stats
// ============================================================================================
async function filterBar(route, { query = false, sort = false } = {}) {
  const tree = await getTree();
  const p = route.params;
  const bar = h('div.filters');
  if (query) {
    const box = h('input', { type: 'search', placeholder: 'Search… words, "a phrase", in:, server:, has:, before:, after:, mentions:', value: p.q || '', autocomplete: 'off', spellcheck: false });
    const submit = () => setParams(route, { q: box.value.trim(), page: '' });
    bar.append(searchAutocomplete(box, submit), h('button.btn.primary', { onclick: submit }, 'Search'));
    setTimeout(() => box.focus(), 0);
  }
  bar.append(selectInput(route, 'kind', [['', 'Everywhere'], ['dm', 'DMs'], ['group_dm', 'Group DMs'], ['guild', 'Servers']], null, 'Type of conversation'));
  const servers = [['', 'Any server'], ...tree.servers.filter(s => s.n_msgs > 0).map(s => [s.key, s.name])];
  bar.append(selectInput(route, 'guild', servers, null, 'Server'));
  // conversation picker (datalist)
  const dl = h('datalist#conv-list');
  const byLabel = new Map();
  for (const c of tree.byId.values()) {
    if (!c.n_msgs) continue;
    const label = `${channelTitle(c)} — ${channelWhere(c)}`;
    if (!byLabel.has(label)) { byLabel.set(label, c.id); dl.append(h('option', { value: label })); }
  }
  const cur = tree.byId.get(p.channel);
  const conv = h('input', { type: 'search', list: 'conv-list', placeholder: 'Any conversation', value: cur ? `${channelTitle(cur)} — ${channelWhere(cur)}` : (p.channel || ''), style: { width: '230px' }, title: 'Limit to one conversation' });
  conv.addEventListener('change', () => {
    const v = conv.value.trim();
    if (!v) return setParams(route, { channel: '', page: '' });
    const id = byLabel.get(v) || [...byLabel.entries()].find(([l]) => l.toLowerCase().startsWith(v.toLowerCase()))?.[1];
    if (id) setParams(route, { channel: id, page: '' }); else toast('No conversation matches “' + v + '”');
  });
  bar.append(conv, dl);
  bar.append(dateInputs(route));
  bar.append(selectInput(route, 'has_att', [['', 'Any attachments'], ['1', 'With attachments'], ['0', 'Without attachments']], null, 'Attachments'));
  if (sort) bar.append(selectInput(route, 'sort', [['', p.q ? 'Best match' : 'Newest first'], ['newest', 'Newest first'], ['oldest', 'Oldest first'], ...(p.q ? [['relevance', 'Best match']] : [])], null, 'Order'));
  const reset = resetButton(route, query ? ['q'] : []);
  if (reset) bar.append(reset);
  return bar;
}

// ---- your own names for people and group DMs (saved in data/names.json) ---------------
function renameButton(ch) {
  const isDm = ch.kind === 'dm' && /^\d+$/.test(ch.other_user || '');  // deleted accounts have no id: name the conversation
  const btn = h('button.btn.small.ghost', { title: isDm ? 'Give this person a name of your own (handy for “Unknown user”). It is saved only on this PC.' : 'Give this group DM a name of your own. It is saved only on this PC.' }, 'Rename');
  btn.addEventListener('click', async () => {
    const name = window.prompt(isDm ? 'Your name for this person (leave empty to remove it):' : 'Your name for this group DM (leave empty to remove it):', ch.named_by_you ? ch.display : '');
    if (name === null) return;
    try {
      await apiPost('names', isDm ? { kind: 'user', id: ch.other_user, name } : { kind: 'channel', id: ch.id, name });
      location.reload();
    } catch (err) { toast('Could not save the name: ' + err.message); }
  });
  return btn;
}

// ---- search operators with autocomplete (like Discord's own search box) -----------------
const OPS = [
  ['in:', 'a conversation or channel'], ['server:', 'a server'], ['has:', 'image, video, audio, file, link, mention, emoji'],
  ['mentions:', 'a person you mentioned'], ['before:', 'a date, e.g. 2024-05-01'], ['after:', 'a date'],
  ['during:', 'a year, month or day: 2024, 2024-05'], ['is:', 'dm, group or server'],
];
const SUGGEST_KEYS = new Set(['in', 'server', 'mentions', 'has', 'is']);

function searchAutocomplete(box, submit) {
  const list = h('div.ac-list', { hidden: true, role: 'listbox' });
  const wrap = h('div.ac-wrap', box, list);
  let items = [], sel = -1, token = null, seq = 0;
  const close = () => { list.hidden = true; items = []; sel = -1; };
  const mark = () => [...list.querySelectorAll('.ac-item')].forEach((el, i) => el.classList.toggle('on', i === sel));
  const show = (head, entries) => {
    items = entries; sel = entries.length ? 0 : -1;
    list.replaceChildren(head ? h('div.ac-head', head) : '', ...entries.map((e, i) => {
      const el = h('div.ac-item', { role: 'option' }, h('span.k', e.label), e.sub ? h('span.s', e.sub) : null);
      el.addEventListener("mousedown", ev => { ev.preventDefault(); choose(i); });
      return el;
    }));
    list.hidden = !entries.length; mark();
  };
  // the operator or value being typed just before the caret
  const current = () => {
    const before = box.value.slice(0, box.selectionStart ?? box.value.length);
    let m = before.match(/(^|\s)(\w+):"([^"]*)$/) || before.match(/(^|\s)(\w+):([^\s"]*)$/);
    if (m) return { kind: 'value', key: m[2].toLowerCase(), prefix: m[3], start: before.length - m[0].length + m[1].length, end: before.length };
    m = before.match(/(^|\s)([a-z]*)$/i);
    return { kind: 'key', prefix: m[2].toLowerCase(), start: before.length - m[2].length, end: before.length };
  };
  const choose = i => {
    const e = items[i]; if (!e || !token) return;
    const after = box.value.slice(token.end);
    box.value = box.value.slice(0, token.start) + e.insert + (e.insert.endsWith(':') ? '' : ' ') + after.replace(/^\S*/, '').replace(/^\s+/, '');
    const pos = token.start + e.insert.length + (e.insert.endsWith(':') ? 0 : 1);
    box.setSelectionRange(pos, pos); box.focus();
    close(); if (e.insert.endsWith(':')) update();
  };
  const update = debounce(async () => {
    token = current();
    const my = ++seq;
    if (token.kind === 'key') {
      const opts = OPS.filter(([k]) => token.prefix ? k.startsWith(token.prefix) : true);
      if (!opts.length || (token.prefix && opts.length === OPS.length)) return close();
      if (!token.prefix && box.value.trim() && !/\s$/.test(box.value)) return close();
      return show('Filters', opts.map(([k, d]) => ({ label: k, sub: d, insert: k })));
    }
    if (!SUGGEST_KEYS.has(token.key)) return close();
    try {
      const r = await api('messages/suggest', { key: token.key, prefix: token.prefix });
      if (my !== seq) return;
      show(token.key + ':', r.values.map(v => ({ label: v.value, sub: v.sub, insert: `${token.key}:${/\s/.test(v.value) ? `"${v.value}"` : v.value}` })));
    } catch { close(); }
  }, 120);
  box.addEventListener('input', update);
  box.addEventListener('focus', update);
  box.addEventListener('click', update);
  box.addEventListener('blur', () => setTimeout(close, 100));
  box.addEventListener('keydown', e => {
    if (!list.hidden && items.length) {
      if (e.key === 'ArrowDown') { sel = (sel + 1) % items.length; mark(); e.preventDefault(); return; }
      if (e.key === 'ArrowUp') { sel = (sel - 1 + items.length) % items.length; mark(); e.preventDefault(); return; }
      if (e.key === 'Tab' || (e.key === 'Enter' && sel >= 0 && token?.kind === 'value')) { choose(sel); e.preventDefault(); return; }
      if (e.key === 'Escape') { close(); e.preventDefault(); return; }
    }
    if (e.key === 'Enter') { close(); submit(); }
  });
  return wrap;
}

function scopeText(p, tree) {
  const parts = [];
  if (p.channel) { const c = tree.byId.get(p.channel); parts.push(c ? `${channelTitle(c)} (${channelWhere(c)})` : 'one conversation'); }
  if (p.guild) parts.push(tree.serverByKey.get(p.guild)?.name || 'one server');
  if (p.kind) parts.push({ dm: 'DMs', group_dm: 'group DMs', guild: 'servers' }[p.kind]);
  if (p.from || p.to) parts.push(`${p.from || '…'} → ${p.to || '…'}`);
  if (p.has_att === '1') parts.push('with attachments');
  if (p.has_att === '0') parts.push('without attachments');
  return parts.join(' · ');
}

// ============================================================================================
// search
// ============================================================================================
async function search(route, content) {
  const p = route.params;
  const tree = await getTree();
  setHead('Search', scopeText(p, tree) || 'All your messages');
  const bar = await filterBar(route, { query: true, sort: true });
  const results = h('div', spinner('Searching…'));
  content.replaceChildren(page(bar, results));
  if (!p.q && !FILTER_KEYS.some(k => p[k])) {
    results.replaceChildren(note(h('span.ops-help', 'Type words to search all your messages. Use quotes for an exact phrase, a trailing * for prefixes (game*), OR / NOT for logic. ',
      'Filters work like in Discord: ', h('code', 'in:general'), ' ', h('code', 'server:"My Server"'), ' ', h('code', 'has:image'), ' ', h('code', 'mentions:name'), ' ',
      h('code', 'before:2024-05-01'), ' ', h('code', 'during:2023'), ' ', h('code', 'is:dm'), '. Click the box to pick one.')));
    return;
  }
  const size = 50;
  const pageNo = Math.max(1, parseInt(p.page || '1', 10));
  const params = { ...pick(p, [...FILTER_KEYS, 'q', 'sort']), page: pageNo, size };
  let r;
  try { r = await api('messages/search', params); }
  catch (err) { results.replaceChildren(note(err.message + ' – try plain words, "a phrase", word* or a OR b.', true)); return; }
  const pages = Math.max(1, Math.ceil(r.total / size));
  const csv = h('a.btn.small.ghost', { href: apiUrl('messages/search', { ...pick(p, [...FILTER_KEYS, 'q', 'sort']), format: 'csv', filename: 'message-search' }), title: 'Download every matching message as CSV' }, 'CSV');
  const pager = () => h('div.table-foot',
    h('span', `${fmt.num(r.total)} message${r.total === 1 ? '' : 's'}` + (r.total ? ` · page ${pageNo} of ${fmt.num(pages)}` : '')),
    h('span.spacer'),
    pageNo > 1 ? h('a.btn.small', { href: href('messages', 'search', { ...p, page: pageNo - 1 }) }, '‹ Prev') : null,
    pageNo < pages ? h('a.btn.small', { href: href('messages', 'search', { ...p, page: pageNo + 1 }) }, 'Next ›') : null,
    csv);
  await resolveMentions(r.rows.map(x => x.content));
  const list = r.rows.map(x => {
    const textHtml = x.snippet ? esc(x.snippet).replace(/\x02/g, '<mark>').replace(/\x03/g, '</mark>') : renderMarkdown(x.content);
    const atts = x.attachments ? x.attachments.split(/\s+/).filter(Boolean) : [];
    const el = h('div.result', { title: 'Open in the conversation' },
      h('div.meta', h('b', x.channel), h('span', x.server), h('span', fmt.datetime(x.ts, x.tz))),
      h('div.text', { html: textHtml || '<span class="muted">(no text)</span>' }),
      atts.length ? h('div.atts', atts.map(attachmentEl)) : null);
    el.addEventListener('click', e => { if (!e.target.closest('a')) go('messages', 'browse', { channel: x.channel_id, around: x.id }); });
    return el;
  });
  const overTime = r.total > 1 && pageNo === 1 ? asyncSlot(() => searchOverTime(params)) : null;
  results.replaceChildren(r.notice ? note(r.notice, true) : '', overTime || '', pager(), h('div', { style: { marginTop: '10px' } }, list.length ? list : h('div.empty', 'No messages match.')), r.total > size ? pager() : null);
}

// "How often did I say X, and where?"
async function searchOverTime(params) {
  const base = pick(params, [...FILTER_KEYS, 'q']);
  let bucket = 'month';
  const d = await api('messages/search_timeline', { ...base, bucket });
  if (!d.by_channel.length) return null;
  const rows = d.by_channel.map(c => ({ label: c.name, sub: c.where, value: c.n, id: c.channel_id }));
  return h('div.grid.c2', { style: { marginBottom: '14px' } },
    timeCard({ title: 'Matches over time', desc: 'Click a bar to see those messages', payload: d.timeline, valueLabel: 'Matches',
      bucketTabs: ['day', 'week', 'month', 'year'], onBucket: b => { bucket = b; return api('messages/search_timeline', { ...base, bucket: b }).then(x => x.timeline); },
      onClick: x => { const r = periodDays(x.period, bucket); go('messages', 'search', { ...base, from: r.from, to: r.to }); } }),
    hbarCard({ title: 'Where you said it', desc: 'Click to search only there', rows, valueLabel: 'Matches',
      onClick: x => go('messages', 'search', { ...base, channel: x.id }),
      table: { columns: [{ key: 'label', label: 'Conversation' }, { key: 'sub', label: 'Where' }, { key: 'value', label: 'Matches', kind: 'num' }], rows } }));
}

function periodDays(period, bucket) {
  if (bucket === 'year') return { from: period + '-01-01', to: period + '-12-31' };
  if (bucket === 'month') { const [y, m] = period.split('-').map(Number); return { from: period + '-01', to: `${period}-${String(new Date(y, m, 0).getDate()).padStart(2, '0')}` }; }
  if (bucket === 'week') { const d = new Date(period + 'T00:00:00'); d.setDate(d.getDate() + 6); return { from: period, to: ymd(d) }; }
  return { from: period, to: period };
}

// ============================================================================================
// stats
// ============================================================================================
async function stats(route, content) {
  const p = route.params;
  const tree = await getTree();
  const f = pick(p, FILTER_KEYS);
  const bucket = p.bucket || 'month';
  setHead('Message stats', scopeText(p, tree) || 'All your messages');
  const bar = await filterBar(route);
  const s = await api('messages/summary', f);
  if (!s.n) { content.replaceChildren(page(bar, note('No messages match these filters.', true))); return; }
  const ls = s.longest_streak || {};
  const busiest = s.busiest_day;
  const t = tiles([
    { label: 'Messages', value: fmt.num(s.n), sub: `in ${fmt.num(s.channels)} conversation${s.channels === 1 ? '' : 's'}` },
    { label: 'Active days', value: fmt.num(s.active_days), sub: `${fmt.dec(s.per_active_day)} messages per active day` },
    { label: 'Average length', value: fmt.dec(s.avg_len) + ' chars', sub: `median ${fmt.num(s.median_len)} · ${fmt.compact(s.words)} words` },
    { label: 'Longest streak', value: `${fmt.num(ls.days)} day${ls.days === 1 ? '' : 's'}`, sub: ls.start ? `${fmt.day(ls.start)} – ${fmt.day(ls.end)}` : '' },
    { label: 'Current streak', value: `${fmt.num(s.current_streak)} day${s.current_streak === 1 ? '' : 's'}`, sub: 'ending today or yesterday' },
    { label: 'Busiest day', value: busiest ? fmt.num(busiest.n) : '–', sub: busiest ? fmt.day(busiest.d) : '' },
    { label: 'Attachments', value: fmt.num(s.atts), sub: `on ${fmt.num(s.with_att)} messages` },
    { label: 'Links posted', value: fmt.num(s.links), sub: `${fmt.num(s.empty)} messages had no text` },
    { label: 'First / last', value: fmt.date(s.first_ts), sub: 'to ' + fmt.date(s.last_ts) },
  ]);
  let curBucket = bucket;
  const tl = asyncSlot(async () => timeCard({
    title: 'Messages over time', desc: 'Click a bar to zoom into that period', payload: await api('messages/timeline', { ...f, bucket }),
    valueLabel: 'Messages', bucketTabs: ['day', 'week', 'month', 'year'], onBucket: b => { curBucket = b; return api('messages/timeline', { ...f, bucket: b }); },
    onClick: d => drillPeriod(route, d.period, curBucket),
  }));
  const years = [];
  for (let y = wall(s.first_ts).getFullYear(); y <= wall(s.last_ts).getFullYear(); y++) years.push(y);
  const calYear = Number(p.year) || years[years.length - 1];
  const cal = asyncSlot(async () => {
    const data = await api('messages/timeline', { ...f, bucket: 'day', from: `${calYear}-01-01`, to: `${calYear}-12-31` });
    const chart = new Calendar({ days: data.rows, year: calYear, label: 'Messages', title: 'Activity calendar',
      onClick: day => go('messages', 'search', { ...pick(p, FILTER_KEYS), from: day, to: day, sort: 'oldest' }) });
    const yearTabs = h('div.tabs', years.map(y => h('a.tab' + (y === calYear ? '.active' : ''), { href: href('messages', 'stats', { ...p, year: y }) }, String(y))));
    return h('div', { style: { marginTop: '14px' } }, chartCard({ title: `Activity calendar ${calYear}`, desc: 'One square per day – click a day to read everything you wrote that day', chart, table: data, tools: [yearTabs], filename: 'calendar-' + calYear }));
  });
  const lengths = asyncSlot(async () => {
    const r = await api('messages/lengths', f);
    const chart = new Columns({ data: r.rows.map(x => ({ period: x.bucket, label: x.bucket, value: x.n })), categories: true, valueLabel: 'Messages', height: 220,
      color: getComputedStyle(document.documentElement).getPropertyValue('--series-3').trim(), title: 'Message length' });
    return chartCard({ title: 'Message length', desc: 'How many characters your messages have', chart, table: r, filename: 'message-lengths' });
  });
  const hm = asyncSlot(async () => heatCard({ title: 'When you write', desc: 'Messages by weekday and hour, in the time zone you sent them from', payload: await api('messages/heatmap', f) }));
  const topCard = (by, title, desc, click) => asyncSlot(async () => {
    const r = await api('messages/top', { ...f, by, limit: 15 });
    if (!r.rows.length) return null;
    return hbarCard({ title, desc, valueLabel: 'Messages', rows: r.rows.map(x => ({ ...x, label: x.name, value: x.n, sub: `${x.where} · avg ${fmt.dec(x.avg_len)} chars · ${x.first} – ${x.last}` })),
      table: r, onClick: click });
  });
  const cards = [];
  if (!p.channel) {
    cards.push(topCard('channel', 'Top conversations', 'Click to open the chat', x => go('messages', 'browse', { channel: x.key })));
    if (!p.kind || p.kind === 'dm') cards.push(topCard('dm', 'Top DMs', 'Click to open the chat', x => go('messages', 'browse', { channel: x.key })));
    if (!p.guild && (!p.kind || p.kind === 'guild')) cards.push(topCard('server', 'Top servers', 'Click to see stats for that server', x => setParams(route, { guild: x.key, kind: '' })));
    if (!p.guild && (!p.kind || p.kind === 'group_dm')) cards.push(topCard('group_dm', 'Top group DMs', 'Click to open the chat', x => go('messages', 'browse', { channel: x.key })));
  }
  const words = asyncSlot(async () => {
    const r = await api('messages/words', { ...f, limit: 30 });
    return hbarCard({ title: 'Top words', desc: 'Uncensored. Only grammar fillers ("the", "and"…), links, mentions and code are left out', valueLabel: 'Uses', rows: r.rows.map(x => ({ label: x.word, value: x.n })), table: r,
      onClick: x => go('messages', 'search', { ...f, q: x.label }) });
  });
  const emoji = asyncSlot(async () => {
    const r = await api('messages/emoji', { ...f, limit: 30 });
    if (!r.rows.length) return card('Top emoji', null, h('div.muted', 'No emoji in these messages.'));
    return hbarCard({ title: 'Top emoji', desc: 'Unicode emoji and custom server emoji (:name:)', valueLabel: 'Uses', color: getComputedStyle(document.documentElement).getPropertyValue('--series-4').trim(),
      rows: r.rows.map(x => ({ label: x.emoji, value: x.n, sub: x.kind })), table: r });
  });
  const phrases = n => asyncSlot(async () => {
    const r = await api('messages/phrases', { ...f, words: n, limit: 25 });
    if (!r.rows.length) return card(`Top ${n}-word phrases`, null, h('div.muted', 'No phrase is used more than once here.'));
    return hbarCard({ title: `Top ${n}-word phrases`, desc: n === 2 ? 'Uncensored. Only phrases made purely of fillers ("of the") are left out' : 'Click a phrase to find it',
      valueLabel: 'Uses', rows: r.rows.map(x => ({ label: x.phrase, value: x.n })), table: r,
      onClick: x => go('messages', 'search', { ...f, q: '"' + x.label + '"' }) });
  });
  const links = asyncSlot(async () => {
    const r = await api('messages/links', { ...f, limit: 20 });
    if (!r.rows.length) return card('Websites you linked', null, h('div.muted', 'No links in these messages.'));
    return hbarCard({ title: 'Websites you linked', desc: 'Domains of links in your messages', valueLabel: 'Links', rows: r.rows.map(x => ({ label: x.domain, value: x.n, sub: `${x.first} – ${x.last}` })), table: r,
      onClick: x => go('messages', 'search', { ...f, q: '"' + x.label.split('.')[0] + '"' }) });
  });
  content.replaceChildren(page(bar, t,
    h('div.grid.c2', tl, hm),
    cal,
    cards.length ? h('div.grid.c2', { style: { marginTop: '14px' } }, ...cards) : null,
    h('div.grid.c2', { style: { marginTop: '14px' } }, words, emoji),
    h('div.grid.c2', { style: { marginTop: '14px' } }, phrases(2), phrases(3)),
    h('div.grid.c2', { style: { marginTop: '14px' } }, links, lengths)));
}

const ymd = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
function drillPeriod(route, period, bucket) {
  let from, to;
  if (/^\d{4}$/.test(period)) { from = period + '-01-01'; to = period + '-12-31'; }
  else if (/^\d{4}-\d{2}$/.test(period)) {
    const [y, m] = period.split('-').map(Number);
    from = period + '-01'; to = `${period}-${String(new Date(y, m, 0).getDate()).padStart(2, '0')}`;
  } else {
    from = period;
    if (bucket === 'week') { const d = new Date(period + 'T00:00:00'); d.setDate(d.getDate() + 6); to = ymd(d); }
    else {
      // a single day: open the conversation list for that day via search
      return go('messages', 'search', { ...pick(route.params, FILTER_KEYS), from: period, to: period, sort: 'oldest' });
    }
  }
  const nextBucket = /^\d{4}$/.test(period) ? 'month' : 'day';
  setParams(route, { from, to, bucket: nextBucket });
}

// ============================================================================================
// attachments explorer
// ============================================================================================
async function attachments(route, content) {
  const p = route.params;
  const tree = await getTree();
  setHead('Attachments', scopeText(p, tree) || 'Every file you uploaded');
  const bar = await filterBar(route);
  bar.querySelector('select[title="Attachments"]')?.remove();
  const size = 60;
  const pageNo = Math.max(1, parseInt(p.page || '1', 10));
  const q = { ...pick(p, ['channel', 'guild', 'kind', 'from', 'to']), type: p.type, q: p.file };
  const r = await api('messages/attachments', { ...q, page: pageNo, size });
  const fileBox = h('input', { type: 'search', placeholder: 'File name contains…', value: p.file || '', style: { width: '200px' } });
  fileBox.addEventListener('keydown', e => { if (e.key === 'Enter') setParams(route, { file: fileBox.value.trim(), page: '' }); });
  const typeTabs = tabs([{ label: `All (${fmt.num(r.all_total)})`, href: href('messages', 'attachments', { ...p, type: '', page: '' }), active: !p.type },
    ...r.counts.map(c => ({ label: `${c.type} (${fmt.num(c.n)})`, href: href('messages', 'attachments', { ...p, type: c.type, page: '' }), active: p.type === c.type }))]);
  const pages = Math.max(1, Math.ceil(r.total / size));
  const pager = () => h('div.table-foot', h('span', `${fmt.num(r.total)} file${r.total === 1 ? '' : 's'} · page ${pageNo} of ${fmt.num(pages)} · click a row to see its message`), h('span.spacer'),
    pageNo > 1 ? h('a.btn.small', { href: href('messages', 'attachments', { ...p, page: pageNo - 1 }) }, '‹ Prev') : null,
    pageNo < pages ? h('a.btn.small', { href: href('messages', 'attachments', { ...p, page: pageNo + 1 }) }, 'Next ›') : null,
    h('a.btn.small.ghost', { href: apiUrl('messages/attachments', { ...q, format: 'csv', filename: 'attachments' }), title: 'All matching files as CSV' }, 'CSV'));
  // one compact row per file: click the name to open it on Discord's CDN, the row to read the message it came with
  const list = r.rows.length ? h('div.table-wrap', h('table.data.att-table',
    h('thead', h('tr', h('th', 'File'), h('th', 'Type'), h('th', 'Conversation'), h('th', 'Where'), h('th', 'Sent'))),
    h('tbody', r.rows.map(x => {
      const tr = h('tr.clickable', h('td', attachmentEl(x.url, true)), h('td', x.type), h('td', x.channel), h('td', x.where), h('td.time', x.time));
      tr.addEventListener('click', e => { if (!e.target.closest('a')) go('messages', 'browse', { channel: x.channel_id, around: x.id }); });
      return tr;
    })))) : h('div.empty', 'No attachments match.');
  const exts = r.exts.map(x => ({ label: '.' + x.ext, value: x.n }));
  content.replaceChildren(page(bar,
    note('The data package does not contain your files, only links to them on Discord\'s servers. These links are signed for the data package and have no expiry date set, but a file that was deleted on Discord will not open. Nothing is downloaded unless you click a link.'),
    h('div.filters', typeTabs, h('span', { style: { flex: 1 } }), fileBox),
    h('div.grid.c2', { style: { gridTemplateColumns: 'minmax(0,2fr) minmax(0,1fr)', alignItems: 'start' } },
      h('div.card', pager(), list, r.total > size ? pager() : null),
      exts.length ? hbarCard({ title: 'File types', desc: 'Most common extensions in this selection', rows: exts, valueLabel: 'Files' }) : null)));
}

// ============================================================================================
// compare two periods
// ============================================================================================
async function compare(route, content) {
  const p = { ...route.params };
  const tree = await getTree();
  const last = wall(store.overview?.messages?.last_ts || Date.now()).getFullYear();
  if (!p.a_from && !p.b_from) {
    return go('messages', 'compare', { ...p, a_from: `${last - 1}-01-01`, a_to: `${last - 1}-12-31`, b_from: `${last}-01-01`, b_to: `${last}-12-31` }, true);
  }
  setHead('Compare periods', scopeText(pick(p, ['channel', 'guild', 'kind', 'has_att']), tree) || 'All your messages');
  const scope = pick(p, ['channel', 'guild', 'kind', 'has_att']);
  const range = (k, label) => {
    const from = h('input', { type: 'date', value: p[k + '_from'] || '' }), to = h('input', { type: 'date', value: p[k + '_to'] || '' });
    const apply = () => setParams(route, { [k + '_from']: from.value, [k + '_to']: to.value });
    from.addEventListener('change', apply); to.addEventListener('change', apply);
    return h('span.filter-group', h('b', label), from, h('span.muted', '–'), to);
  };
  const presets = h('select', { title: 'Quick pick' }, h('option', { value: '' }, 'Quick pick…'),
    ...[[1, 'Last year vs this year'], [2, 'Last month vs this month'], [3, 'First year vs last year']].map(([v, t]) => h('option', { value: v }, t)));
  presets.addEventListener('change', () => {
    const now = wall(store.overview.messages.last_ts);
    const y = now.getFullYear(), m = now.getMonth();
    const first = wall(store.overview.messages.first_ts).getFullYear();
    const mEnd = (yy, mm) => ymd(new Date(yy, mm + 1, 0));
    const set = {
      1: { a_from: `${y - 1}-01-01`, a_to: `${y - 1}-12-31`, b_from: `${y}-01-01`, b_to: `${y}-12-31` },
      2: { a_from: ymd(new Date(y, m - 1, 1)), a_to: mEnd(y, m - 1), b_from: ymd(new Date(y, m, 1)), b_to: mEnd(y, m) },
      3: { a_from: `${first}-01-01`, a_to: `${first}-12-31`, b_from: `${y}-01-01`, b_to: `${y}-12-31` },
    }[presets.value];
    if (set) setParams(route, set);
  });
  const bar = await filterBar({ ...route, params: { ...route.params } });
  bar.querySelectorAll('input[type=date]').forEach(i => i.closest('.filter-group')?.remove());
  const A = { ...scope, from: p.a_from, to: p.a_to }, B = { ...scope, from: p.b_from, to: p.b_to };
  const [sa, sb, ta, tb] = await Promise.all([api('messages/summary', A), api('messages/summary', B),
    api('messages/top', { ...A, by: 'channel', limit: 8 }), api('messages/top', { ...B, by: 'channel', limit: 8 })]);
  const days = (f, t) => f && t ? Math.round((new Date(t + 'T00:00:00') - new Date(f + 'T00:00:00')) / 86400000) + 1 : null;
  const da = days(p.a_from, p.a_to), db = days(p.b_from, p.b_to);
  const metrics = [
    ['Messages', sa.n, sb.n], ['Messages per day (whole period)', da ? sa.n / da : null, db ? sb.n / db : null],
    ['Active days', sa.active_days, sb.active_days], ['Messages per active day', sa.per_active_day, sb.per_active_day],
    ['Conversations', sa.channels, sb.channels], ['Average length (chars)', sa.avg_len, sb.avg_len], ['Median length (chars)', sa.median_len, sb.median_len],
    ['Words', sa.words, sb.words], ['Attachments', sa.atts, sb.atts], ['Links posted', sa.links, sb.links], ['Longest streak (days)', sa.longest_streak?.days, sb.longest_streak?.days],
  ];
  const rows = metrics.map(([m, a, b]) => ({ metric: m, a: a === null || a === undefined ? null : Math.round(a * 10) / 10, b: b === null || b === undefined ? null : Math.round(b * 10) / 10,
    change: a && b !== null && b !== undefined ? fmt.pct(((b - a) / a) * 100).replace(/^(?!-)/, '+') : '–' }));
  const tableEl = dataTable({ columns: [{ key: 'metric', label: 'Metric' }, { key: 'a', label: 'A', kind: 'num' },
    { key: 'b', label: 'B', kind: 'num' },
    { key: 'change', label: 'Change A → B', kind: 'num', render: v => (v === '–' ? v : h('span.nw', v.startsWith('-') ? '▼ ' : '▲ ', v)) }], rows },
    { search: false, filename: `compare ${p.a_from} to ${p.a_to} vs ${p.b_from} to ${p.b_to}` });
  const topCard = (t, label) => hbarCard({ title: `Top conversations · ${label}`, rows: t.rows.map(x => ({ label: x.name, value: x.n, key: x.key, sub: x.where })), valueLabel: 'Messages',
    onClick: x => go('messages', 'browse', { channel: x.key }), table: t });
  content.replaceChildren(page(
    h('div.filters', range('a', 'A'), range('b', 'B'), presets),
    bar,
    h('div.grid.c2', { style: { alignItems: 'start' } }, card('Side by side', `A = ${p.a_from} – ${p.a_to}  ·  B = ${p.b_from} – ${p.b_to}`, tableEl),
      h('div', { style: { display: 'grid', gap: '14px' } }, topCard(ta, 'A'), topCard(tb, 'B')))));
}

// ============================================================================================
export default {
  id: 'messages',
  label: 'Messages',
  sideTitle: 'Messages',
  sidebar,
  async render(route, { content }) {
    const sub = route.sub || (route.params.channel ? 'browse' : 'browse');
    if (sub === 'search') return search(route, content);
    if (sub === 'stats') return stats(route, content);
    if (sub === 'attachments') return attachments(route, content);
    if (sub === 'compare') return compare(route, content);
    if (route.params.channel) return reader(route, content);
    return browseIndex(route, content);
  },
};
