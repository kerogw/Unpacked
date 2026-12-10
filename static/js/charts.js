// Canvas charts (columns/area over time, stacked columns, horizontal bars, hour x weekday heatmap).
// Written for this app: thin marks, hairline grid, hover tooltips, PNG + CSV export, table view.
import { h, fmt, periodLabel, download, toCSV, slug, esc } from './util.js';

const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
export const seriesColors = () => [1, 2, 3, 4, 5, 6, 7, 8].map(i => css(`--series-${i}`));
const OTHER = '#6d7079';
const FONT = '12px ' + (css('--font') || 'system-ui, sans-serif');
// sequential blue ramp for heatmaps (dark surface: low = deep blue, high = light blue)
const SEQ = ['#18324f', '#1b4d8a', '#1d5fa8', '#2370cd', '#338ced', '#519ced', '#6aabf1', '#84b9f3', '#9dc8f7', '#cce3fd'];
const ZERO_CELL = '#232428';

// ---- tooltip -----------------------------------------------------------------
let tipEl = null;
export function showTip(html, x, y) {
  if (!tipEl) { tipEl = h('div.tooltip'); document.body.append(tipEl); }
  tipEl.innerHTML = html;
  tipEl.style.display = 'block';
  const r = tipEl.getBoundingClientRect();
  let left = x + 14, top = y + 14;
  if (left + r.width > window.innerWidth - 8) left = x - r.width - 14;
  if (top + r.height > window.innerHeight - 8) top = y - r.height - 14;
  tipEl.style.left = Math.max(4, left) + 'px';
  tipEl.style.top = Math.max(4, top) + 'px';
}
export function hideTip() { if (tipEl) tipEl.style.display = 'none'; }

// ---- scales ------------------------------------------------------------------
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}
function ticks(max, n = 4) {
  if (!(max > 0)) return [0, 1];
  const step = niceStep(max / n);
  const out = [];
  for (let v = 0; v < max + step * 0.999 && out.length < 14; v += step) out.push(+v.toPrecision(12));
  return out;
}
function hexToRgb(hex) { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function rampColor(t) {
  t = Math.max(0, Math.min(1, t)) * (SEQ.length - 1);
  const i = Math.floor(t), f = t - i;
  if (i >= SEQ.length - 1) return SEQ[SEQ.length - 1];
  const a = hexToRgb(SEQ[i]), b = hexToRgb(SEQ[i + 1]);
  return `rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * f)).join(',')})`;
}
function roundTop(c, x, y, w, hgt, r) {
  r = Math.min(r, w / 2, hgt);
  c.beginPath();
  c.moveTo(x, y + hgt); c.lineTo(x, y + r); c.quadraticCurveTo(x, y, x + r, y);
  c.lineTo(x + w - r, y); c.quadraticCurveTo(x + w, y, x + w, y + r); c.lineTo(x + w, y + hgt);
  c.closePath(); c.fill();
}
function roundRight(c, x, y, w, hgt, r) {
  r = Math.min(r, hgt / 2, w);
  c.beginPath();
  c.moveTo(x, y); c.lineTo(x + w - r, y); c.quadraticCurveTo(x + w, y, x + w, y + r);
  c.lineTo(x + w, y + hgt - r); c.quadraticCurveTo(x + w, y + hgt, x + w - r, y + hgt); c.lineTo(x, y + hgt);
  c.closePath(); c.fill();
}
function ellipsize(c, text, max) {
  text = String(text ?? '');
  if (c.measureText(text).width <= max) return text;
  let lo = 0, hi = text.length;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (c.measureText(text.slice(0, mid) + '…').width <= max) lo = mid; else hi = mid - 1; }
  return text.slice(0, lo) + '…';
}

// ---- base --------------------------------------------------------------------
class Base {
  constructor(opts) {
    this.opts = opts;
    this.el = h('div.chart');
    this.canvas = h('canvas', { role: 'img', 'aria-label': opts.title || 'chart' });
    this.el.append(this.canvas);
    this.ctx = this.canvas.getContext('2d');
    this.hover = null;
    this.lastW = 0;
    this.ro = new ResizeObserver(() => {
      const w = this.el.clientWidth;
      if (w && w !== this.lastW) { cancelAnimationFrame(this.raf); this.raf = requestAnimationFrame(() => this.draw()); }
    });
    this.ro.observe(this.el);
    this.canvas.addEventListener('mousemove', e => this.move(e));
    this.canvas.addEventListener('mouseleave', () => { this.hover = null; hideTip(); this.draw(); });
    this.canvas.addEventListener('click', e => this.click?.(e));
  }
  update(opts) { this.opts = { ...this.opts, ...opts }; this.hover = null; this.draw(); }
  draw() {
    const w = this.el.clientWidth;
    if (!w) return;
    this.lastW = w;
    const hgt = this.height(w);
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(hgt * dpr);
    this.canvas.style.height = hgt + 'px';
    const c = this.ctx;
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, w, hgt);
    c.font = FONT;
    c.textBaseline = 'middle';
    this.w = w; this.h = hgt;
    this.render(c, w, hgt);
  }
  pos(e) { const r = this.canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  legendItems() { return []; }
  toPNG(title, subtitle) {
    const pad = 20, scale = 2;
    const legend = this.legendItems();
    const headH = (title ? 26 : 0) + (subtitle ? 18 : 0) + (legend.length ? 22 : 0) + (title ? 8 : 0);
    const W = this.w + pad * 2, H = this.h + headH + pad * 2;
    const out = document.createElement('canvas');
    out.width = W * scale; out.height = H * scale;
    const c = out.getContext('2d');
    c.scale(scale, scale);
    c.fillStyle = css('--bg-1'); c.fillRect(0, 0, W, H);
    let y = pad;
    c.textBaseline = 'top';
    if (title) { c.fillStyle = css('--ink-1'); c.font = '600 15px ' + css('--font'); c.fillText(title, pad, y); y += 24; }
    if (subtitle) { c.fillStyle = css('--ink-2'); c.font = FONT; c.fillText(subtitle, pad, y); y += 18; }
    if (legend.length) {
      let x = pad; c.font = FONT;
      for (const [name, color] of legend) {
        c.fillStyle = color; c.fillRect(x, y + 3, 10, 10);
        c.fillStyle = css('--ink-2'); c.fillText(name, x + 14, y + 1);
        x += 24 + c.measureText(name).width;
      }
      y += 22;
    }
    if (title) y += 8;
    c.drawImage(this.canvas, pad, y, this.w, this.h);
    out.toBlob(b => download(slug(title || 'chart') + '.png', b));
  }
}

// ---- columns over time (or categories), single or stacked ----------------------
export class Columns extends Base {
  height() { return this.opts.height || 230; }
  series() { return this.opts.series || null; }
  colors() {
    const pal = seriesColors();
    const s = this.series();
    if (!s) return [this.opts.color || pal[0]];
    return s.map((name, i) => name === 'Other' ? OTHER : (this.opts.colors?.[i] || pal[i % pal.length]));
  }
  legendItems() { const s = this.series(); return s && s.length > 1 ? s.map((n, i) => [n, this.colors()[i]]) : []; }
  total(d) { const s = this.series(); return s ? s.reduce((a, k) => a + (+d.value?.[k] || +d[k] || 0), 0) : (+d.value || 0); }
  val(d, k) { return +(d.value?.[k] ?? d[k] ?? 0); }
  render(c, w, hgt) {
    const data = this.opts.data || [];
    const n = data.length;
    if (!n) { c.fillStyle = css('--ink-2'); c.textAlign = 'center'; c.fillText('No data for this selection', w / 2, hgt / 2); return; }
    const totals = data.map(d => this.total(d));
    const max = Math.max(0, ...totals);
    const tk = ticks(max);
    const top = tk[tk.length - 1] || 1;
    const yf = this.opts.yFormat || (top >= 10000 ? fmt.compact : fmt.num);
    const padL = Math.max(...tk.map(t => c.measureText(yf(t)).width)) + 12;
    const padR = 10, padT = 10, padB = 26;
    const pw = w - padL - padR, ph = hgt - padT - padB;
    this.geom = { padL, padT, pw, ph, band: pw / n, n };
    // grid + y labels
    c.lineWidth = 1;
    c.textAlign = 'right';
    for (const t of tk) {
      const y = Math.round(padT + ph - (t / top) * ph) + 0.5;
      c.strokeStyle = t === 0 ? css('--axis') : css('--grid');
      c.beginPath(); c.moveTo(padL, y); c.lineTo(w - padR, y); c.stroke();
      c.fillStyle = css('--ink-2'); c.fillText(yf(t), padL - 6, y);
    }
    const band = pw / n;
    const cols = this.colors();
    const asArea = !this.series() && !this.opts.categories && n > 160;
    if (this.hover !== null && !asArea) {
      c.fillStyle = 'rgba(255,255,255,0.05)';
      c.fillRect(padL + this.hover * band, padT, band, ph);
    }
    if (asArea) {
      const pts = data.map((d, i) => [padL + (i + 0.5) * band, padT + ph - (totals[i] / top) * ph]);
      c.beginPath(); c.moveTo(pts[0][0], padT + ph);
      for (const [x, y] of pts) c.lineTo(x, y);
      c.lineTo(pts[pts.length - 1][0], padT + ph); c.closePath();
      c.globalAlpha = 0.14; c.fillStyle = cols[0]; c.fill(); c.globalAlpha = 1;
      c.beginPath(); pts.forEach(([x, y], i) => i ? c.lineTo(x, y) : c.moveTo(x, y));
      c.strokeStyle = cols[0]; c.lineWidth = 2; c.lineJoin = 'round'; c.lineCap = 'round'; c.stroke();
      if (this.hover !== null) {
        const [x, y] = pts[this.hover];
        c.strokeStyle = css('--axis'); c.lineWidth = 1; c.beginPath(); c.moveTo(Math.round(x) + 0.5, padT); c.lineTo(Math.round(x) + 0.5, padT + ph); c.stroke();
        c.fillStyle = css('--bg-1'); c.beginPath(); c.arc(x, y, 6, 0, Math.PI * 2); c.fill();
        c.fillStyle = cols[0]; c.beginPath(); c.arc(x, y, 4, 0, Math.PI * 2); c.fill();
      }
    } else {
      const gap = band > 6 ? 2 : band > 3 ? 1 : 0;
      const bw = Math.max(1, Math.min(24, band - gap));
      const s = this.series();
      data.forEach((d, i) => {
        const x = padL + i * band + (band - bw) / 2;
        if (!s) {
          const bh = (totals[i] / top) * ph;
          if (bh <= 0) return;
          c.fillStyle = cols[0];
          if (bw >= 8 && bh >= 4) roundTop(c, x, padT + ph - bh, bw, bh, 4); else c.fillRect(x, padT + ph - bh, bw, bh);
        } else {
          let y = padT + ph;
          const segs = s.map((k, j) => [j, this.val(d, k)]).filter(([, v]) => v > 0);
          segs.forEach(([j, v], idx) => {
            const bh = (v / top) * ph;
            const last = idx === segs.length - 1;
            const drawH = Math.max(0, bh - (last ? 0 : (bh > 3 ? 2 : 0)));
            c.fillStyle = cols[j];
            if (last && bw >= 8 && drawH >= 4) roundTop(c, x, y - bh, bw, drawH, 4); else c.fillRect(x, y - bh + (bh - drawH), bw, drawH);
            y -= bh;
          });
        }
      });
    }
    // x labels
    c.fillStyle = css('--ink-2');
    c.textAlign = 'center';
    const labels = this.opts.categories ? this.catLabels(c, data, band) : this.timeLabels(c, data, band, pw);
    let lastRight = -Infinity;
    for (const [i, text] of labels) {
      const x = padL + (i + 0.5) * band;
      const tw = c.measureText(text).width;
      const left = Math.max(padL, Math.min(x - tw / 2, w - padR - tw));
      if (left < lastRight + 8) continue;
      c.textAlign = 'left';
      c.fillText(text, left, padT + ph + 14);
      lastRight = left + tw;
    }
  }
  catLabels(c, data, band) {
    const labs = data.map(d => String(d.label ?? d.period));
    const maxW = Math.max(...labs.map(l => c.measureText(l).width));
    const k = Math.max(1, Math.ceil((maxW + 10) / band));
    return labs.map((l, i) => [i, l]).filter(([i]) => i % k === 0);
  }
  timeLabels(c, data, band, pw) {
    const b = this.opts.bucket || 'month';
    const per = data.map(d => String(d.period));
    if (b === 'year') return per.map((p, i) => [i, p]);
    const monthIdx = [], yearIdx = [];
    per.forEach((p, i) => {
      if (i === 0 || per[i - 1].slice(0, 7) !== p.slice(0, 7)) monthIdx.push(i);
      if (i === 0 || per[i - 1].slice(0, 4) !== p.slice(0, 4)) yearIdx.push(i);
    });
    const mon = p => new Date(p.slice(0, 7) + '-01T00:00:00').toLocaleDateString(undefined, { month: 'short' });
    if (b === 'day' && monthIdx.length <= 2 && per.length <= 62) {
      const k = Math.max(1, Math.ceil(60 / band));
      return per.map((p, i) => [i, new Date(p + 'T00:00:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric' })]).filter(([i]) => i % k === 0);
    }
    if (monthIdx.length > 1 && pw / monthIdx.length >= 52) {
      return monthIdx.map(i => [i, mon(per[i]) + (per[i].slice(5, 7) === '01' || i === monthIdx[0] ? ' ' + per[i].slice(0, 4) : '')]);
    }
    const perYear = pw / Math.max(1, yearIdx.length);
    const k = perYear >= 40 ? 1 : perYear >= 20 ? 2 : 5;
    return yearIdx.filter((_, j) => j % k === 0).map(i => [i, per[i].slice(0, 4)]);
  }
  move(e) {
    if (!this.geom) return;
    const [x, y] = this.pos(e);
    const { padL, band, n } = this.geom;
    const i = Math.floor((x - padL) / band);
    if (i < 0 || i >= n) { if (this.hover !== null) { this.hover = null; hideTip(); this.draw(); } return; }
    if (i !== this.hover) { this.hover = i; this.draw(); }
    const d = this.opts.data[i];
    const label = this.opts.categories ? (d.label ?? d.period) : periodLabel(d.period, this.opts.bucket);
    const f = this.opts.format || fmt.num;
    let html = `<b>${esc(label)}</b>`;
    const s = this.series();
    if (s) {
      const cols = this.colors();
      for (let j = s.length - 1; j >= 0; j--) {
        const v = this.val(d, s[j]);
        if (!v) continue;
        html += `<div class="row"><span><i style="background:${cols[j]}"></i>${esc(s[j])}</span><span>${esc(f(v))}</span></div>`;
      }
      html += `<div class="row"><span>Total</span><span>${esc(f(this.total(d)))}</span></div>`;
    } else {
      html += `<div class="row"><span>${esc(this.opts.valueLabel || 'Value')}</span><span>${esc(f(this.total(d)))}</span></div>`;
    }
    if (this.opts.onClick) html += `<div class="muted small">Click to drill down</div>`;
    showTip(html, e.clientX, e.clientY);
    this.canvas.style.cursor = this.opts.onClick ? 'pointer' : 'default';
  }
  click() { if (this.hover !== null && this.opts.onClick) this.opts.onClick(this.opts.data[this.hover], this.hover); }
}

// ---- horizontal bars -----------------------------------------------------------
export class HBars extends Base {
  rowH() { return this.opts.rowHeight || 26; }
  height() { return Math.max(40, (this.opts.rows || []).length * this.rowH() + 8); }
  render(c, w) {
    const rows = this.opts.rows || [];
    if (!rows.length) { c.fillStyle = css('--ink-2'); c.textAlign = 'center'; c.fillText('No data for this selection', w / 2, 20); return; }
    const f = this.opts.format || fmt.num;
    const max = Math.max(...rows.map(r => +r.value || 0), 0) || 1;
    const labelW = Math.min(w * (this.opts.labelShare || 0.36), Math.max(...rows.map(r => c.measureText(String(r.label)).width)) + 8);
    const valW = Math.max(...rows.map(r => c.measureText(f(r.value)).width)) + 10;
    const x0 = labelW + 8, bw = Math.max(10, w - x0 - valW);
    const rh = this.rowH(), barH = Math.min(14, rh - 8);
    this.geom = { rh, n: rows.length };
    const color = this.opts.color || seriesColors()[0];
    rows.forEach((r, i) => {
      const yMid = 4 + i * rh + rh / 2;
      if (this.hover === i) { c.fillStyle = 'rgba(255,255,255,0.05)'; c.fillRect(0, 4 + i * rh, w, rh); }
      c.fillStyle = css('--ink-1'); c.textAlign = 'left';
      c.fillText(ellipsize(c, r.label, labelW - 4), 0, yMid);
      const len = (Math.max(0, +r.value || 0) / max) * bw;
      c.fillStyle = r.color || color;
      if (len > 0) { if (len >= 4) roundRight(c, x0, yMid - barH / 2, len, barH, 4); else c.fillRect(x0, yMid - barH / 2, len, barH); }
      c.fillStyle = css('--ink-2');
      c.fillText(f(r.value), x0 + len + 6, yMid);
    });
    c.strokeStyle = css('--axis'); c.lineWidth = 1;
    c.beginPath(); c.moveTo(x0 + 0.5, 4); c.lineTo(x0 + 0.5, 4 + rows.length * rh); c.stroke();
  }
  move(e) {
    if (!this.geom) return;
    const [, y] = this.pos(e);
    const i = Math.floor((y - 4) / this.geom.rh);
    if (i < 0 || i >= this.geom.n) { if (this.hover !== null) { this.hover = null; hideTip(); this.draw(); } return; }
    if (i !== this.hover) { this.hover = i; this.draw(); }
    const r = this.opts.rows[i];
    const f = this.opts.format || fmt.num;
    let html = `<b>${esc(r.title || r.label)}</b><div class="row"><span>${esc(this.opts.valueLabel || 'Value')}</span><span>${esc(f(r.value))}</span></div>`;
    if (r.sub) html += `<div class="muted">${esc(r.sub)}</div>`;
    if (this.opts.onClick) html += `<div class="muted small">Click to open</div>`;
    showTip(html, e.clientX, e.clientY);
    this.canvas.style.cursor = this.opts.onClick ? 'pointer' : 'default';
  }
  click() { if (this.hover !== null && this.opts.onClick) this.opts.onClick(this.opts.rows[this.hover]); }
}

// ---- weekday x hour heatmap --------------------------------------------------------
export class Heatmap extends Base {
  height(w) {
    const padL = 40;
    const cw = (w - padL - 8) / 24;
    this.cellH = Math.max(14, Math.min(30, cw * 0.8));
    return 7 * this.cellH + 22 + 30;
  }
  render(c, w) {
    const grid = this.opts.grid || [];
    const days = this.opts.days || ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const padL = 40, padT = 2;
    const cw = (w - padL - 8) / 24, ch = this.cellH;
    const max = Math.max(0, ...grid.flat());
    this.geom = { padL, padT, cw, ch, max };
    grid.forEach((row, d) => {
      c.fillStyle = css('--ink-2'); c.textAlign = 'left';
      c.fillText(days[d], 0, padT + d * ch + ch / 2);
      row.forEach((v, hr) => {
        c.fillStyle = v > 0 ? rampColor(v / max) : ZERO_CELL;
        const x = padL + hr * cw, y = padT + d * ch;
        c.fillRect(x + 1, y + 1, cw - 2, ch - 2);
        if (this.hover && this.hover[0] === d && this.hover[1] === hr) {
          c.strokeStyle = css('--ink-1'); c.lineWidth = 2; c.strokeRect(x + 1, y + 1, cw - 2, ch - 2);
        }
      });
    });
    c.fillStyle = css('--ink-2'); c.textAlign = 'center';
    for (let hr = 0; hr < 24; hr += (cw < 22 ? 3 : 2)) c.fillText(String(hr).padStart(2, '0'), padL + hr * cw + cw / 2, padT + 7 * ch + 11);
    // scale legend
    const ly = padT + 7 * ch + 30, lx = padL, lw = 160;
    const g = c.createLinearGradient(lx, 0, lx + lw, 0);
    SEQ.forEach((col, i) => g.addColorStop(i / (SEQ.length - 1), col));
    c.fillStyle = ZERO_CELL; c.fillRect(lx, ly - 4, 12, 8);
    c.fillStyle = g; c.fillRect(lx + 16, ly - 4, lw, 8);
    c.fillStyle = css('--ink-2'); c.textAlign = 'left';
    c.fillText(`0   …   ${fmt.num(max)} ${this.opts.label ? this.opts.label.toLowerCase() : ''} per hour slot (local time)`, lx + lw + 24, ly);
  }
  move(e) {
    if (!this.geom) return;
    const [x, y] = this.pos(e);
    const { padL, padT, cw, ch } = this.geom;
    const hr = Math.floor((x - padL) / cw), d = Math.floor((y - padT) / ch);
    if (hr < 0 || hr > 23 || d < 0 || d > 6) { if (this.hover) { this.hover = null; hideTip(); this.draw(); } return; }
    if (!this.hover || this.hover[0] !== d || this.hover[1] !== hr) { this.hover = [d, hr]; this.draw(); }
    const v = this.opts.grid[d][hr];
    const days = this.opts.fullDays || ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    showTip(`<b>${days[d]}, ${String(hr).padStart(2, '0')}:00–${String(hr + 1).padStart(2, '0')}:00</b><div class="row"><span>${esc(this.opts.label || 'Count')}</span><span>${fmt.num(v)}</span></div>`, e.clientX, e.clientY);
  }
}

// ---- activity calendar (one year, a square per day, Monday-first weeks) ------------------
export class Calendar extends Base {
  layout(w) {
    const padL = 30, padT = 18;
    const cell = Math.max(7, Math.min(17, Math.floor((w - padL - 4) / 54)));
    return { padL, padT, cell };
  }
  height(w) { const { padT, cell } = this.layout(w); return padT + 7 * cell + 34; }
  render(c, w) {
    const { padL, padT, cell } = this.layout(w);
    const year = Number(this.opts.year);
    const vals = new Map((this.opts.days || []).map(d => [d.period, +d.value || 0]));
    const max = Math.max(0, ...vals.values());
    const jan1 = new Date(year, 0, 1);
    const offset = (jan1.getDay() + 6) % 7; // Monday = 0
    this.cells = [];
    const monthNames = [];
    for (let d = new Date(year, 0, 1); d.getFullYear() === year; d.setDate(d.getDate() + 1)) {
      const doy = Math.round((d - jan1) / 86400000);
      const col = Math.floor((doy + offset) / 7), row = (d.getDay() + 6) % 7;
      const key = `${year}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
      const v = vals.get(key) || 0;
      const x = padL + col * cell, y = padT + row * cell;
      c.fillStyle = v > 0 ? rampColor(0.08 + 0.92 * Math.sqrt(v / max)) : ZERO_CELL;
      c.fillRect(x + 1, y + 1, cell - 2, cell - 2);
      if (this.hover === key) { c.strokeStyle = css('--ink-1'); c.lineWidth = 2; c.strokeRect(x + 1, y + 1, cell - 2, cell - 2); }
      this.cells.push({ key, x, y, v });
      if (d.getDate() === 1) monthNames.push([x, d.toLocaleDateString(undefined, { month: 'short' })]);
    }
    c.fillStyle = css('--ink-2'); c.textAlign = 'left';
    let lastR = -Infinity;
    for (const [x, name] of monthNames) { if (x > lastR + 4) { c.fillText(name, x, padT - 9); lastR = x + c.measureText(name).width; } }
    const wd = ['Mon', '', 'Wed', '', 'Fri', '', 'Sun'];
    wd.forEach((t, i) => t && c.fillText(t, 0, padT + i * cell + cell / 2));
    this.geom = { cell };
    const ly = padT + 7 * cell + 18;
    const g = c.createLinearGradient(padL + 16, 0, padL + 176, 0);
    SEQ.forEach((col, i) => g.addColorStop(i / (SEQ.length - 1), col));
    c.fillStyle = ZERO_CELL; c.fillRect(padL, ly - 4, 12, 8);
    c.fillStyle = g; c.fillRect(padL + 16, ly - 4, 160, 8);
    c.fillStyle = css('--ink-2');
    c.fillText(`0 … ${fmt.num(max)} ${(this.opts.label || 'messages').toLowerCase()} per day`, padL + 184, ly);
  }
  hit(e) {
    if (!this.cells) return null;
    const [x, y] = this.pos(e);
    const cell = this.geom.cell;
    return this.cells.find(k => x >= k.x && x < k.x + cell && y >= k.y && y < k.y + cell) || null;
  }
  move(e) {
    const k = this.hit(e);
    if (!k) { if (this.hover) { this.hover = null; hideTip(); this.draw(); } return; }
    if (this.hover !== k.key) { this.hover = k.key; this.draw(); }
    const d = new Date(k.key + 'T00:00:00').toLocaleDateString(undefined, { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
    showTip(`<b>${esc(d)}</b><div class="row"><span>${esc(this.opts.label || 'Messages')}</span><span>${fmt.num(k.v)}</span></div>` +
      (this.opts.onClick && k.v ? '<div class="muted small">Click to read that day</div>' : ''), e.clientX, e.clientY);
    this.canvas.style.cursor = this.opts.onClick && k.v ? 'pointer' : 'default';
  }
  click(e) { const k = this.hit(e); if (k && k.v && this.opts.onClick) this.opts.onClick(k.key, k.v); }
}

// ---- card with export tools ---------------------------------------------------------
/**
 * chartCard({title, desc, chart, table: {columns, rows} | () => ({columns, rows}), filename, legend:true})
 */
export function chartCard({ title, desc, chart, table, filename, tools = [] }) {
  const body = h('div');
  let tableShown = false;
  const legendEl = h('div.legend');
  const renderLegend = () => {
    legendEl.replaceChildren(...chart.legendItems().map(([name, col]) => h('span', h('i', { style: { background: col } }), name)));
    legendEl.style.marginBottom = legendEl.childElementCount ? '8px' : '0';
  };
  renderLegend();
  const getTable = () => (typeof table === 'function' ? table() : table) || { columns: [], rows: [] };
  const tblBtn = h('button.btn.small.ghost', { title: 'Show the numbers as a table', onclick: () => {
    tableShown = !tableShown;
    tblBtn.textContent = tableShown ? 'Chart' : 'Table';
    body.replaceChildren(tableShown ? simpleTable(getTable()) : chart.el);
    if (!tableShown) chart.draw();
  } }, 'Table');
  const csvBtn = h('button.btn.small.ghost', { title: 'Download the data as CSV', onclick: () => {
    const t = getTable(); download(slug(filename || title) + '.csv', toCSV(t.columns, t.rows), 'text/csv');
  } }, 'CSV');
  const pngBtn = h('button.btn.small.ghost', { title: 'Download the chart as PNG', onclick: () => chart.toPNG(title, desc) }, 'PNG');
  body.append(chart.el);
  const card = h('div.card', h('div.card-head', h('div.titles', h('h2', title), desc ? h('div.desc', desc) : null),
    h('div.card-tools', ...tools, tblBtn, csvBtn, pngBtn)), legendEl, body);
  card.chart = chart;
  card.refresh = (opts) => { chart.update(opts); renderLegend(); if (tableShown) body.replaceChildren(simpleTable(getTable())); };
  return card;
}

export function simpleTable({ columns, rows }) {
  const t = h('table.data');
  t.append(h('thead', h('tr', columns.map(c => h('th', { class: c.kind === 'num' ? 'num' : '' }, c.label)))));
  const tb = h('tbody');
  for (const r of rows.slice(0, 5000)) {
    tb.append(h('tr', columns.map(c => {
      const v = r[c.key];
      return h('td', { class: c.kind === 'num' ? 'num' : '' }, c.kind === 'num' ? fmt.num(v) : (v ?? ''));
    })));
  }
  t.append(tb);
  return h('div.table-wrap', { style: { maxHeight: '420px', overflowY: 'auto' } }, t);
}

/** Convenience: a time-series card from a server table payload {columns, rows:[{period,value}], bucket}. */
export function timeCard({ title, desc, payload, valueLabel, format, onClick, height, bucketTabs, onBucket, color }) {
  const chart = new Columns({ data: payload.rows, bucket: payload.bucket, valueLabel, format, onClick, height, color, title });
  const tools = [];
  if (bucketTabs) {
    const tabs = h('div.tabs');
    for (const b of bucketTabs) {
      tabs.append(h('button.tab' + (b === payload.bucket ? '.active' : ''), { onclick: async (e) => {
        [...tabs.children].forEach(x => x.classList.toggle('active', x === e.currentTarget));
        card.classList.add('loading-veil');
        try {
          const p = await onBucket(b);
          payload = p;
          card.refresh({ data: p.rows, bucket: p.bucket });
        } finally { card.classList.remove('loading-veil'); }
      } }, b[0].toUpperCase() + b.slice(1)));
    }
    tools.push(tabs);
  }
  const card = chartCard({ title, desc, chart, table: () => payload, tools });
  return card;
}

export function hbarCard({ title, desc, rows, valueLabel, format, onClick, table, color, labelShare }) {
  const chart = new HBars({ rows, valueLabel, format, onClick, color, labelShare, title });
  return chartCard({ title, desc, chart, table: table || { columns: [{ key: 'label', label: 'Name' }, { key: 'value', label: valueLabel || 'Value', kind: 'num' }], rows } });
}

export function heatCard({ title, desc, payload }) {
  const chart = new Heatmap({ grid: payload.grid, days: payload.days, label: payload.label, title });
  return chartCard({ title, desc, chart, table: payload });
}
