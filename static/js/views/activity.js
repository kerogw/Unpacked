// Activity: the event logs (Analytics / Modelling / Reporting / Trust & Safety), drill-down and privacy view.
import { h, fmt, api, apiUrl, store, spinner, jsonView, errorBox, secret, secretBlock } from '../util.js';
import {
  page, tiles, setHead, card, note, href, go, setParams, asyncSlot, dateInputs, selectInput, resetButton, tabs,
  openDrawer, kv, textFilter, sectionTitle, info, helpAttrs,
} from '../ui.js';
import { timeCard, hbarCard, heatCard, chartCard, Columns } from '../charts.js';
import { dataTable, pagedTable } from '../table.js';

const SUBS = [
  ['', 'Overview', '◎'], ['types', 'Event types', '≡'], ['events', 'All events', '☰'], ['voice', 'Voice', '🎙'],
  ['sessions', 'App & sessions', '⏻'], ['games', 'Games', '🎮'], ['links', 'Links & invites', '🔗'], ['privacy', 'What Discord knows', '👁'],
];
const PRIVACY_DIMS = [['ip', 'IP addresses'], ['city', 'Cities'], ['region_code', 'Regions'], ['country_code', 'Countries'], ['time_zone', 'Time zones'],
  ['isp', 'Internet providers'], ['os', 'Operating systems'], ['os_version', 'OS versions'], ['browser', 'Clients / browsers'],
  ['device', 'Device codes'], ['device_model', 'Device models'], ['client_version', 'App versions'], ['release_channel', 'Release channels']];

const DIM_GLOSS = { ip: 'dim.ip', city: 'dim.geo', region_code: 'dim.geo', country_code: 'dim.geo', time_zone: 'dim.geo', isp: 'dim.isp',
  device: 'dim.device', client_version: 'dim.client_version', release_channel: 'dim.release_channel' };
const SRC_GLOSS = { Analytics: 'src.analytics', Modelling: 'src.modelling', Reporting: 'src.reporting', 'Trust & Safety': 'src.tns' };
const HL_GLOSS = { video_stream_started: 'golive', spotify_listen_along_started: 'spotify', quest_content_viewed: 'quests',
  premium_marketing_page_viewed: 'nitro', nitro_tab_badge_shown: 'nitro', ad_request_user_traits: 'ads.traits' };
const FACT_GLOSS = { 'Email': 'facts.email', 'Phone': 'sec.phone', 'IP address on the account record': 'facts.ip', 'Account flags': 'facts.flags',
  'E-mail verified': 'sec.verified', 'Phone on file': 'sec.phone', 'Text-message (SMS) two-factor': 'sec.mfa_sms', 'Temporarily banned until': 'sec.banned',
  'Predicted age': 'facts.inferred', 'Predicted gender': 'facts.inferred', 'Mobile advertising ID state': 'facts.maid', 'Flagged as invalid traffic': 'facts.ivt',
  'Locale': 'facts.locale', 'Time zone': 'facts.timezone' };
// Personal values (IP addresses, cities, providers, coordinates…) are blurred wherever they appear.
const PERSONAL_DIM = new Set(['ip', 'city']);
const PERSONAL_FIELD = /(^|_)(ip|ip_address|city|isp|latitude|longitude|lat|lon|postal_code|zip|email|phone)$/i;
const factGloss = r => FACT_GLOSS[r.fact] || (r.group === 'Age assurance' ? 'facts.age_assurance' : /\(ads\)$/.test(r.fact) ? 'ads.traits' : null);

const srcOf = r => r.params.src || '';
const srcLabel = r => { const s = store.meta.sources.find(x => String(x.id) === srcOf(r)); return s ? s.label : 'All folders (de-duplicated)'; };
const keepSrc = r => (srcOf(r) ? { src: srcOf(r) } : {});
const dates = r => ({ from: r.params.from, to: r.params.to });

function folderTabs(route) {
  const items = [{ label: 'All', href: href('activity', route.sub, { ...route.params, src: '', cursor: '' }), active: !srcOf(route), gloss: 'src.all' }];
  for (const s of store.meta.sources) {
    items.push(s.present
      ? { label: s.label, href: href('activity', route.sub, { ...route.params, src: String(s.id), cursor: '' }), active: srcOf(route) === String(s.id), gloss: 'src.' + s.name, title: `${fmt.num(s.folder_events)} events in Activity/${s.name}/` }
      : { label: s.label, disabled: true, gloss: 'src.' + s.name, title: `Activity/${s.name}/ is not in this package (opted out or not requested).` });
  }
  return tabs(items);
}

function sidebar(el) {
  const links = SUBS.map(([sub, label, glyph]) => h('a.nav-item', { dataset: { sub } }, h('span.glyph', glyph), h('span.label', label)));
  el.append(h('div.nav-sec', 'Activity logs'), ...links, h('div.nav-sec', 'Folders'));
  const srcLinks = [];
  for (const s of store.meta.sources) {
    const a = h(s.present ? 'a.nav-item' : 'div.nav-item.disabled', { dataset: { src: String(s.id) }, ...helpAttrs('src.' + s.name, s.present ? `Activity/${s.name}/` : 'Not in this package (opted out or not requested).') },
      h('span.glyph', s.present ? '▣' : '▢'), h('span.label', s.label), h('span.badge', s.present ? fmt.compact(s.folder_events) : 'absent'));
    srcLinks.push([s, a]);
    el.append(a);
  }
  el.append(h('div.small.muted', { style: { padding: '8px' } }, 'Events found in more than one folder are counted once under “All”.'));
  return {
    update(r) {
      links.forEach(a => { a.href = href('activity', a.dataset.sub, keepSrc(r)); a.classList.toggle('active', a.dataset.sub === (r.sub || '')); });
      for (const [s, a] of srcLinks) {
        if (!s.present) continue;
        a.href = href('activity', r.sub, { ...r.params, src: String(s.id), cursor: '' });
        a.classList.toggle('active', srcOf(r) === String(s.id));
      }
    },
  };
}

function noneNote() {
  if (store.meta.sources.some(s => s.present)) return null;
  return note('This package has no Activity folder, so there are no event logs to show. (Discord only includes it when the data use settings are on and the category was requested.)', true);
}

// ---- event type drawer --------------------------------------------------------------------
export async function openTypeDrawer(type, route) {
  const body = h('div', spinner());
  const src = srcOf(route);
  openDrawer(type, body, [h('a.btn.small.primary', { href: href('activity', 'events', { ...keepSrc(route), types: type }), onclick: () => document.querySelector('#veil').click() }, 'Browse these events')]);
  try {
    const [tl, fields, types] = await Promise.all([
      api('activity/timeline', { src, types: type, bucket: 'month' }),
      api('activity/fields', { src, types: type }),
      api('activity/types', { src, q: type }),
    ]);
    const t = types.rows.find(x => x.type === type) || {};
    document.querySelector('#drawer .d-head h2').textContent = t.label || type;
    const fieldRows = fields.fields.map(f => h('tr',
      h('td.code', f.field, f.common ? h('span.pill', { style: { marginLeft: '6px' }, title: 'Present on most events (device, location, client…)' }, 'common') : null),
      h('td.num', fmt.pct(f.present)), h('td.num', fmt.num(f.distinct)),
      h('td', h('div.field-bars', f.top.map(v => h('div.fb', PERSONAL_FIELD.test(f.field) ? secret(v.value) : h('span', { title: v.value }, v.value), h('span', '×' + fmt.num(v.n))))))));
    body.replaceChildren(
      t.description ? note(t.description) : null,
      kv([['event_type', h('code', type)], ['Category', t.category], ['Events', fmt.num(t.n)], ['Active days', fmt.num(t.days)], ['First seen', t.first], ['Last seen', t.last]]),
      h('div', { style: { height: '14px' } }),
      timeCard({ title: 'Per month', payload: tl, valueLabel: 'Events', height: 180 }),
      h('div', { style: { height: '14px' } }),
      card('Fields', `What these events contain – sampled from ${fmt.num(fields.sampled)} of ${fmt.num(fields.total)} events`,
        h('div.table-wrap', h('table.data', h('thead', h('tr', h('th', 'Field'), h('th.num', 'Present'), h('th.num', 'Distinct'), h('th', 'Most common values'))), h('tbody', fieldRows)))));
  } catch (err) { body.replaceChildren(errorBox(err)); }
}

// ---- overview -------------------------------------------------------------------------------
async function overview(route, content) {
  const src = srcOf(route), d = dates(route);
  const o = await api('activity/overview', { src, ...d });
  const tot = o.total || {};
  const bucket = route.params.bucket || 'month';
  const folders = o.sources.map(s => ({ ...s, state: s.present ? 'Included' : 'Not in package', size: s.present ? fmt.bytes(s.bytes) : '–',
    range: s.first_ts ? `${fmt.date(s.first_ts)} – ${fmt.date(s.last_ts)}` : '' }));
  const foldersCard = card('Folders in Activity/', 'Each folder is a separate copy of events Discord keeps for a purpose. Many events appear in more than one.',
    dataTable({ columns: [{ key: 'label', label: 'Folder' }, { key: 'state', label: 'State' }, { key: 'files', label: 'Files', kind: 'num' }, { key: 'size', label: 'Size' },
      { key: 'folder_events', label: 'Events in folder', kind: 'num' }, { key: 'unique_events', label: 'Not in an earlier folder', kind: 'num' }, { key: 'range', label: 'Date range' }], rows: folders },
    { search: false, filename: 'activity-folders', cellTips: { label: r => SRC_GLOSS[r.label] }, tips: { unique_events: 'act.unique' }, onRow: r => r.present && setParams(route, { src: String(r.id) }) }));
  const catRows = o.categories.map(c => ({ label: c.category, value: c.n }));
  content.replaceChildren(page(
    h('div.filters', dateInputs(route), resetButton(route, ['src'])),
    noneNote(),
    tiles([
      { label: 'Events', value: fmt.num(tot.n), sub: srcLabel(route), info: srcOf(route) ? null : 'act.unique' },
      { label: 'Event types', info: 'act.event_type', value: fmt.num(o.types), sub: 'distinct event_type values' },
      { label: 'Active days', value: fmt.num(tot.days), sub: 'days with at least one event' },
      { label: 'First event', value: fmt.day(tot.first), sub: 'your time zone' },
      { label: 'Last event', value: fmt.day(tot.last), sub: 'your time zone' },
      { label: 'Events per active day', value: tot.days ? fmt.dec(tot.n / tot.days) : '–' },
    ]),
    asyncSlot(() => highlights(route), '.hl-slot'),
    asyncSlot(() => reactionsCard(route)),
    h('div.grid.c2',
      asyncSlot(async () => timeCard({ title: 'Events over time', desc: 'Click a bar to list those events', payload: await api('activity/timeline', { src, ...d, bucket }), valueLabel: 'Events',
        bucketTabs: ['day', 'week', 'month', 'year'], onBucket: b => api('activity/timeline', { src, ...d, bucket: b }),
        onClick: p => go('activity', 'events', { ...keepSrc(route), ...periodRange(p.period, p) }) })),
      asyncSlot(async () => heatCard({ title: 'When Discord records you', desc: 'Events by weekday and hour (in the time zone you were in, all dates)', payload: await api('activity/heatmap', { src }) }))),
    h('div.grid.c2', { style: { marginTop: '14px' } },
      hbarCard({ title: 'By category', desc: 'Click to see the event types in a category', rows: catRows, valueLabel: 'Events', onClick: r => go('activity', 'types', { ...keepSrc(route), category: r.label }) }),
      asyncSlot(async () => {
        const t = await api('activity/types', { src, ...d });
        const rows = t.rows.slice(0, 20).map(x => ({ label: x.label, value: x.n, type: x.type, sub: x.type }));
        return hbarCard({ title: 'Most frequent events', desc: 'Click for what an event contains', rows, valueLabel: 'Events', onClick: r => openTypeDrawer(r.type, route), table: t });
      })),
    h('div', { style: { height: '14px' } }),
    foldersCard));
}

const HIGHLIGHTS = [
  ['app_opened', 'App opens'], ['session_start', 'Sessions started'], ['channel_opened', 'Channels opened'], ['add_reaction', 'Reactions added'],
  ['start_call', 'Calls started'], ['join_call', 'Calls joined'], ['start_speaking', 'Times you started speaking'], ['video_stream_started', 'Streams watched or shared'],
  ['spotify_listen_along_started', 'Spotify listen-alongs'], ['message_edited', 'Messages edited'], ['message_deleted', 'Messages deleted'],
  ['invite_sent', 'Invites sent'], ['accepted_instant_invite', 'Invites accepted'], ['friends_list_viewed', 'Friends list views'],
  ['notification_sent', 'Push notifications'], ['login_successful', 'Logins'], ['payment_succeeded', 'Payments'], ['gift_code_created', 'Gifts created'],
  ['premium_marketing_page_viewed', 'Nitro marketing pages seen'], ['nitro_tab_badge_shown', 'Nitro badges shown'],
  ['ad_request_user_traits', 'Ad requests sent your traits'], ['quest_content_viewed', 'Quest ads viewed'], ['message_reported', 'Messages you reported'],
  ['block_user_confirmed', 'Users blocked'], ['captcha_served', 'Captchas shown'], ['data_request_initiated', 'Data packages requested'],
];
async function reactionsCard(route) {
  const r = await api('reactions', { limit: 15 });
  if (!r.rows.length) return null;
  const rows = r.rows.map(x => ({ label: x.emoji, value: x.n, title: x.custom ? `Custom emoji ${x.emoji}` : x.emoji }));
  return h('div', { style: { marginBottom: '14px' } }, hbarCard({
    title: 'Your most-used reactions', desc: `${fmt.num(r.total)} reactions added · click to list them`, rows, valueLabel: 'Times',
    onClick: () => go('activity', 'events', { ...keepSrc(route), types: 'add_reaction' }),
    table: { columns: [{ key: 'label', label: 'Reaction' }, { key: 'value', label: 'Times', kind: 'num' }], rows } }));
}

async function highlights(route) {
  const t = await api('activity/types', { src: srcOf(route), ...dates(route) });
  const by = new Map(t.rows.map(r => [r.type, r]));
  const items = HIGHLIGHTS.filter(([k]) => by.has(k)).map(([k, label]) => {
    const r = by.get(k);
    return h('a.tile', { href: href('activity', 'events', { ...keepSrc(route), types: k }), ...helpAttrs(HL_GLOSS[k], `${r.label} (${k}) · ${r.first} – ${r.last}`), style: { textDecoration: 'none' } },
      h('div.t-label', label), h('div.t-value', fmt.num(r.n)), h('div.t-sub', `${fmt.num(r.days)} days · since ${fmt.day(r.first)}`));
  });
  if (!items.length) return null;
  return h('div', sectionTitle('Highlights', 'A few telling counts from the logs. Click one to see the events.'), h('div.tiles', items));
}

function periodRange(period, p) {
  if (/^\d{4}$/.test(period)) return { from: period + '-01-01', to: period + '-12-31' };
  if (/^\d{4}-\d{2}$/.test(period)) { const [y, m] = period.split('-').map(Number); return { from: period + '-01', to: `${period}-${String(new Date(y, m, 0).getDate()).padStart(2, '0')}` }; }
  return { from: period, to: period };
}

// ---- event types ----------------------------------------------------------------------------------
async function types(route, content) {
  const src = srcOf(route);
  const p = route.params;
  const t = await api('activity/types', { src, ...dates(route), category: p.category, q: p.q });
  const cats = [['', 'All categories'], ...store.meta.categories.map(c => [c, c])];
  content.replaceChildren(page(
    h('div.filters', textFilter(route, 'q', 'Find an event type (e.g. voice, reaction, login)…', true), selectInput(route, 'category', cats, null, 'Category'), dateInputs(route), resetButton(route, ['src'])),
    noneNote(),
    note('Event names are Discord\'s internal names. The “Event” column is a readable label; click a row to see what the event contains and a sample of its values.'),
    h('div.card', dataTable(t, { filename: 'event-types', pageSize: 100, tips: { type: 'act.event_type' }, onRow: r => openTypeDrawer(r.type, route) }))));
}

// ---- events drill-down -----------------------------------------------------------------------------
async function events(route, content) {
  const p = route.params;
  const src = srcOf(route);
  const tl = await api('activity/types', { src });
  const dl = h('datalist#type-list', tl.rows.map(r => h('option', { value: r.type }, r.label)));
  const typeBox = h('input', { type: 'search', list: 'type-list', placeholder: 'Any event type', value: p.types || '', style: { width: '260px' }, title: 'Event type (event_type name; several allowed, comma-separated)' });
  typeBox.addEventListener('change', () => setParams(route, { types: typeBox.value.trim(), cursor: '' }));
  const cats = [['', 'All categories'], ...store.meta.categories.map(c => [c, c])];
  const chips = [];
  if (p.guild) chips.push(['guild', 'Server ' + p.guild]);
  if (p.channel) chips.push(['channel', 'Channel ' + p.channel]);
  if (p.fp_dim) chips.push(['fp_dim', [`${(PRIVACY_DIMS.find(d => d[0] === p.fp_dim) || [0, p.fp_dim])[1]}: `, PERSONAL_DIM.has(p.fp_dim) ? secret(p.fp_value) : p.fp_value]]);
  const params = { src, types: p.types, category: p.category, from: p.from, to: p.to, guild: p.guild, channel: p.channel, fp_dim: p.fp_dim, fp_value: p.fp_value, order: p.order };
  const table = pagedTable({
    fetchPage: cursor => api('activity/events', { ...params, cursor, limit: 100 }),
    // the readable label with Discord's internal event name underneath, instead of two columns
    hide: ['type'],
    render: { label: (v, r) => h('div', v, h('span.sub-code', r.type)), source: v => h('span.nw', v || '') },
    csvUrl: () => apiUrl('activity/events', { ...params, format: 'csv', filename: 'activity-events' }),
    expand: async r => {
      const e = await api('activity/event', { id: r.id });
      return h('div', { style: { padding: '4px 0' } },
        kv([['Event', `${e.label} (${e.type})`], ['Category', e.category], ['What it is', e.description], ['Folder', e.source], ['Duplicate', e.duplicate],
          ['Server', e.guild], ['Channel', e.channel], ['Time', fmt.datetime(e.ts)]]),
        h('div', { style: { height: '8px' } }),
        e.json ? jsonView(e.json) : h('pre.json', e.raw || '(empty line)'));
    },
  });
  content.replaceChildren(page(
    h('div.filters', typeBox, dl, selectInput(route, 'category', cats, null, 'Category'), dateInputs(route),
      selectInput(route, 'order', [['', 'Newest first'], ['asc', 'Oldest first']], null, 'Order'),
      ...chips.map(([k, label]) => h('a.chip', { href: href('activity', 'events', { ...p, [k]: '', ...(k === 'fp_dim' ? { fp_value: '' } : {}), cursor: '' }), title: 'Remove this filter' }, label, ' ✕')),
      resetButton(route, ['src'])),
    noneNote(),
    h('div.card', table)));
}

// ---- voice ------------------------------------------------------------------------------------------
async function voice(route, content) {
  const src = srcOf(route), d = dates(route);
  const bucket = route.params.bucket || 'month';
  const v = await api('activity/voice', { src, ...d, bucket });
  const t = v.totals || {};
  const calls = v.calls || {};
  const callLabels = { start_call: 'Calls started', join_call: 'Calls joined', start_speaking: 'Started speaking', video_stream_started: 'Streams started', media_session_joined: 'Media sessions' };
  const byServer = v.by_server.rows.slice(0, 15).map(r => ({ label: r.server, value: r.hours, sub: `${fmt.num(r.sessions)} sessions` }));
  content.replaceChildren(page(
    h('div.filters', dateInputs(route), resetButton(route, ['src'])),
    noneNote(),
    tiles([
      { label: 'Time in voice', info: 'voice.time', value: fmt.num(t.hours) + ' h', sub: `${fmt.num(t.with_duration)} sessions with a duration` },
      { label: 'Voice joins', value: fmt.num(t.joins), sub: `${fmt.num(t.leaves)} leaves` },
      { label: 'Typical session', value: fmt.dur(t.median_ms), sub: 'median length' },
      { label: 'Longest session', value: fmt.dur(t.longest) },
      ...Object.entries(calls).filter(([, n]) => n).map(([k, n]) => ({ label: callLabels[k] || k, value: fmt.num(n), sub: k })),
    ]),
    h('div.grid.c2',
      timeCard({ title: 'Hours in voice', desc: 'From voice-disconnect events that carry a duration', payload: v.timeline, valueLabel: 'Hours', format: fmt.dec,
        bucketTabs: ['day', 'week', 'month', 'year'], onBucket: async b => (await api('activity/voice', { src, ...d, bucket: b })).timeline }),
      heatCard({ title: 'When you join voice', desc: 'Voice joins by weekday and hour, in the time zone you were in', payload: v.heatmap })),
    h('div.grid.c2', { style: { marginTop: '14px' } },
      hbarCard({ title: 'Voice time by server', rows: byServer, valueLabel: 'Hours', format: fmt.dec, table: v.by_server }),
      card('Voice channels', 'Where you spent time in voice', dataTable(v.by_channel, { filename: 'voice-channels', pageSize: 15 })))));
}

// ---- app & sessions -------------------------------------------------------------------------------
async function sessions(route, content) {
  const src = srcOf(route), d = dates(route);
  const bucket = route.params.bucket || 'month';
  const s = await api('activity/sessions', { src, ...d, bucket });
  const t = s.totals || {};
  const hist = new Columns({ data: s.duration_hist.rows.map(r => ({ period: r.bucket, label: r.bucket, value: r.n })), categories: true, valueLabel: 'Sessions', height: 200, color: getComputedStyle(document.documentElement).getPropertyValue('--series-3').trim() });
  content.replaceChildren(page(
    h('div.filters', dateInputs(route), resetButton(route, ['src'])),
    noneNote(),
    tiles([
      { label: 'App opens', value: fmt.num(t.opens) },
      { label: 'Sessions', value: fmt.num(t.sessions), sub: `${fmt.num(t.paired)} with a start and an end` },
      { label: 'Time in sessions', value: fmt.num(t.total_hours) + ' h', sub: 'sessions under 48 h' },
      { label: 'Typical session', value: fmt.dur(t.median_ms), sub: 'median' },
      { label: 'Average session', value: fmt.dur(t.mean_ms), sub: 'mean' },
    ]),
    h('div.grid.c2',
      timeCard({ title: 'App opens', payload: s.opens_timeline, valueLabel: 'Opens', bucketTabs: ['day', 'week', 'month', 'year'], onBucket: async b => (await api('activity/sessions', { src, ...d, bucket: b })).opens_timeline }),
      timeCard({ title: 'Hours in sessions', payload: s.sessions_timeline, valueLabel: 'Hours', format: fmt.dec, color: getComputedStyle(document.documentElement).getPropertyValue('--series-2').trim(),
        bucketTabs: ['day', 'week', 'month', 'year'], onBucket: async b => (await api('activity/sessions', { src, ...d, bucket: b })).sessions_timeline })),
    h('div.grid.c3', { style: { marginTop: '14px' } },
      chartCard({ title: 'Session length', desc: 'How long a session lasted', chart: hist, table: s.duration_hist }),
      hbarCard({ title: 'Opened from', desc: 'How the app was opened', rows: s.opened_from.rows.slice(0, 12).map(r => ({ label: r.source, value: r.n })), valueLabel: 'Opens', table: s.opened_from }),
      hbarCard({ title: 'Opens by client', rows: s.by_client_opens.rows.slice(0, 12).map(r => ({ label: r.client, value: r.n })), valueLabel: 'Opens', table: s.by_client_opens })),
    h('div', { style: { height: '14px' } }),
    card('Sessions by client', 'Hours spent per client or OS', dataTable(s.by_client_sessions, { filename: 'sessions-by-client', search: false }))));
}

// ---- games -------------------------------------------------------------------------------------------
async function games(route, content) {
  const src = srcOf(route), d = dates(route);
  const g = await api('activity/games', { src, ...d, bucket: route.params.bucket || 'month' });
  const rows = g.games.rows;
  const hasLife = rows.some(r => r.lifetime_hours);
  const top = [...rows].sort((a, b) => hasLife ? (b.lifetime_hours || 0) - (a.lifetime_hours || 0) : b.days - a.days).slice(0, 15)
    .map(r => ({ label: r.game, value: hasLife ? r.lifetime_hours || 0 : r.days, game: r.app_id || r.game, sub: `${fmt.num(r.days)} days seen · ${r.first || '?'} – ${r.last || '?'}` }));
  const openGame = r => {
    const body = h('div', spinner());
    openDrawer(r.game || r.label, body);
    api('activity/game-timeline', { src, game: r.game || r.label, app_id: r.app_id, bucket: 'month' }).then(tl => body.replaceChildren(
      kv(Object.entries({ 'Lifetime hours (account)': r.lifetime_hours, 'Days seen': r.days, 'Detected (heartbeats)': r.heartbeats, 'Closed sessions': r.sessions,
        'Session hours': r.session_hours, 'Launched via Discord': r.launches, 'Voice joins while playing': r.in_voice, Streams: r.streams, First: r.first, Last: r.last, 'Application id': r.app_id })
        .map(([k, v]) => [k, v === null || v === undefined ? '' : (typeof v === 'number' ? fmt.num(v) : v)])),
      h('div', { style: { height: '14px' } }),
      tl.rows.length ? timeCard({ title: 'Days seen per month', payload: tl, valueLabel: 'Days', height: 180 }) : note('No dated events for this game (only the lifetime total from your account).'))).catch(err => body.replaceChildren(errorBox(err)));
  };
  content.replaceChildren(page(
    h('div.filters', dateInputs(route), resetButton(route, ['src'])),
    noneNote(),
    note(g.notes),
    tiles([
      { label: 'Games seen', info: 'games.detected', value: fmt.num(rows.length) },
      { label: 'Lifetime hours', info: 'games.lifetime', value: fmt.num(Math.round(rows.reduce((a, r) => a + (r.lifetime_hours || 0), 0))), sub: 'from your account record' },
      { label: 'Game-days', value: fmt.num(g.timeline.rows.reduce((a, r) => a + r.value, 0)), sub: 'days × games detected' },
    ]),
    h('div.grid.c2',
      hbarCard({ title: hasLife ? 'Most played (lifetime hours)' : 'Most seen (days)', desc: 'Click a game for its history', rows: top, valueLabel: hasLife ? 'Hours' : 'Days', format: hasLife ? fmt.dec : fmt.num,
        onClick: r => openGame(rows.find(x => x.game === r.label) || r) }),
      timeCard({ title: 'Game-days over time', desc: 'Each game counted once per day it was detected', payload: g.timeline, valueLabel: 'Game-days',
        bucketTabs: ['week', 'month', 'year'], onBucket: async b => (await api('activity/games', { src, ...d, bucket: b })).timeline })),
    h('div', { style: { height: '14px' } }),
    card('All games', 'Click a row for its history', dataTable(g.games, { filename: 'games', pageSize: 50, onRow: r => openGame(r) }))));
}

// ---- links ---------------------------------------------------------------------------------------------
async function links(route, content) {
  const src = srcOf(route), d = dates(route);
  const kind = route.params.kind || '';
  const l = await api('activity/links', { src, ...d, kind });
  const kinds = l.kinds.rows;
  content.replaceChildren(page(
    h('div.filters', tabs([{ label: 'All kinds', href: href('activity', 'links', { ...route.params, kind: '' }), active: !kind },
      ...kinds.map(k => ({ label: `${k.kind} (${fmt.num(k.n)})`, href: href('activity', 'links', { ...route.params, kind: k.kind }), active: kind === k.kind }))]),
    dateInputs(route), resetButton(route, ['src'])),
    noneNote(),
    note(l.note),
    h('div.grid.c2', { style: { gridTemplateColumns: 'minmax(0,1fr) minmax(0,2fr)', alignItems: 'start' } },
      hbarCard({ title: 'Kinds of links', rows: kinds.map(k => ({ label: k.kind, value: k.n, sub: `${fmt.num(k.values_n)} distinct values` })), valueLabel: 'Count',
        onClick: r => setParams(route, { kind: r.label }), table: l.kinds }),
      card([kind || 'All links', info('links')], 'Most frequent first', dataTable(l.links, { filename: 'links', pageSize: 50 })))));
}

// ---- privacy ---------------------------------------------------------------------------------------------
async function privacy(route, content) {
  const src = srcOf(route);
  const dim = route.params.dim || 'ip';
  const dimLabel = (PRIVACY_DIMS.find(x => x[0] === dim) || [dim, dim])[1];
  const prof = await api('privacy/profile');
  const c = prof.counts || {};
  const dimTabs = tabs(PRIVACY_DIMS.map(([k, label]) => ({ label, href: href('activity', 'privacy', { ...route.params, dim: k }), active: k === dim, gloss: DIM_GLOSS[k] })));
  const values = asyncSlot(async () => {
    const v = await api('privacy/values', { src, dim });
    return card(`Every ${dimLabel.toLowerCase().replace(/s$/, '')} on record`, 'Click a row to list the events recorded with it',
      dataTable(v, { filename: 'privacy-' + dim, pageSize: 25, onRow: r => go('activity', 'events', { ...keepSrc(route), fp_dim: dim, fp_value: r.value }) }));
  });
  const charts = asyncSlot(async () => {
    const t = await api('privacy/timeline', { src, dim, top: 5 });
    const stacked = new Columns({ data: t.stacked.rows, series: t.series, bucket: 'month', valueLabel: 'Events', height: 240 });
    return h('div.grid.c2',
      (PERSONAL_DIM.has(dim) ? secretBlock : x => x)(chartCard({ title: `Top ${dimLabel.toLowerCase()} per month`, desc: 'Events per month for the five most common values; the rest is “Other”', chart: stacked, table: t.stacked })),
      timeCard({ title: `Distinct ${dimLabel.toLowerCase()} per month`, desc: 'How many different values Discord saw each month', payload: t.distinct, valueLabel: dimLabel, height: 240 }));
  });
  content.replaceChildren(page(
    note('Everything on this page comes from your own data package. Values on your account record (e-mail, phone, two-factor setup, IP…) are blurred – click one to reveal it. Avoid sharing screenshots of revealed values. Nothing here leaves your computer.'),
    tiles([
      { label: 'IP addresses', info: 'dim.ip', value: fmt.num(c.ip) }, { label: 'Cities', info: 'dim.geo', value: fmt.num(c.city) }, { label: 'Countries', value: fmt.num(c.country_code) },
      { label: 'Internet providers', info: 'dim.isp', value: fmt.num(c.isp) }, { label: 'Device models', value: fmt.num(c.device_model) }, { label: 'Operating systems', value: fmt.num(c.os) },
      { label: 'Clients / browsers', value: fmt.num(c.browser) }, { label: 'App versions', info: 'dim.client_version', value: fmt.num(c.client_version) },
    ]),
    h('div.grid.c2', { style: { alignItems: 'start' } },
      card('Stored on your account', 'Facts and inferences outside the event logs (Account/user.json, Ads/traits.json)', dataTable(prof.facts, { filename: 'account-facts', search: false, pageSize: 40, cellTips: { fact: factGloss } })),
      h('div', { style: { display: 'grid', gap: '14px' } },
        card('Logged-in sessions', 'Devices Discord keeps a session for', dataTable(prof.sessions, { filename: 'sessions', search: false, pageSize: 10, tips: { ip: 'dim.ip', mfa: 'sec.session_mfa', expires: 'session.expires' } })),
        card('Connected accounts', null, dataTable(prof.connections, { filename: 'connections', search: false, pageSize: 10, emptyText: 'No connected accounts.',
          tips: { visibility: 'conn.visibility', show_activity: 'conn.show_activity', verified: 'conn.verified', revoked: 'conn.revoked' } })))),
    sectionTitle('Where and how you used Discord', 'From the device / location fields on every logged event'),
    h('div.filters', dimTabs),
    charts,
    h('div', { style: { height: '14px' } }),
    values));
}

// ---------------------------------------------------------------------------------------------------------
const RENDER = { '': overview, types, events, voice, sessions, games, links, privacy };
export default {
  id: 'activity',
  label: 'Activity',
  sideTitle: 'Activity',
  sidebar,
  async render(route, { content }) {
    const fn = RENDER[route.sub] || overview;
    const label = (SUBS.find(s => s[0] === (route.sub || '')) || SUBS[0])[1];
    setHead(label, srcLabel(route), folderTabs(route));
    await fn(route, content);
  },
};
