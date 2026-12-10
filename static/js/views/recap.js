// Year in review ("Wrapped"): a story-style recap per calendar year, every stat linking to its messages.
import { h, fmt, api, download, spinner, errorBox } from '../util.js';
import { page, setHead, card, note, href, go, tiles, openDrawer } from '../ui.js';
import { timeCard } from '../charts.js';

const MONTH = p => new Date(p + '-01T00:00:00').toLocaleDateString(undefined, { month: 'long' });
let yearsPromise = null;
const getYears = () => (yearsPromise ||= api('recap/years').catch(e => { yearsPromise = null; throw e; }));

function sidebar(el) {
  const list = h('div', spinner());
  el.append(h('div.nav-sec', 'Year in review'), list);
  let years = [], route = null;
  const mark = () => {
    const cur = route?.params.year || (years.filter(y => y.messages).pop() || {}).year;
    list.querySelectorAll('[data-year]').forEach(a => a.classList.toggle('active', a.dataset.year === cur));
  };
  getYears().then(d => {
    years = d.years;
    list.replaceChildren(...[...years].reverse().map(y => h('a.nav-item', { href: href('recap', '', { year: y.year }), dataset: { year: y.year } },
      h('span.glyph', '★'), h('span.label', y.year), h('span.badge', fmt.compact(y.messages) + ' msgs'))));
    mark();
  }).catch(err => list.replaceChildren(errorBox(err)));
  return { update(r) { route = r; mark(); } };
}

function storyCard(kicker, big, small, link, color) {
  const el = h(link ? 'a.card.story' : 'div.card.story', { href: link || undefined, style: color ? { boxShadow: `inset 0 3px 0 ${color}` } : null },
    h('div.kicker', kicker), h('div.big', big), small ? h('div.small.muted', small) : null);
  return el;
}

function shareImage(r, includeNames) {
  const W = 1080, H = 1350, c = document.createElement('canvas');
  c.width = W; c.height = H;
  const x = c.getContext('2d');
  const font = getComputedStyle(document.documentElement).getPropertyValue('--font');
  const g = x.createLinearGradient(0, 0, W, H);
  g.addColorStop(0, '#3a3f9e'); g.addColorStop(1, '#1e1f22');
  x.fillStyle = g; x.fillRect(0, 0, W, H);
  x.fillStyle = '#ffffff'; x.textBaseline = 'top';
  x.font = `600 44px ${font}`; x.fillText(`My ${r.year} on Discord`, 80, 80);
  x.font = `700 150px ${font}`; x.fillText(fmt.num(r.messages.n), 80, 150);
  x.font = `400 38px ${font}`; x.fillStyle = '#c9cdfb'; x.fillText('messages sent', 84, 310);
  const lines = [
    ['Active days', `${fmt.num(r.messages.active_days)}  ·  longest streak ${fmt.num(r.streak.days)} days`],
    ['Busiest month', r.busiest_month ? `${MONTH(r.busiest_month.period)}  (${fmt.num(r.busiest_month.value)})` : '–'],
    ['Favourite time', `${r.busiest_weekday || '–'}s around ${String(r.busiest_hour ?? 0).padStart(2, '0')}:00`],
    ['Top emoji', r.top_emoji.slice(0, 5).map(e => e.emoji.startsWith(':') ? e.emoji : e.emoji).join('  ') || '–'],
    ['Top words', r.top_words.slice(0, 4).map(w => w.word).join(', ') || '–'],
    ['Voice', `${fmt.num(r.activity.voice_hours)} hours  ·  ${fmt.num(r.activity.calls)} calls started`],
    ['Most seen game', r.top_game ? `${r.top_game.name} (${r.top_game.days} days)` : '–'],
  ];
  if (includeNames && r.top_conversations[0]) lines.splice(3, 0, ['Top conversation', `${r.top_conversations[0].name} (${fmt.num(r.top_conversations[0].n)})`]);
  let y = 420;
  for (const [k, v] of lines) {
    x.fillStyle = '#9aa0f5'; x.font = `600 30px ${font}`; x.fillText(k.toUpperCase(), 80, y);
    x.fillStyle = '#ffffff'; x.font = `500 44px ${font}`;
    let text = String(v);
    while (x.measureText(text).width > W - 160 && text.length > 4) text = text.slice(0, -2);
    x.fillText(text === String(v) ? text : text + '…', 80, y + 40);
    y += 118;
  }
  x.fillStyle = 'rgba(255,255,255,.5)'; x.font = `400 26px ${font}`;
  x.fillText('Made offline with Discord Data Viewer, from my own data package', 80, H - 70);
  c.toBlob(b => download(`discord-${r.year}-recap.png`, b));
}

// ---- story cards (phone size, 1080 × 1920), drawn on this PC -------------------------------
const STORY_W = 1080, STORY_H = 1920;
const GRADS = [['#5865f2', '#1e1f22'], ['#c2410c', '#1e1f22'], ['#0f766e', '#1e1f22'], ['#7c3aed', '#1e1f22'], ['#be123c', '#1e1f22']];

function storyCanvas(i, kicker, title) {
  const c = document.createElement('canvas');
  c.width = STORY_W; c.height = STORY_H;
  const x = c.getContext('2d');
  const font = getComputedStyle(document.documentElement).getPropertyValue('--font');
  const g = x.createLinearGradient(0, 0, STORY_W * 0.4, STORY_H);
  g.addColorStop(0, GRADS[i % GRADS.length][0]); g.addColorStop(0.75, GRADS[i % GRADS.length][1]);
  x.fillStyle = g; x.fillRect(0, 0, STORY_W, STORY_H);
  x.textBaseline = 'top';
  x.fillStyle = 'rgba(255,255,255,.72)'; x.font = `600 40px ${font}`; x.fillText(kicker.toUpperCase(), 90, 150);
  x.fillStyle = '#fff'; x.font = `700 92px ${font}`;
  wrapText(x, title, 90, 215, STORY_W - 180, 104, 3);
  x.fillStyle = 'rgba(255,255,255,.45)'; x.font = `400 28px ${font}`;
  x.fillText('Made offline with Discord Data Viewer', 90, STORY_H - 110);
  return { c, x, font };
}

function wrapText(x, text, left, top, width, lineH, maxLines) {
  const words = String(text).split(/\s+/); let line = '', y = top, n = 0;
  for (const w of words) {
    const t = line ? line + ' ' + w : w;
    if (x.measureText(t).width > width && line) { x.fillText(line, left, y); y += lineH; line = w; if (++n >= maxLines - 1) break; }
    else line = t;
  }
  if (line) { let l = line; while (x.measureText(l).width > width && l.length > 3) l = l.slice(0, -2); x.fillText(l === line ? l : l + '…', left, y); y += lineH; }
  return y;
}

function rowsBlock(x, font, rows, top) {
  let y = top;
  for (const [k, v] of rows) {
    x.fillStyle = 'rgba(255,255,255,.6)'; x.font = `600 34px ${font}`; x.fillText(k.toUpperCase(), 90, y);
    x.fillStyle = '#fff'; x.font = `600 62px ${font}`;
    let t = String(v); while (x.measureText(t).width > STORY_W - 180 && t.length > 4) t = t.slice(0, -2);
    x.fillText(t === String(v) ? t : t + '…', 90, y + 46);
    y += 170;
  }
}

function storyCards(r, reacts, includeNames) {
  const cards = [];
  { // 1 cover
    const { c, x, font } = storyCanvas(0, `My ${r.year} on Discord`, '');
    x.fillStyle = '#fff'; x.font = `800 230px ${font}`; x.fillText(fmt.num(r.messages.n), 80, 520);
    x.font = `500 64px ${font}`; x.fillStyle = 'rgba(255,255,255,.85)'; x.fillText('messages sent', 90, 790);
    rowsBlock(x, font, [['Active days', fmt.num(r.messages.active_days)], ['Longest streak', `${fmt.num(r.streak.days)} days`],
      ['Busiest month', r.busiest_month ? MONTH(r.busiest_month.period) : '–']], 1000);
    cards.push(['cover', c]);
  }
  { // 2 peak hour
    const hrs = r.hours || [];
    const peak = r.busiest_hour ?? 0;
    const { c, x, font } = storyCanvas(1, 'When I write', `Most messages around ${String(peak).padStart(2, '0')}:00`);
    const max = Math.max(1, ...hrs), base = 1500, top = 650, bw = (STORY_W - 180) / 24;
    hrs.forEach((v, i) => {
      const hgt = (base - top) * v / max;
      x.fillStyle = i === peak ? '#fff' : 'rgba(255,255,255,.4)';
      x.beginPath(); x.roundRect(90 + i * bw + 4, base - hgt, bw - 8, Math.max(hgt, 2), [8, 8, 0, 0]); x.fill();
    });
    x.fillStyle = 'rgba(255,255,255,.7)'; x.font = `500 32px ${font}`;
    [0, 6, 12, 18].forEach(hh => x.fillText(String(hh).padStart(2, '0') + ':00', 90 + hh * bw, base + 20));
    x.fillStyle = '#fff'; x.font = `600 54px ${font}`;
    x.fillText(`Favourite day: ${r.busiest_weekday || '–'}`, 90, base + 120);
    cards.push(['peak-hour', c]);
  }
  { // 3 words
    const { c, x, font } = storyCanvas(2, 'My words', r.top_words[0] ? `“${r.top_words[0].word}”` : 'My words');
    let y = 560;
    r.top_words.slice(1, 7).forEach((w, i) => {
      x.fillStyle = 'rgba(255,255,255,.55)'; x.font = `600 44px ${font}`; x.fillText(String(i + 2), 90, y + 8);
      x.fillStyle = '#fff'; x.font = `600 64px ${font}`; x.fillText(w.word, 170, y);
      x.fillStyle = 'rgba(255,255,255,.6)'; x.font = `500 40px ${font}`; const t = '×' + fmt.num(w.n); x.fillText(t, STORY_W - 90 - x.measureText(t).width, y + 14);
      y += 110;
    });
    const em = r.top_emoji.filter(e => !e.emoji.startsWith(':')).slice(0, 6).map(e => e.emoji).join('  ');
    const re = (reacts.rows || []).filter(e => !e.custom).slice(0, 6).map(e => e.emoji).join('  ');
    rowsBlock(x, font, [['Emoji', em || '–'], ['Reactions', re || '–']], Math.max(y + 60, 1330));
    cards.push(['words', c]);
  }
  if (includeNames && r.top_conversations.length) { // 4 people (only when you allow names)
    const { c, x, font } = storyCanvas(3, 'Who I talked to most', r.top_conversations[0].name);
    let y = 700;
    r.top_conversations.slice(0, 5).forEach((t, i) => {
      x.fillStyle = 'rgba(255,255,255,.55)'; x.font = `600 44px ${font}`; x.fillText(String(i + 1), 90, y + 8);
      x.fillStyle = '#fff'; x.font = `600 58px ${font}`;
      let n = t.name; while (x.measureText(n).width > STORY_W - 520 && n.length > 4) n = n.slice(0, -2);
      x.fillText(n === t.name ? n : n + '…', 170, y);
      x.fillStyle = 'rgba(255,255,255,.6)'; x.font = `500 40px ${font}`; const v = fmt.num(t.n); x.fillText(v, STORY_W - 90 - x.measureText(v).width, y + 12);
      y += 150;
    });
    cards.push(['people', c]);
  }
  { // 5 beyond messages
    const a = r.activity;
    const { c, x, font } = storyCanvas(4, 'Beyond messages', `${fmt.num(a.voice_hours)} hours in voice`);
    rowsBlock(x, font, [['Calls started', fmt.num(a.calls)], ['Reactions added', fmt.num(a.reactions)], ['App opens', fmt.num(a.app_opens)],
      ['Streams', fmt.num(a.streams)], ['Most seen game', r.top_game ? `${r.top_game.name}` : '–']], 600);
    cards.push(['beyond', c]);
  }
  return cards;
}

function openStories(r, reacts, includeNames) {
  const cards = storyCards(r, reacts, includeNames);
  const save = (name, c) => c.toBlob(b => download(`discord-${r.year}-${name}.png`, b));
  const body = h('div.story-grid', cards.map(([name, c]) => {
    const img = h('img', { src: c.toDataURL('image/png'), alt: name, style: { width: '100%', borderRadius: '10px', display: 'block' } });
    return h('div', img, h('button.btn.small', { style: { marginTop: '6px' }, onclick: () => save(name, c) }, 'Download'));
  }));
  openDrawer('Story cards', h('div', h('div.small.muted', { style: { marginBottom: '10px' } },
    includeNames ? 'Includes the names of your top conversations.' : 'No names of people or conversations are on these cards. Tick “Include top conversation” to add a card with them.'), body),
    [h('button.btn.small.primary', { onclick: () => cards.forEach(([n, c], i) => setTimeout(() => save(n, c), i * 300)) }, 'Download all')]);
}

async function render(route, { content }) {
  const { years } = await getYears();
  const withMsgs = years.filter(y => y.messages);
  if (!withMsgs.length) { setHead('Year in review'); content.replaceChildren(page(note('No messages in this package, so there is nothing to recap.', true))); return; }
  const year = route.params.year || withMsgs[withMsgs.length - 1].year;
  const [r, reacts] = await Promise.all([api('recap', { year }), api('reactions', { year, limit: 10 }).catch(() => ({ rows: [] }))]);
  const m = r.messages;
  setHead(`Your ${year}`, 'Year in review – every card links to the messages behind it');
  const yrange = { from: `${year}-01-01`, to: `${year}-12-31` };
  const mrange = p => { const [y, mo] = p.split('-').map(Number); return { from: p + '-01', to: `${p}-${String(new Date(y, mo, 0).getDate()).padStart(2, '0')}` }; };
  const names = h('input', { type: 'checkbox' });
  const shareBtn = h('button.btn.primary', { onclick: () => shareImage(r, names.checked), title: 'Download a summary picture (PNG) to share' }, 'Download share card');
  const storiesBtn = h('button.btn', { onclick: () => openStories(r, reacts, names.checked), title: 'Phone-sized cards (1080 × 1920), one topic each' }, 'Story cards');
  const prevYear = withMsgs.find(y => Number(y.year) === Number(year) - 1);
  const delta = prevYear ? Math.round(((m.n - prevYear.messages) / prevYear.messages) * 100) : null;

  const stories = [
    storyCard('Messages sent', fmt.num(m.n), delta === null ? `${fmt.num(m.channels)} conversations` : `${delta >= 0 ? '+' : ''}${delta}% vs ${Number(year) - 1}`, href('messages', 'stats', { ...yrange, bucket: 'month' }), 'var(--series-1)'),
    storyCard('Active days', fmt.num(m.active_days), `${fmt.dec(m.per_active_day)} messages on an active day`, href('messages', 'stats', { ...yrange, year })),
    storyCard('Longest streak', `${fmt.num(r.streak.days)} days`, r.streak.start ? `${fmt.day(r.streak.start)} – ${fmt.day(r.streak.end)}` : '', r.streak.start ? href('messages', 'stats', { from: r.streak.start, to: r.streak.end, bucket: 'day' }) : null, 'var(--series-3)'),
    r.busiest_month ? storyCard('Busiest month', MONTH(r.busiest_month.period), `${fmt.num(r.busiest_month.value)} messages`, href('messages', 'stats', { ...mrange(r.busiest_month.period), bucket: 'day' }), 'var(--series-2)') : null,
    r.busiest_day ? storyCard('Busiest day', fmt.day(r.busiest_day.d), `${fmt.num(r.busiest_day.n)} messages – click to read them`, href('messages', 'search', { from: r.busiest_day.d, to: r.busiest_day.d, sort: 'oldest' })) : null,
    storyCard('Favourite time', `${r.busiest_weekday || '–'}s`, `most messages around ${String(r.busiest_hour ?? 0).padStart(2, '0')}:00`, href('messages', 'stats', yrange), 'var(--series-7)'),
    storyCard('Average message', `${fmt.dec(m.avg_len)} chars`, `${fmt.compact(m.words)} words · ${fmt.num(m.atts)} attachments`, href('messages', 'attachments', yrange)),
    storyCard('New conversations', fmt.num(r.new_conversations), `servers joined: ${fmt.num(r.servers_joined)} · left: ${fmt.num(r.servers_left)}`, href('messages', 'browse')),
  ].filter(Boolean);

  const topConv = card('Who you talked to most', 'Click to open the chat', h('ol.rank', r.top_conversations.map(c =>
    h('li', h('a', { href: href('messages', 'browse', { channel: c.channel_id, date: yrange.from }) }, c.name), h('span.muted', ` ${c.where} · ${fmt.num(c.n)} messages`)))),
    r.top_servers.length ? h('div.small.muted', { style: { marginTop: '8px' } }, 'Top server: ', h('a', { href: href('messages', 'stats', { guild: r.top_servers[0].guild_key, ...yrange }) }, r.top_servers[0].name), ` (${fmt.num(r.top_servers[0].n)} messages)`) : null);
  const vocab = card('Your words & emoji', 'Click a word to find it', h('div.chips', r.top_words.map(w => h('a.chip', { href: href('messages', 'search', { q: w.word, ...yrange }) }, `${w.word} ×${fmt.num(w.n)}`))),
    h('div.chips', { style: { marginTop: '10px', fontSize: '20px' } }, r.top_emoji.map(e => h('span.chip', { style: { fontSize: e.emoji.startsWith(':') ? '12px' : '18px' }, title: `${fmt.num(e.n)} times` }, e.emoji))),
    reacts.rows.length ? [h('div.small.muted', { style: { marginTop: '12px' } }, 'Your reactions'),
      h('div.chips', { style: { marginTop: '4px' } }, reacts.rows.map(e => h('a.chip', { href: href('activity', 'events', { types: 'add_reaction', from: `${year}-01-01`, to: `${year}-12-31` }), title: `${fmt.num(e.n)} times`, style: { fontSize: e.custom ? '12px' : '18px' } }, e.emoji, h('span.small.muted', ` ×${fmt.num(e.n)}`))))] : null);
  const a = r.activity;
  const act = tiles([
    { label: 'App opens', value: fmt.num(a.app_opens) }, { label: 'Sessions', value: fmt.num(a.sessions) },
    { label: 'Hours in voice', value: fmt.num(a.voice_hours) }, { label: 'Calls started', value: fmt.num(a.calls) },
    { label: 'Streams watched / shared', value: fmt.num(a.streams) }, { label: 'Reactions added', value: fmt.num(a.reactions) },
    { label: 'Spotify listen-alongs', value: fmt.num(a.spotify) }, { label: 'Edited / deleted', value: `${fmt.num(a.edits)} / ${fmt.num(a.deletes)}` },
    r.top_game ? { label: 'Most seen game', value: r.top_game.name, sub: `${r.top_game.days} days` } : null,
  ]);
  const first = r.first_message ? card('Your first message of the year', `${fmt.datetime(r.first_message.ts, r.first_message.tz)} · ${r.first_message.channel || ''}`,
    h('blockquote.quote', r.first_message.content),
    h('a.btn.small', { href: href('messages', 'browse', { channel: r.first_message.channel_id, around: r.first_message.id }) }, 'Show in conversation')) : null;

  content.replaceChildren(page(
    h('div.recap-hero', h('div', h('div.kicker', 'Discord, year in review'), h('div.hero', year)),
      h('div.recap-actions', h('label.check', names, 'Include top conversation on the card'), shareBtn, storiesBtn)),
    h('div.stories', stories),
    h('div.grid.c2', { style: { marginTop: '14px', alignItems: 'start' } }, topConv, vocab),
    h('div', { style: { height: '14px' } }),
    timeCard({ title: `Messages per month in ${year}`, desc: 'Click a month to zoom in', payload: r.months, valueLabel: 'Messages', onClick: d => go('messages', 'stats', { ...mrange(d.period), bucket: 'day' }) }),
    h('div.section-title', h('h2', 'Beyond messages'), h('span.muted.small', 'From the activity logs for the same year')),
    act,
    first));
}

export default { id: 'recap', label: 'Year in review', sideTitle: 'Year in review', sidebar, render };
