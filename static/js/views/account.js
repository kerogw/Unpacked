// Account: profile, relationships, playtime, billing & other exports, settings and raw files.
import { h, fmt, api, jsonView, spinner, errorBox } from '../util.js';
import { page, tiles, setHead, card, note, href, go, mediaUrl, kv, openDrawer, tabs, info, helpAttrs } from '../ui.js';
import { hbarCard } from '../charts.js';
import { dataTable } from '../table.js';

const SUBS = [['', 'Profile', '◎'], ['relationships', 'Friends & blocked', '☺'], ['playtime', 'Playtime', '🎮'], ['billing', 'Billing & records', '¤'],
  ['settings', 'Settings', '⚙'], ['files', 'Raw files', '{}']];
const REL = { FRIEND: 'Friends', BLOCKED: 'Blocked', PENDING_INCOMING: 'Incoming requests', PENDING_OUTGOING: 'Outgoing requests', NONE: 'Other / implicit' };

const STATUS = { online: 'Online', idle: 'Idle', dnd: 'Do not disturb', invisible: 'Invisible', offline: 'Offline' };

let accPromise = null;
const getAccount = () => (accPromise ||= api('account').catch(e => { accPromise = null; throw e; }));

function sidebar(el) {
  const links = SUBS.map(([sub, label, glyph]) => h('a.nav-item', { href: href('account', sub), dataset: { sub } }, h('span.glyph', glyph), h('span.label', label)));
  el.append(h('div.nav-sec', 'Account'), ...links);
  const exp = h('div');
  el.append(exp);
  getAccount().then(a => {
    if (!a.exports.length) return;
    exp.append(h('div.nav-sec', 'Records'));
    for (const e of a.exports) {
      exp.append(h('a.nav-item', { href: href('account', 'billing', { path: e.path }), dataset: { path: e.path }, title: e.description || e.section },
        h('span.glyph', '·'), h('span.label', e.section), h('span.badge', fmt.num(e.record_count))));
    }
  }).catch(() => {});
  return {
    update(r) {
      links.forEach(a => a.classList.toggle('active', a.dataset.sub === (r.sub || '') && !(r.sub === 'billing' && r.params.path)));
      exp.querySelectorAll('[data-path]').forEach(a => a.classList.toggle('active', r.sub === 'billing' && r.params.path === a.dataset.path));
    },
  };
}

async function profile(content) {
  const a = await getAccount();
  const p = a.profile;
  setHead('Profile', 'Account/user.json');
  if (!p.id) { content.replaceChildren(page(note('This package has no Account/user.json.', true))); return; }
  const name = p.global_name || p.username;
  const rel = a.relationship_counts || {};
  content.replaceChildren(page(
    h('div.card', h('div.profile',
      a.avatars[0] ? h('img.avatar', { src: mediaUrl(a.avatars[0]), alt: '' }) : null,
      h('div.names', h('b', name), h('div.muted', '@' + p.username, info('display_name'), p.legacy_username ? [' · formerly ' + p.legacy_username, info('legacy_username')] : null),
        h('div.chips', { style: { marginTop: '8px' } },
          p.premium_until ? h('span.chip.ok', helpAttrs('nitro'), 'Nitro until ' + fmt.date(Date.parse(p.premium_until))) : null,
          ...(p.profile_badges || []).map(b => h('span.chip', helpAttrs('flag.' + b.flag), b.label)))))),
    h('div', { style: { height: '14px' } }),
    tiles([
      { label: 'Account created', value: fmt.date(p.created_ms), sub: fmt.age(p.created_ms) + ' ago' },
      ...Object.entries(rel).map(([k, v]) => ({ label: REL[k] || k, info: 'rel.' + k, value: fmt.num(v) })),
      { label: 'Notes on users', info: 'notes', value: fmt.num(a.notes) },
      { label: 'Per-server settings', info: 'guild_settings', value: fmt.num(a.guild_settings) },
      p.orbs !== null && p.orbs !== undefined ? { label: 'Orbs balance', info: 'orbs', value: fmt.num(p.orbs) } : null,
    ]),
    h('div.grid.c2', { style: { alignItems: 'start' } },
      card('Details', null, kv([
        [['User id', info('user_id')], h('code', p.id)], [['Nitro since', info('nitro')], p.premium_started_at ? fmt.date(Date.parse(p.premium_started_at)) : ''],
        [['Boosting since', info('boost')], p.boosting_started_at ? fmt.date(Date.parse(p.boosting_started_at)) : ''], [['Status', info('status')], STATUS[p.status] || p.status], ['Theme', p.theme ? p.theme[0].toUpperCase() + p.theme.slice(1).toLowerCase() : ''],
        [['Developer mode', info('devmode')], p.developer_mode === undefined ? '' : (p.developer_mode ? 'on' : 'off')], ['Language', p.locale],
        [['Badges', info('badges_owned')], (a.badges || []).map(b => `type ${b.type} (${b.obtained})`).join(', ')],
      ]), h('div.small.muted', { style: { marginTop: '10px' } }, 'This page is safe to screenshot: e-mail, phone, two-factor setup, time zone and other security or personal values are only on ', h('a', { href: href('activity', 'privacy') }, 'What Discord knows'), ' (blurred until clicked).')),
      card('Avatars', `${a.avatars.length} image${a.avatars.length === 1 ? '' : 's'} in Account/`, h('div.avatars', a.avatars.map(x => h('img', { src: mediaUrl(x), alt: '', title: x, loading: 'lazy' }))))),
    h('div', { style: { height: '14px' } }),
    card(['Terms you agreed to', info('agreements')], 'Account/user.json › agreements_history', dataTable(a.agreements, { filename: 'agreements', search: false, emptyText: 'No agreements recorded.' }))));
}

async function relationships(route, content) {
  const a = await getAccount();
  const type = route.params.type || '';
  setHead('Friends & blocked', 'Relationships in Account/user.json');
  const r = await api('account/relationships', { type });
  const rc = a.relationship_counts || {};
  const t = tabs([{ label: `All (${fmt.num(Object.values(rc).reduce((x, y) => x + y, 0))})`, href: href('account', 'relationships'), active: !type },
    ...Object.entries(rc).map(([k, v]) => ({ label: `${REL[k] || k} (${fmt.num(v)})`, href: href('account', 'relationships', { type: k }), active: type === k, gloss: 'rel.' + k }))]);
  r.rows.forEach(x => { x.type = REL[x.type] || x.type; });
  const withDm = r.rows.filter(x => x.dm_messages).slice(0, 15).map(x => ({ label: x.name || x.username, value: x.dm_messages, channel: x.dm_channel, sub: x.type }));
  content.replaceChildren(page(
    h('div.filters', t),
    withDm.length ? hbarCard({ title: 'Who you message most', desc: 'Your messages in each DM (click to open the chat)', rows: withDm, valueLabel: 'Messages', onClick: x => go('messages', 'browse', { channel: x.channel }) }) : null,
    h('div', { style: { height: '14px' } }),
    card('People', 'Click a row with DM messages to open the chat', dataTable(r, { filename: 'relationships', pageSize: 50, emptyText: 'Nobody in this list.',
      onRow: x => x.dm_channel && go('messages', 'browse', { channel: x.dm_channel }) }))));
}

async function playtime(content) {
  setHead('Playtime', 'Lifetime game statistics stored on your account');
  const p = await api('account/playtime');
  if (!p.rows.length) { content.replaceChildren(page(note('No game statistics in Account/user.json.', true))); return; }
  const total = p.rows.reduce((n, r) => n + r.hours, 0);
  content.replaceChildren(page(
    tiles([{ label: 'Games', value: fmt.num(p.rows.length) }, { label: 'Hours in total', info: 'games.lifetime', value: fmt.num(Math.round(total)) },
      { label: 'Most played', value: p.rows[0].game, sub: fmt.dec(p.rows[0].hours) + ' h' }]),
    h('div.grid.c2', { style: { alignItems: 'start' } },
      hbarCard({ title: 'Most played', desc: 'Hours from user_activity_application_statistics', rows: p.rows.slice(0, 20).map(r => ({ label: r.game, value: r.hours, sub: `${r.first} – ${r.last}` })), valueLabel: 'Hours', format: fmt.dec, table: p }),
      card('All games', 'More detail per game under Activity › Games', dataTable(p, { filename: 'playtime', pageSize: 20 })))));
}

async function billing(route, content) {
  const a = await getAccount();
  if (route.params.path) {
    const t = await api('account/export', { path: route.params.path });
    setHead(t.section, `${t.schema_name} · ${route.params.path}`);
    const help = (t.column_help || []).filter(c => c.description);
    content.replaceChildren(page(
      t.description ? note(t.description) : null,
      h('div.card', dataTable(t, { filename: t.section, pageSize: 50, emptyText: 'No records in this file.',
        tips: { status: 'billing.status', ...(/entitlement/i.test(t.section) ? { [t.columns[0]?.key]: 'billing.entitlement' } : {}) } })),
      help.length ? h('div', { style: { height: '14px' } }) : null,
      help.length ? card('What the columns mean', 'From the file\'s own schema', kv(help.map(c => [c.name, c.description]))) : null));
    return;
  }
  setHead('Billing & records', 'Account/user_data_exports');
  if (!a.exports.length) { content.replaceChildren(page(note('This package has no billing or other record exports.', true))); return; }
  content.replaceChildren(page(
    note('These files are Discord\'s own record exports (payments, entitlements, data requests…). Card numbers and addresses are blurred – click to reveal.'),
    asyncSlotSpend(a),
    h('div.card', dataTable({ columns: [{ key: 'section', label: 'Record' }, { key: 'schema_name', label: 'Group', kind: 'code' }, { key: 'description', label: 'What it is' }, { key: 'record_count', label: 'Records', kind: 'num' }],
      rows: a.exports }, { filename: 'record-exports', search: false, onRow: r => go('account', 'billing', { path: r.path }) }))));
}

function asyncSlotSpend(a) {
  const pay = a.exports.find(e => /payments?$/i.test(e.section) && e.record_count);
  if (!pay) return null;
  const slot = h('div', { style: { marginBottom: '14px' } });
  api('account/export', { path: pay.path }).then(t => {
    const amountKey = t.columns.find(c => /^amount$/i.test(c.key))?.key || t.columns.find(c => /amount/i.test(c.key) && !/refund|tax/i.test(c.key))?.key;
    const curKey = t.columns.find(c => /currency/i.test(c.key))?.key;
    const statusKey = t.columns.find(c => /^status$/i.test(c.key))?.key;
    const refundKey = t.columns.find(c => /^amount_refunded$/i.test(c.key))?.key;
    if (!amountKey) return;
    const sums = {};
    const counts = {};
    for (const r of t.rows) {
      if (statusKey && r[statusKey] && !/completed/i.test(String(r[statusKey]))) continue;
      const cur = (curKey && r[curKey]) || '?';
      sums[cur] = (sums[cur] || 0) + (Number(r[amountKey]) || 0) - (refundKey ? Number(r[refundKey]) || 0 : 0);
      counts[cur] = (counts[cur] || 0) + 1;
    }
    const items = Object.entries(sums).map(([cur, v]) => ({ label: `Spent (${String(cur).toUpperCase()})`, info: 'billing.spent', value: new Intl.NumberFormat(undefined, { style: 'currency', currency: /^[a-z]{3}$/i.test(cur) ? cur.toUpperCase() : 'XXX' }).format(v / 100), sub: `${counts[cur]} payment${counts[cur] === 1 ? '' : 's'} · refunds deducted` }));
    if (items.length) slot.append(tiles(items));
  }).catch(() => {});
  return slot;
}

async function settings(content) {
  const a = await getAccount();
  setHead('Settings', 'Client settings synced to your account');
  content.replaceChildren(page(note('Raw settings as stored by Discord (Account/user.json › settings). Most are UI preferences.'), h('div.card', jsonView(a.settings || {}))));
}

async function files(content) {
  setHead('Raw files', 'Text and JSON documents kept from the package');
  const docs = await api('docs');
  const open = async d => {
    const body = h('div', spinner());
    openDrawer(d.path, body);
    try {
      const doc = await api('doc', { path: d.path });
      body.replaceChildren(doc.kind === 'json' ? jsonView(doc.content) : h('pre.json', doc.content));
    } catch (err) { body.replaceChildren(errorBox(err)); }
  };
  content.replaceChildren(page(
    note('Large files (messages, activity logs) are not listed here – they are in the Messages and Activity sections. Click a file to view it.'),
    h('div.card', dataTable({ columns: [{ key: 'path', label: 'File', kind: 'code' }, { key: 'kind', label: 'Type' }, { key: 'size', label: 'Characters', kind: 'num' }], rows: docs },
      { filename: 'raw-files', search: false, onRow: open }))));
}

export default {
  id: 'account',
  label: 'Account',
  sideTitle: 'Account',
  sidebar,
  async render(route, { content }) {
    switch (route.sub) {
      case 'relationships': return relationships(route, content);
      case 'playtime': return playtime(content);
      case 'billing': return billing(route, content);
      case 'settings': return settings(content);
      case 'files': return files(content);
      default: return profile(content);
    }
  },
};
