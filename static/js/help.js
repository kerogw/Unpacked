// Hover help: one shared tooltip for elements with data-gloss (a glossary key) or data-tip (plain
// text). It works with the mouse, keyboard focus and a tap or click on the (i) icon.
import { h } from './util.js';
import { GLOSSARY, SOURCES } from './glossary.js';

export function gloss(key) {
  const g = GLOSSARY[key];
  if (!g) return null;
  return { text: g[0], sources: [].concat(g[1] || []).map(s => SOURCES[s] && SOURCES[s][0]).filter(Boolean) };
}

/** A small (i) icon that explains `key`. Returns null for an unknown key, so callers can pass it straight to h(). */
export function info(key) {
  const g = gloss(key);
  if (!g) return null;
  return h('span.info', { tabindex: 0, role: 'button', 'aria-label': 'What is this? ' + g.text, dataset: { gloss: key } }, 'i');
}

/** Attributes that make any element explain `key` on hover, e.g. h('span.chip', helpAttrs('nitro'), 'Nitro'). */
export const helpAttrs = (key, extra) => (GLOSSARY[key] ? { 'data-gloss': key, ...(extra ? { 'data-tip': extra } : {}) } : (extra ? { 'data-tip': extra } : {}));

export function installHelp() {
  const tip = h('div.help-tip', { role: 'tooltip', id: 'help-tip' });
  tip.hidden = true;
  document.body.append(tip);
  let cur = null;

  function show(el) {
    const g = el.dataset.gloss ? gloss(el.dataset.gloss) : null;
    const extra = el.dataset.tip;
    if (!g && !extra) return hide();
    tip.replaceChildren(...[
      g ? h('div', g.text) : null,
      extra ? h('div' + (g ? '.extra' : ''), extra) : null,
      g && g.sources.length ? h('div.src', 'Source: ' + g.sources.join(' · ')) : null,
    ].filter(Boolean));  // the DOM's replaceChildren would print a null as the text "null"
    tip.hidden = false;
    const r = el.getBoundingClientRect(), t = tip.getBoundingClientRect();
    const left = Math.min(Math.max(8, r.left + r.width / 2 - t.width / 2), innerWidth - t.width - 8);
    let top = r.bottom + 8;
    if (top + t.height > innerHeight - 8) top = r.top - t.height - 8;
    tip.style.left = left + 'px';
    tip.style.top = Math.max(8, top) + 'px';
    if (cur && cur !== el) cur.removeAttribute('aria-describedby');
    cur = el;
    el.setAttribute('aria-describedby', 'help-tip');
  }
  function hide() {
    tip.hidden = true;
    if (cur) cur.removeAttribute('aria-describedby');
    cur = null;
  }
  const target = e => (e.target instanceof Element ? e.target.closest('[data-gloss],[data-tip]') : null);

  document.addEventListener('mouseover', e => { const el = target(e); if (el === cur) return; if (el) show(el); else hide(); });
  document.addEventListener('focusin', e => { const el = target(e); if (el) show(el); else hide(); });
  document.addEventListener('focusout', hide);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });
  // A click on the (i) icon only explains: it must not sort a column, open a row or follow a link.
  document.addEventListener('click', e => {
    const icon = e.target instanceof Element && e.target.closest('.info');
    if (!icon) return;
    e.preventDefault();
    e.stopPropagation();
    show(icon);
  }, true);
  addEventListener('scroll', hide, true);
  addEventListener('hashchange', hide);
  addEventListener('resize', hide);
}
