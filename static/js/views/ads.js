// Activities & Ads: ad-targeting traits, quests, ad events and embedded Activities (apps in voice/DMs).
import { h, fmt, api, jsonView } from '../util.js';
import { page, tiles, setHead, card, note, href, sectionTitle, kv, info } from '../ui.js';

const TRAIT_GLOSS = { maid_state: 'facts.maid', is_ivt: 'facts.ivt' };
import { hbarCard } from '../charts.js';
import { dataTable } from '../table.js';

const SUBS = [['', 'Ad targeting', '◎'], ['quests', 'Quests & ad events', '★'], ['activities', 'Activities (apps)', '▶']];

function sidebar(el) {
  const links = SUBS.map(([sub, label, glyph]) => h('a.nav-item', { href: href('ads', sub), dataset: { sub } }, h('span.glyph', glyph), h('span.label', label)));
  el.append(h('div.nav-sec', 'Ads'), links[0], links[1], h('div.nav-sec', 'Activities'), links[2]);
  return { update(r) { links.forEach(a => a.classList.toggle('active', a.dataset.sub === (r.sub || ''))); } };
}

function traitValue(item) {
  const v = item.value;
  if (Array.isArray(v)) {
    if (!v.length) return h('span.muted', '(empty list)');
    const chips = h('div.chips');
    const show = n => chips.replaceChildren(...v.slice(0, n).map(x => h('span.chip', String(x))),
      v.length > n ? h('button.btn.small.ghost', { onclick: () => show(v.length) }, `+ ${fmt.num(v.length - n)} more`) : null);
    show(40);
    return h('div', chips, item.unresolved ? h('div.small.muted', { style: { marginTop: '4px' } },
      `${fmt.num(item.unresolved)} of ${fmt.num(v.length)} game ids have no name in the package, so they are shown as numbers.`) : null);
  }
  if (v === true) return h('span.chip.ok', 'yes');
  if (v === false) return h('span.chip', 'no');
  if (v && typeof v === 'object') return jsonView(v);
  return h('span', v === null || v === undefined || v === '' ? '–' : String(v));
}

async function targeting(content) {
  setHead('Ad targeting', 'What Discord\'s ad system knows or guesses about you (Ads/traits.json)');
  const a = await api('ads');
  if (!a.groups.length) { content.replaceChildren(page(note('This package has no Ads/traits.json, so there are no ad-targeting traits to show.', true))); return; }
  const count = a.groups.reduce((n, g) => n + g.items.length, 0);
  const listItems = a.groups.flatMap(g => g.items).filter(i => Array.isArray(i.value));
  const parts = [
    note(`Discord computed this profile${a.computed_for ? ' on ' + (Number.isNaN(Date.parse(a.computed_for)) ? a.computed_for : fmt.date(Date.parse(a.computed_for))) : ''}. It is used to choose ads and Quests for you. Lists ending in l30 / l90 / l365 / l730 cover the last 30, 90, 365 or 730 days.`),
    tiles([
      { label: 'Traits', info: 'ads.traits', value: fmt.num(count) },
      { label: 'Games used for targeting', value: fmt.num(Math.max(0, ...listItems.filter(i => i.key.startsWith('game_ids')).map(i => i.value.length))), sub: 'largest game list' },
      { label: 'Audience segments', info: 'ads.audience', value: fmt.num(listItems.filter(i => /audience/.test(i.key)).reduce((n, i) => n + i.value.length, 0)) },
      { label: 'Interest labels', value: fmt.num(listItems.filter(i => /genre|theme/.test(i.key) && !/ids/.test(i.key)).reduce((n, i) => n + i.value.length, 0)) },
    ]),
  ];
  for (const g of a.groups) {
    parts.push(h('div.card.trait-group', h('div.card-head', h('div.titles', h('h2', g.title))),
      ...g.items.map(i => h('div.trait', h('div.tk', i.help || i.key.replace(/_/g, ' '), TRAIT_GLOSS[i.key] ? info(TRAIT_GLOSS[i.key]) : null, h('small', i.key)), h('div', traitValue(i))))));
  }
  const csvRows = a.groups.flatMap(g => g.items.map(i => ({ group: g.title, trait: i.key, meaning: i.help, value: Array.isArray(i.value) ? i.value.join('; ') : i.value })));
  parts.push(card('All traits as a table', 'Same data, flat – for export', dataTable({
    columns: [{ key: 'group', label: 'Group' }, { key: 'trait', label: 'Trait', kind: 'code' }, { key: 'meaning', label: 'Meaning' }, { key: 'value', label: 'Value' }], rows: csvRows }, { filename: 'ad-traits', pageSize: 20 })));
  content.replaceChildren(page(...parts));
}

async function quests(content) {
  setHead('Quests & ad events', 'Sponsored Quests and how often ads were requested or shown');
  const a = await api('ads');
  const ev = a.ad_events.rows;
  const parts = [
    tiles([
      { label: 'Quests in your history', info: 'quests', value: fmt.num(a.quests.rows.length) },
      { label: 'Quests completed', value: fmt.num(a.quests.rows.filter(r => r.completed).length) },
      { label: 'Rewards claimed', value: fmt.num(a.quests.rows.filter(r => r.claimed).length) },
      { label: 'Ad & quest events', value: fmt.num(ev.reduce((n, r) => n + r.n, 0)), sub: `${fmt.num(ev.length)} event types` },
    ]),
    h('div.grid.c2', { style: { alignItems: 'start' } },
      ev.length ? hbarCard({ title: 'Ad & quest events', desc: 'From the activity logs (click to browse)', rows: ev.slice(0, 20).map(r => ({ label: r.label, value: r.n, type: r.type, sub: r.type })),
        valueLabel: 'Events', table: a.ad_events, onClick: r => { location.hash = href('activity', 'events', { types: r.type }); } })
        : card('Ad & quest events', null, h('div.muted', 'No ad events in the activity logs.')),
      card('Quests', 'Ads/quests_user_status.json', dataTable(a.quests, { filename: 'quests', search: false, emptyText: 'No quests.' }))),
  ];
  for (const d of a.other_docs) {
    parts.push(h('div', { style: { height: '14px' } }), card(d.path, 'Other file in Ads/', typeof d.json === 'string' ? h('pre.json', d.json) : jsonView(d.json)));
  }
  content.replaceChildren(page(...parts));
}

async function activities(content) {
  setHead('Activities', 'Apps you used inside Discord (games and tools in voice channels and DMs)');
  const a = await api('activities');
  const parts = [tiles([
    { label: 'Apps with saved data', info: 'activities', value: fmt.num(a.apps.length) },
    { label: 'Activity sessions joined', value: fmt.num(a.activity_session_joined), sub: 'from the activity logs' },
    { label: 'Activity sessions left', value: fmt.num(a.activity_session_left) },
  ])];
  if (!a.apps.length && !a.users.length && !a.files.length) parts.push(note('This package has no Activities folder.', true));
  for (const app of a.apps) {
    parts.push(h('div.card', { style: { marginBottom: '14px' } },
      h('div.card-head', h('div.titles', h('h2', app.name || 'App ' + app.app), h('div.desc', `${app.path} · ${fmt.num(app.operations)} saved-state operations${app.version ? ' · version ' + app.version : ''}`))),
      h('div.grid.c2', { style: { alignItems: 'start' } },
        h('div', h('h3', { style: { margin: '0 0 6px' } }, 'Sessions'), dataTable(app.instances, { filename: 'activity-sessions', search: false, pageSize: 10, emptyText: 'No sessions.' })),
        h('div', h('h3', { style: { margin: '0 0 6px' } }, 'Saved state (latest value of each setting)'), dataTable(app.state, { filename: 'activity-state', pageSize: 10, emptyText: 'Nothing saved.' })))));
  }
  for (const u of a.users) parts.push(card('Your Activities profile', u.path, kv(Object.entries(u.record).map(([k, v]) => [k, typeof v === 'object' && v !== null ? JSON.stringify(v) : v]))), h('div', { style: { height: '14px' } }));
  for (const f of a.files) parts.push(card(f.path, 'Other file in Activities/', f.text !== undefined ? h('pre.json', f.text) : jsonView(f.json)), h('div', { style: { height: '14px' } }));
  content.replaceChildren(page(...parts));
}

export default {
  id: 'ads',
  label: 'Activities & Ads',
  sideTitle: 'Activities & Ads',
  sidebar,
  async render(route, { content }) {
    if (route.sub === 'quests') return quests(content);
    if (route.sub === 'activities') return activities(content);
    return targeting(content);
  },
};
