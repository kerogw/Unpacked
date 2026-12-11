// Overview: who you are, how much is in the package, and what could not be parsed.
import { h, fmt, api, store } from '../util.js';
import { page, tiles, setHead, card, sectionTitle, note, mediaUrl, href, go, kv, asyncSlot, info, helpAttrs } from '../ui.js';
import { timeCard, hbarCard } from '../charts.js';
import { dataTable } from '../table.js';

const KIND = { dm: 'Direct message', group_dm: 'Group DM', guild: 'Server channel' };
const SRC_GLOSS = { Analytics: 'src.analytics', Modelling: 'src.modelling', Reporting: 'src.reporting', 'Trust & Safety': 'src.tns' };

function lastDay(month) { const [y, m] = month.split('-').map(Number); return new Date(y, m, 0).getDate(); }

export default {
  id: 'overview',
  label: 'Overview',
  sideTitle: 'Overview',
  sidebar(el) {
    const items = [['', 'Summary', '◎'], ['report', 'Parsing report', '✓']];
    el.append(h('div.nav-sec', 'This package'));
    const links = items.map(([sub, label, glyph]) => h('a.nav-item', { href: href('overview', sub), dataset: { sub } }, h('span.glyph', glyph), h('span.label', label)));
    el.append(...links);
    const m = store.meta;
    el.append(h('div.nav-sec', 'Ingest'), h('div.small.muted', { style: { padding: '0 8px' } },
      h('div', m.package_name || ''), h('div', 'Imported ' + fmt.datetime(m.ingested_at)),
      h('div', `${fmt.num(m.messages)} messages · ${fmt.num(m.events)} event lines`),
      h('div', tzText(m.tz), ' ', info(m.tz?.mode === 'sender' ? 'time.sender' : 'time.pc'))));
    return { update(r) { links.forEach(a => a.classList.toggle('active', a.dataset.sub === (r.sub || ''))); } };
  },
  async render(route, { content }) {
    if (route.sub === 'report') return report(content);
    const o = store.overview = await api('overview');
    const u = o.user, m = o.messages || {}, ch = o.channels || {}, sv = o.servers || {}, ac = o.activity || {};
    setHead('Overview', store.meta.package_name || '');
    const name = u.global_name || u.username || 'You';
    const chips = [];
    if (u.premium_until) chips.push(h('span.chip.ok', helpAttrs('nitro'), 'Nitro until ' + fmt.date(Date.parse(u.premium_until))));
    for (const b of u.badges || []) chips.push(h('span.chip', helpAttrs('flag.' + b.flag), b.label));
    const profile = h('div.card', h('div.profile',
      u.avatar ? h('img.avatar', { src: mediaUrl(u.avatar), alt: '' }) : h('div.avatar.nav-avatar', { style: { width: '88px', height: '88px', fontSize: '28px' } }, name[0]),
      h('div.names', { style: { minWidth: 0 } }, h('b', name),
        h('div.muted', '@' + (u.username || '?'), info('display_name'), u.legacy_username ? [` · formerly ${u.legacy_username}`, info('legacy_username')] : null),
        h('div', { style: { marginTop: '6px' } }, `Account created ${fmt.date(u.created_ms)} · `, h('strong', fmt.age(u.created_ms)), ' old'),
        chips.length ? h('div.chips', { style: { marginTop: '8px' } }, chips) : null)));

    const t1 = tiles([
      { label: 'Messages you sent', value: fmt.num(m.n), sub: `${fmt.num(m.atts)} attachments` },
      { label: 'Direct messages', info: 'dm', value: fmt.num(ch.dms), sub: 'conversations with messages' },
      { label: 'Group DMs', info: 'group_dm', value: fmt.num(ch.groups), sub: 'with messages' },
      { label: 'Servers', info: 'server.former', value: fmt.num((sv.current || 0) + (sv.former || 0)), sub: `${fmt.num(sv.current)} current · ${fmt.num(sv.former)} former` },
      { label: 'Server channels', value: fmt.num(ch.guild_channels), sub: `in ${fmt.num(sv.with_messages)} servers` },
      { label: 'First message', value: fmt.date(m.first_ts), sub: fmt.age(m.first_ts) + ' ago' },
      { label: 'Last message', value: fmt.date(m.last_ts), sub: fmt.datetime(m.last_ts) },
      { label: 'Average length', value: fmt.dec(m.avg_len) + ' chars', sub: fmt.compact(m.chars) + ' characters in total' },
      { label: 'Activity events', info: 'act.unique', value: fmt.compact(ac.unique_events), sub: 'unique, across folders' },
      { label: 'IP addresses seen', info: 'dim.ip', value: fmt.num(ac.ips), sub: `${fmt.num(ac.cities)} cities · ${fmt.num(ac.devices)} devices` },
    ]);

    const tl = timeCard({
      title: 'Messages per month', desc: 'Click a month to open its stats', payload: { rows: o.timeline, bucket: 'month', columns: [{ key: 'period', label: 'Month' }, { key: 'value', label: 'Messages', kind: 'num' }] },
      valueLabel: 'Messages', onClick: d => go('messages', 'stats', { from: d.period + '-01', to: `${d.period}-${lastDay(d.period)}`, bucket: 'day' }),
    });

    const topRows = (o.top_channels || []).map(c => ({ label: c.kind === 'guild' ? '#' + c.display : c.display, value: c.n_msgs, id: c.id,
      sub: c.kind === 'guild' ? c.guild_name : KIND[c.kind], title: c.kind === 'guild' ? `#${c.display} (${c.guild_name})` : c.display }));
    const top = hbarCard({ title: 'Top conversations', desc: 'Click to open the chat', rows: topRows, valueLabel: 'Messages',
      onClick: r => go('messages', 'browse', { channel: r.id }),
      table: { columns: [{ key: 'label', label: 'Conversation' }, { key: 'sub', label: 'Where' }, { key: 'value', label: 'Messages', kind: 'num' }], rows: topRows } });

    const sizeRows = (o.sizes || []).map(s => ({ label: s.folder + '/', value: s.size, files: s.files, packed: s.packed, title: s.folder,
      sub: `${fmt.num(s.files)} files · ${fmt.bytes(s.packed)} compressed` }));
    const sizes = hbarCard({ title: 'Package size by folder', desc: 'Uncompressed size inside the ZIP', rows: sizeRows, valueLabel: 'Size', format: fmt.bytes,
      table: { columns: [{ key: 'title', label: 'Folder' }, { key: 'files', label: 'Files', kind: 'num' }, { key: 'value', label: 'Bytes', kind: 'num' }, { key: 'packed', label: 'Compressed bytes', kind: 'num' }], rows: sizeRows } });

    const srcs = (ac.sources || []).map(s => h('span.chip' + (s.present ? '.ok' : '.missing'), helpAttrs(SRC_GLOSS[s.label], s.present ? `${fmt.num(s.events)} events · ${fmt.bytes(s.bytes)}` : 'Not in this package (opted out or not requested).'),
      s.label + (s.present ? ` · ${fmt.compact(s.events)}` : ' · not included')));
    const rel = o.relationships || {};
    const relLabels = { FRIEND: 'Friends', BLOCKED: 'Blocked', PENDING_INCOMING: 'Incoming requests', PENDING_OUTGOING: 'Outgoing requests', NONE: 'Other' };
    const extra = card('Also in the package', null,
      h('div.small.muted', 'Activity folders', info('folder.Activity')), h('div.chips', { style: { margin: '4px 0 12px' } }, srcs),
      h('div.small.muted', 'Relationships'), h('div.chips', { style: { margin: '4px 0 12px' } },
        Object.entries(rel).map(([k, v]) => h('a.chip', { href: href('account', 'relationships', { type: k }), ...helpAttrs('rel.' + k) }, `${relLabels[k] || k}: ${fmt.num(v)}`))),
      h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap' } },
        h('a.btn.small', { href: href('activity', 'privacy') }, 'What Discord knows about you'),
        h('a.btn.small', { href: href('ads') }, 'Ad targeting'),
        h('a.btn.small', { href: href('overview', 'report') }, 'Parsing report')));

    const noPersonal = (store.meta?.missing_logs || []).includes('modelling');
    content.replaceChildren(page(
      noPersonal ? h('div.note', 'Your package has no personalisation logs, which is why Discord\'s own Checkpoint recap may have shown you nothing. ',
        'Your messages are all here: ', h('a', { href: href('recap') }, 'see your year in review'), '.') : null,
      h('div.grid.c2', { style: { marginBottom: '14px', alignItems: 'start' } }, profile, extra),
      t1,
      asyncSlot(insights),
      asyncSlot(habits),
      h('div.grid.c2', tl, top),
      h('div.grid.c2', { style: { marginTop: '14px' } }, sizes, await reportCard())));
  },
};

async function insights() {
  const { insights: list } = await api('insights');
  if (!list.length) return null;
  return h('div', { style: { marginBottom: '14px' } }, sectionTitle('Highlights', 'Found automatically in your messages – click one to see the messages behind it'),
    h('div.stories.small-stories', list.map(i => h('a.card.story', { href: href(i.link.section, i.link.sub, i.link.params) },
      h('div.kicker', i.title), h('div', { style: { color: 'var(--header)', marginTop: '4px' } }, i.text)))),
    h('div', { style: { marginTop: '10px' } }, h('a.btn.small', { href: href('recap') }, 'See your year in review →')));
}

async function habits() {
  const { habits: list } = await api('habits');
  if (!list.length) return null;
  return h('div', { style: { marginBottom: '14px' } }, sectionTitle('Habits', 'How you use Discord, from your messages and the activity logs'),
    h('div.stories.small-stories', list.map(i => {
      const body = [h('div.kicker', i.title), h('div', { style: { color: 'var(--header)', marginTop: '4px' } }, i.text)];
      return i.link ? h('a.card.story', { href: href(i.link.section, i.link.sub, i.link.params) }, body) : h('div.card.story', body);
    })));
}

async function reportCard() {
  const r = await api('report');
  const problems = r.problems || [];
  const body = [];
  if (!problems.length && !(r.unhandled_files || []).length) body.push(h('div', { style: { marginBottom: '8px' } }, '✓ Every file in the package was read. Nothing failed to parse.'));
  else body.push(h('div', { style: { marginBottom: '8px' } }, `${problems.length} kind(s) of problem, ${(r.unhandled_files || []).length} unread file(s).`, ' ', h('a', { href: href('overview', 'report') }, 'Details')));
  for (const n of r.notes || []) body.push(h('div.small.muted', '• ' + n));
  return card('Parsing report', 'What the import could and could not read', ...body);
}

function tzText(tz) {
  return tz?.mode === 'sender' ? `Times as sent (${tz.zones} time zone${tz.zones === 1 ? '' : 's'})` : "Times in this PC's time zone";
}

async function report(content) {
  setHead('Parsing report', 'What the import could and could not read');
  const r = await api('report');
  const m = store.meta;
  const parts = [card('Import', null, kv([
    ['Package', m.package_name], ['Package size', fmt.bytes(m.package?.size)],
    ['Imported', fmt.datetime(m.ingested_at)], ['Import took', fmt.dur(m.ingest_seconds * 1000)],
    ['Messages', fmt.num(m.messages)], ['Activity event lines', fmt.num(m.events)],
    ['Times', h('span', tzText(m.tz), m.tz?.mode === 'sender' ? ` · ${fmt.num(m.tz.matched)} messages matched to their own log entry` : '', ' ', info(m.tz?.mode === 'sender' ? 'time.sender' : 'time.pc'))],
    ['App version', m.app_version]]))];
  const problems = r.problems || [];
  parts.push(h('div', { style: { height: '14px' } }));
  if (problems.length) {
    parts.push(card('Problems', 'Lines or files that could not be fully parsed', dataTable({
      columns: [{ key: 'area', label: 'Area' }, { key: 'problem', label: 'Problem' }, { key: 'count', label: 'Count', kind: 'num' }, { key: 'examples', label: 'Examples', kind: 'code' }],
      rows: problems.map(p => ({ ...p, examples: (p.examples || []).join('\n') })) }, { filename: 'parse-problems' })));
  } else parts.push(note('✓ No parse problems: every message, channel, server and activity line was read.'));
  if ((r.unhandled_files || []).length) {
    parts.push(card('Files not read', 'Present in the ZIP but not understood by this app', dataTable({
      columns: [{ key: 'path', label: 'Path', kind: 'code' }, { key: 'size', label: 'Bytes', kind: 'num' }], rows: r.unhandled_files }, { filename: 'unread-files' })));
  }
  if ((r.notes || []).length) parts.push(card('Notes', 'Missing folders and other things worth knowing', ...r.notes.map(n => h('div', { style: { padding: '3px 0' } }, '• ' + n))));
  content.replaceChildren(page(...parts));
}
