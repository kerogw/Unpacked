// Servers: every server in the package, with join info, messages and activity per server.
import { h, fmt, api, debounce, spinner, errorBox } from '../util.js';
import { page, tiles, setHead, card, note, href, go, avatar, mediaUrl, kv, info, helpAttrs } from '../ui.js';

// Readable values for the numeric settings in an owned server's export (Discord Developer Docs: Guild resource).
const GUILD_VALUES = {
  verification_level: ['0 · none', '1 · low: verified e-mail', '2 · medium: on Discord 5+ minutes', '3 · high: member 10+ minutes', '4 · highest: verified phone'],
  explicit_content_filter: ['0 · off', '1 · members without roles', '2 · all members'],
  mfa_level: ['0 · not required', '1 · moderators need two-factor'],
  default_message_notifications: ['0 · all messages', '1 · only @mentions'],
};
// Discord channel type names as people know them
const CHANNEL_TYPES = { GUILD_TEXT: 'Text', GUILD_VOICE: 'Voice', GUILD_CATEGORY: 'Category', GUILD_NEWS: 'Announcement', GUILD_ANNOUNCEMENT: 'Announcement',
  GUILD_STAGE_VOICE: 'Stage', GUILD_FORUM: 'Forum', GUILD_MEDIA: 'Media', PUBLIC_THREAD: 'Thread', PRIVATE_THREAD: 'Private thread',
  ANNOUNCEMENT_THREAD: 'Announcement thread', GUILD_NEWS_THREAD: 'Announcement thread', GUILD_DIRECTORY: 'Directory', DM: 'Direct message', GROUP_DM: 'Group DM' };
const guildValue = (k, v) => (v === null || v === undefined ? '' : GUILD_VALUES[k] && GUILD_VALUES[k][v] !== undefined ? GUILD_VALUES[k][v] : typeof v === 'object' ? JSON.stringify(v) : v);
import { timeCard, hbarCard } from '../charts.js';
import { dataTable } from '../table.js';

let listPromise = null;
const getList = () => (listPromise ||= api('servers').catch(e => { listPromise = null; throw e; }));

function sidebar(el) {
  const search = h('input.side-search', { type: 'search', placeholder: 'Find a server…' });
  const all = h('a.nav-item', { href: href('servers') }, h('span.glyph', '☰'), h('span.label', 'All servers'));
  const list = h('div', spinner());
  el.append(search, all, list);
  let data = null, route = null;
  const items = new Map();
  function draw() {
    items.clear();
    const t = search.value.trim().toLowerCase();
    const rows = data.rows.filter(r => !t || (r.name || '').toLowerCase().includes(t));
    const groups = [['Owner', 'Servers you own', 'server.owner'], ['Member', 'Current servers', null], ['Left / no longer visible', 'Former servers', 'server.former']];
    const out = [];
    for (const [status, title, gloss] of groups) {
      const g = rows.filter(r => r.status === status);
      if (!g.length) continue;
      out.push(h('div.nav-sec', title, gloss ? info(gloss) : null, h('span.count', fmt.num(g.length))));
      for (const r of g) {
        const a = h('a.nav-item', { href: href('servers', 'detail', { key: r.key }), title: `${r.name} · ${fmt.num(r.messages)} messages` },
          avatar(r.name, r.icon), h('span.label', r.name), r.messages ? h('span.badge', fmt.compact(r.messages)) : null);
        items.set(r.key, a);
        out.push(a);
      }
    }
    list.replaceChildren(...out);
    mark();
  }
  function mark() {
    if (!route) return;
    all.classList.toggle('active', !route.sub);
    for (const [k, a] of items) a.classList.toggle('active', route.sub === 'detail' && route.params.key === k);
  }
  getList().then(d => { data = d; draw(); }).catch(err => list.replaceChildren(errorBox(err)));
  search.addEventListener('input', debounce(() => data && draw(), 150));
  return { update(r) { route = r; mark(); } };
}

async function index(content) {
  const d = await getList();
  const rows = d.rows;
  setHead('Servers', `${fmt.num(rows.length)} servers in your package`);
  if (!rows.length) { content.replaceChildren(page(note('This package has no servers (the Servers folder is missing and no server channels were found in Messages).', true))); return; }
  const cur = rows.filter(r => r.status !== 'Left / no longer visible');
  const top = [...rows].filter(r => r.messages).sort((a, b) => b.messages - a.messages).slice(0, 15)
    .map(r => ({ label: r.name, value: r.messages, key: r.key, sub: `${r.status}${r.joined ? ' · joined ' + r.joined : ''}` }));
  const voice = [...rows].filter(r => r.voice_hours).sort((a, b) => b.voice_hours - a.voice_hours).slice(0, 15)
    .map(r => ({ label: r.name, value: r.voice_hours, key: r.key }));
  content.replaceChildren(page(
    tiles([
      { label: 'Current servers', value: fmt.num(cur.length), sub: `${fmt.num(rows.filter(r => r.status === 'Owner').length)} you own` },
      { label: 'Former servers', info: 'server.former', value: fmt.num(rows.length - cur.length), sub: 'only the name is kept' },
      { label: 'Servers you posted in', value: fmt.num(rows.filter(r => r.messages).length) },
      { label: 'Join dates known', value: fmt.num(rows.filter(r => r.joined).length), sub: 'from the activity logs' },
      { label: 'Times you left a server', value: fmt.num(rows.filter(r => r.left).length) },
    ]),
    note(d.note),
    h('div.grid.c2',
      hbarCard({ title: 'Messages sent per server', desc: 'Click a server for details', rows: top, valueLabel: 'Messages', onClick: r => go('servers', 'detail', { key: r.key }) }),
      voice.length ? hbarCard({ title: 'Voice hours per server', rows: voice, valueLabel: 'Hours', format: fmt.dec, onClick: r => go('servers', 'detail', { key: r.key }) })
        : card('Voice hours per server', null, h('div.muted', 'No voice sessions with a duration were recorded.'))),
    h('div', { style: { height: '14px' } }),
    card('All servers', 'Click a row for details', dataTable(d, { filename: 'servers', pageSize: 50, onRow: r => go('servers', 'detail', { key: r.key }) }))));
}

async function detail(route, content) {
  const key = route.params.key;
  const [d, list] = await Promise.all([api('servers/detail', { key }), getList()]);
  const s = d.server;
  const row = list.rows.find(r => r.key === key) || {};
  setHead(s.name, row.status || (s.current ? 'Member' : 'Former server'));
  const head = h('div.card', h('div.profile',
    s.icon ? h('img.avatar', { src: mediaUrl(s.icon), alt: '' }) : avatar(s.name, null, 'nav-avatar'),
    h('div.names', { style: { minWidth: 0 } }, h('b', s.name),
      h('div.muted', [row.status, s.id ? 'id ' + s.id : 'no id kept (former server)'].filter(Boolean).join(' · ')),
      h('div.chips', { style: { marginTop: '8px' } },
        h('a.chip', { href: href('messages', 'stats', { guild: key }) }, 'Message stats'),
        h('a.chip', { href: href('messages', 'search', { guild: key }) }, 'Search messages'),
        s.id ? h('a.chip', { href: href('activity', 'events', { guild: s.id }) }, 'Activity events') : null))));
  if (head.querySelector('.nav-avatar')) Object.assign(head.querySelector('.nav-avatar').style, { width: '88px', height: '88px', fontSize: '28px' });
  const details = Object.entries(s.info || {}).map(([k, v]) => [[k.replace(/_/g, ' '), info('guild.' + k)], guildValue(k, v)]);
  const parts = [
    head, h('div', { style: { height: '14px' } }),
    tiles([
      { label: 'Messages you sent', value: fmt.num(row.messages), sub: row.first_message ? `${row.first_message} – ${row.last_message}` : '' },
      { label: 'Channels posted in', value: fmt.num(row.channels) },
      { label: 'Joined', value: row.joined || 'unknown', sub: row.join_method || row.join_source || '' },
      { label: 'Left', value: row.left || '–' },
      { label: 'Voice time', value: fmt.dec(row.voice_hours) + ' h' },
      { label: 'Activity events', value: fmt.num(row.events), sub: row.first_activity ? 'since ' + row.first_activity : '' },
    ]),
  ];
  const grid = [];
  if (d.timeline.rows.length) grid.push(timeCard({ title: 'Your messages per month', payload: d.timeline, valueLabel: 'Messages', onClick: p => {
    const [y, m] = p.period.split('-').map(Number);
    go('messages', 'stats', { guild: key, from: p.period + '-01', to: `${p.period}-${String(new Date(y, m, 0).getDate()).padStart(2, '0')}`, bucket: 'day' });
  } }));
  d.channels.rows.forEach(r => { r.type = CHANNEL_TYPES[r.type] || r.type; });
  if (d.channels.rows.length) grid.push(card('Channels you posted in', 'Click to open the chat', dataTable(d.channels, { filename: 'server-channels', pageSize: 15, onRow: r => go('messages', 'browse', { channel: String(r.id) }) })));
  if (grid.length) parts.push(h('div.grid.c2', ...grid));
  if (!grid.length) parts.push(note('You have no messages in this server in the package.'));
  parts.push(h('div', { style: { height: '14px' } }));
  parts.push(card('Join & leave history', 'From the activity logs', dataTable(d.history, { filename: 'server-history', search: false, emptyText: 'No join or leave events for this server.' })));
  if (details.length || (s.features || []).length || s.roles) {
    parts.push(h('div', { style: { height: '14px' } }));
    parts.push(card('Server details', 'Only exported for servers you own', kv([...details, ['roles', s.roles || ''], ['audit log entries', s.audit_log || ''], ['webhooks', s.webhooks || '']]),
      (s.features || []).length ? h('div', { style: { marginTop: '10px' } }, h('div.small.muted', 'Features', info('guild.features')),
        h('div.chips', { style: { marginTop: '4px' } }, s.features.map(f => h('span.chip', f.toLowerCase().replace(/_/g, ' '))))) : null));
  }
  if (d.export_channels.rows.length) { parts.push(h('div', { style: { height: '14px' } })); parts.push(card('Channels in the server export', null, dataTable(d.export_channels, { filename: 'server-export-channels' }))); }
  if (d.emoji.length) {
    parts.push(h('div', { style: { height: '14px' } }));
    parts.push(card('Server emoji', `${d.emoji.length} custom emoji`, h('div.emoji-grid', d.emoji.map(e => h('figure', { title: ':' + e.name + ':' },
      e.image ? h('img', { src: mediaUrl(e.image), alt: e.name, loading: 'lazy' }) : h('div', { style: { height: '40px' } }), ':' + e.name + ':')))));
  }
  content.replaceChildren(page(...parts));
}

export default {
  id: 'servers',
  label: 'Servers',
  sideTitle: 'Servers',
  sidebar,
  async render(route, { content }) {
    if (route.sub === 'detail' && route.params.key) return detail(route, content);
    return index(content);
  },
};
