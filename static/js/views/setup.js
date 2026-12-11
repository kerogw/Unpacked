// Setup: find your data package, import it (or try the demo), and manage the imported copy.
// Everything here talks only to this computer's own server.
import { h, fmt, api, apiPost, apiUrl, spinner, errorBox, toast } from '../util.js';
import { page, setHead, card, note } from '../ui.js';

const STEPS = [
  'Open Discord and go to User Settings (the gear next to your name, bottom left).',
  'Open Data & Privacy and find Request all of my data (some versions call it Request Data).',
  'If you can choose what to include, pick at least Messages. Add Activity and Account for the activity and account pages; Activity makes the download much bigger.',
  'Discord e-mails you a download link when the package is ready. It usually takes a few days, and Discord says it can take up to 30. The link expires after a while, so download it soon.',
  'Save the file (usually package.zip) on your Desktop or in Downloads. You don\'t need to unzip it. Come back here and it shows up in the list by itself.',
];

const bytes = n => {
  if (n === null || n === undefined) return '';
  const u = ['B', 'KB', 'MB', 'GB']; let i = 0;
  while (n >= 1024 && i < 3) { n /= 1024; i++; }
  return (i < 2 ? Math.round(n) : n.toFixed(1)) + ' ' + u[i];
};
const when = ms => ms ? new Date(ms).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '';

let pollTimer = null;
function poll(fn, ms) { clearTimeout(pollTimer); pollTimer = setTimeout(fn, ms); }

function sidebar(el) {
  const link = (id, label, glyph) => h('a.nav-item', { href: '#/setup', onclick: e => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); } },
    h('span.glyph', glyph), h('span.label', label));
  el.append(h('div.nav-sec', 'Setup & data'),
    link('setup-import', 'Import a package', '⇪'), link('setup-request', 'Get your data', '✉'),
    link('setup-privacy', 'Privacy', '🔒'), link('setup-share', 'Share with a friend', '⇄'), link('setup-manage', 'Manage', '⚙'));
}

function stepsList() {
  return h('ol.steps', STEPS.map(s => h('li', s)));
}

function logBox(lines) {
  const pre = h('pre.setup-log', (lines || []).join('\n'));
  const wrap = h('details.setup-details', h('summary', 'Show details'), pre);
  return { wrap, set(lines) { pre.textContent = (lines || []).join('\n'); pre.scrollTop = pre.scrollHeight; } };
}

// ---- import in progress ---------------------------------------------------------------------------
function progressCard(st, rerender) {
  const bar = h('div.progress', h('span'));
  const label = h('div.progress-label', 'Starting…');
  const log = logBox(st.job.log);
  const cancel = h('button.btn', { onclick: async () => { cancel.disabled = true; await apiPost('setup/cancel', {}).catch(() => {}); } }, 'Cancel');
  const el = card(st.job.demo ? 'Importing the demo package' : `Importing ${st.job.package || 'your package'}`,
    'A big package takes a few minutes the first time. You can leave this tab open; it opens the viewer by itself when it is done.',
    bar, label, h('div.setup-actions', cancel), log.wrap);
  const update = job => {
    bar.firstChild.style.width = Math.max(1, Math.round((job.frac || 0) * 1000) / 10) + '%';
    const bits = [job.label, job.extra].filter(Boolean).join(' · ');
    label.textContent = `${bits || 'Working…'}  —  ${Math.round((job.frac || 0) * 100)}%${job.eta ? '  ·  about ' + job.eta + ' left' : ''}`;
    log.set(job.log);
  };
  update(st.job);
  const tick = async () => {
    if (!document.body.contains(el)) return;
    let s;
    try { s = await api('setup/status'); } catch { return poll(tick, 1500); }
    if (s.job.running) { update(s.job); return poll(tick, 500); }
    if (s.job.result === 'ok') {
      label.textContent = 'Done. Opening the viewer…';
      bar.firstChild.style.width = '100%';
      setTimeout(() => { location.hash = '#/overview'; location.reload(); }, 600);
      return;
    }
    rerender();
  };
  poll(tick, 500);
  return el;
}

// ---- the package picker -------------------------------------------------------------------------------
function picker(st, rerender) {
  let selected = null;
  const list = h('div.pkg-list', spinner('Looking for packages on your Desktop, in Downloads and Documents…'));
  const space = h('div');
  const importBtn = h('button.btn.primary', { disabled: true, onclick: async () => {
    if (!selected) return;
    importBtn.disabled = true;
    try { await apiPost('setup/import', { path: selected.path }); rerender(); }
    catch (e) { importBtn.disabled = false; toast(e.message, 5000); }
  } }, st.db.state === 'ready' ? 'Import this package' : 'Import');
  let rows = [];

  const choose = async pkg => {
    selected = pkg;
    list.querySelectorAll('.pkg').forEach(r => r.classList.toggle('active', r.dataset.path === pkg.path));
    list.querySelectorAll('input[type=radio]').forEach(r => { r.checked = r.value === pkg.path; });
    importBtn.disabled = false;
    space.replaceChildren();
    try {
      const info = await apiPost('setup/inspect', { path: pkg.path });
      const sp = info.space;
      if (sp && !sp.ok) space.replaceChildren(note(`Not enough free disk space: importing this package needs about ${bytes(sp.need)}, and ${bytes(sp.free)} is free. Free up some space first.`, true));
      else if (sp) space.replaceChildren(h('div.small.muted', `Needs about ${bytes(sp.need)} of disk space · ${bytes(sp.free)} free`));
    } catch (e) { space.replaceChildren(note(e.message, true)); }
  };
  const row = pkg => h('label.pkg', { dataset: { path: pkg.path } },
    h('input', { type: 'radio', name: 'pkg', value: pkg.path, onchange: () => choose(pkg) }),
    h('div.pkg-main', h('b', pkg.name, pkg.is_zip ? '' : ' (unzipped folder)'), h('div.small.muted', [pkg.folder, bytes(pkg.size), when(pkg.mtime)].filter(Boolean).join(' · '))),
    pkg.demo ? h('span.pill', 'demo') : null);
  const show = pkgs => {
    rows = pkgs;
    list.replaceChildren(...(pkgs.length ? pkgs.map(row)
      : [h('div.muted.small', 'No package found on your Desktop, in Downloads or Documents. Paste its location below, or see “Get your data”.')]));
    const real = pkgs.find(p => !p.demo);
    if (real && !selected) choose(real);
  };
  const scan = () => { list.replaceChildren(spinner('Looking…')); api('setup/packages').then(d => show(d.packages)).catch(e => list.replaceChildren(errorBox(e))); };
  scan();

  const path = h('input', { type: 'text', placeholder: 'Paste where the package is, e.g. D:\\Backups\\package.zip', spellcheck: 'false' });
  const check = async () => {
    try {
      const r = await apiPost('setup/inspect', { path: path.value });
      const add = r.package ? [r.package] : r.found;
      const known = new Set(rows.map(p => p.path));
      show([...add.filter(p => !known.has(p.path)), ...rows]);
      choose(add[0]);
      path.value = '';
    } catch (e) { toast(e.message, 6000); }
  };
  path.addEventListener('keydown', e => { if (e.key === 'Enter') check(); });
  const copyTip = st.platform === 'darwin' ? 'In Finder, hold Option, right-click the file and choose Copy … as Pathname.'
    : 'In File Explorer, right-click the file (on Windows 10 hold Shift while you right-click) and choose Copy as path.';

  return card(st.db.state === 'ready' ? 'Import a different package' : 'Pick your data package',
    'The ZIP Discord e-mailed you. It is only read: never changed, moved or uploaded.',
    list,
    h('div.setup-path', path, h('button.btn', { onclick: check }, 'Use this'), h('button.btn.ghost', { onclick: scan, title: 'Look again on the Desktop, in Downloads and Documents' }, 'Search again')),
    h('div.small.muted', { style: { marginTop: '4px' } }, copyTip),
    space,
    h('div.setup-actions', importBtn));
}

// ---- page ----------------------------------------------------------------------------------------------
async function render(route, { content }) {
  clearTimeout(pollTimer);
  const rerender = () => render(route, { content: document.querySelector('#content') });
  const st = await api('setup/status');
  const db = st.db;
  setHead(st.ready ? 'Setup & data' : `Welcome to ${st.app.name}`, `${st.app.name} ${st.app.version} · runs only on this computer`);
  const parts = [];
  const demoButton = () => {
    const b = h('button.btn', { disabled: st.job.running, onclick: async () => {
      b.disabled = true;
      try { await apiPost('setup/demo', {}); rerender(); } catch (e) { b.disabled = false; toast(e.message, 5000); }
    } }, 'Try the demo');
    return b;
  };

  if (st.cloud) {
    parts.push(note(`This program is in a ${st.cloud} folder. The imported copy of your messages would be uploaded to ${st.cloud}. `
      + `Close ${st.app.name}, move the whole ${st.app.name} folder somewhere ${st.cloud} doesn't sync `
      + (st.platform === 'win32' ? `(for example C:\\${st.app.name})` : `(for example a new folder in your home folder)`)
      + `, and start it again from there.`, true));
  }

  if (st.job.running) {
    parts.push(h('div#setup-import', progressCard(st, rerender)));
  } else {
    if (st.job.result && st.job.result !== 'ok') {
      const log = logBox(st.job.log);
      parts.push(h('div.note' + (st.job.result === 'cancelled' ? '' : '.warn'), st.job.message || 'The import did not finish.', log.wrap));
    }
    if (db.state === 'ready') {
      parts.push(card(db.demo ? 'You are looking at the demo' : 'Imported',
        db.demo ? 'Everything in the demo is made up. Import your own package below whenever it arrives.' : null,
        h('div.kv-line', h('b', db.demo ? 'Demo package' : db.package_name), h('span.muted', ` · ${fmt.num(db.messages)} messages · ${fmt.num(db.events)} activity events · imported ${when(db.ingested_at)}`)),
        h('div.setup-actions', h('a.btn.primary', { href: '#/overview' }, 'Open the viewer'))));
    } else if (db.state === 'outdated') {
      parts.push(note(`This version of ${st.app.name} stores your data differently. Import your package again to open it (your package is still where it was).`, true));
    } else if (db.state === 'broken') {
      parts.push(note('The imported data can\'t be read (perhaps an import was interrupted). Import your package again.', true));
    } else {
      parts.push(h('div.setup-intro',
        h('h2', 'See your Discord data without uploading it anywhere'),
        h('p.muted', `${st.app.name} reads the data package Discord sends you and shows your messages, a year in review and what Discord logged about you. `
          + 'It runs on this computer only: nothing is sent anywhere, and it never asks for your Discord login.'),
        h('div.setup-actions', demoButton(), h('span.small.muted', 'No package yet? Look around with made-up data first.'))));
    }
    parts.push(h('div#setup-import', picker(st, rerender)));
  }

  parts.push(h('div#setup-request', card('No package yet? Request it from Discord', 'It\'s free and takes a few clicks. While you wait, try the demo: made-up data that shows what you\'ll see.',
    stepsList(), h('div.setup-actions', demoButton()))));

  parts.push(h('div#setup-privacy', card('Your privacy', null, h('ul.plain',
    h('li', 'Your package is only read. It is never changed, moved or uploaded.'),
    h('li', `The imported copy is saved in the data folder inside the ${st.app.name} folder, on this computer.`),
    h('li', 'Nothing is sent anywhere: the page blocks every connection except to this computer. No account, no login, no Discord token.'),
    h('li', 'E-mail, phone, IP addresses and similar details are blurred on screen until you click them.'),
    h('li', 'Attachments are links to Discord\'s servers. They load only if you click one.')))));

  parts.push(h('div#setup-share', card(`Give ${st.app.name} to a friend`, 'A ZIP of the program only: none of your messages, your imported data or your package.',
    h('div.setup-actions', h('a.btn', { href: apiUrl('setup/share'), download: '' }, 'Download a copy to share')),
    h('div.small.muted', 'Don\'t zip up this folder yourself once you have imported something: the data folder holds all your messages.'))));

  const del = h('button.btn', { disabled: st.job.running || db.state === 'none', onclick: async () => {
    if (!confirm(`Delete the imported copy of your data from this computer?\n\nThis removes the data folder's contents: the database, names you gave people and the demo. Your package ZIP is not touched, so you can import it again at any time.`)) return;
    del.disabled = true;
    try { await apiPost('setup/delete', { confirm: 'delete' }); toast('Imported data deleted'); location.hash = '#/setup'; location.reload(); }
    catch (e) { del.disabled = false; toast(e.message, 6000); }
  } }, 'Delete imported data…');
  const stop = h('button.btn', { onclick: async () => {
    if (!confirm(`Stop ${st.app.name}? You can start it again with start.bat (start.command on a Mac).`)) return;
    await apiPost('setup/stop', {}).catch(() => {});
    document.body.classList.add('setup-only');
    document.querySelector('#content').replaceChildren(page(card(`${st.app.name} has stopped`, null, h('p', 'You can close this tab now.'))));
  } }, `Stop ${st.app.name}`);
  parts.push(h('div#setup-manage', card('Manage', `Program folder: ${st.program_folder}`, h('div.setup-actions', del, stop))));

  content.replaceChildren(page(h('div.setup', parts)));
}

export default { id: 'setup', label: 'Setup & data', sideTitle: 'Setup & data', sidebar, render };
