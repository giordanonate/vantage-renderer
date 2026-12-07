// Terminal build: the screen content.
// UI blocks fall in one at a time with eased motion and motion blur, then the nav items fade on.
// Each frame is computed from (frame number, params). Nothing depends on wall-clock time,
// so a scrubbed frame and an exported frame are pixel-identical.

export const EASE = {
  cubic:  u => 1 - Math.pow(1 - u, 3),
  quint:  u => 1 - Math.pow(1 - u, 5),
  expo:   u => (u >= 1 ? 1 : 1 - Math.pow(2, -10 * u)),
  linear: u => u,
};
const clamp01 = u => Math.max(0, Math.min(1, u));

// Scale each block to its slot width (aspect kept), crop to its slot height or the canvas bottom.
export function prepareBlocks(blocks, H) {
  return blocks.map(b => {
    const s = b.w / b.img.naturalWidth;
    const fullH = Math.round(b.img.naturalHeight * s);
    const h = Math.min(fullH, b.h ?? (H + 40 - b.y));
    const c = document.createElement('canvas'); c.width = b.w; c.height = h;
    const g = c.getContext('2d'); g.imageSmoothingQuality = 'high';
    g.drawImage(b.img, 0, 0, b.w, fullH);
    return { name: b.name, x: b.x, y: b.y, w: b.w, h, tex: c };
  });
}

// Drop order. Rows are grouped by top edge (within 60px).
export function orderBlocks(blocks, mode, seed) {
  const tops = [...new Set(blocks.map(b => b.y))].sort((a, b) => a - b);
  const rows = [];
  for (const t of tops) (rows.length && t - rows.at(-1).at(-1) < 60) ? rows.at(-1).push(t) : rows.push([t]);
  const row = b => rows.findIndex(r => r.includes(b.y));
  const list = [...blocks];
  if (mode === 'bottom')  list.sort((a, b) => row(b) - row(a) || a.x - b.x);
  if (mode === 'top')     list.sort((a, b) => row(a) - row(b) || a.x - b.x);
  if (mode === 'columns') list.sort((a, b) => a.x - b.x || row(b) - row(a));
  if (mode === 'random') {                       // seeded Fisher-Yates (mulberry32)
    let s = seed >>> 0;
    const rnd = () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
    for (let i = list.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [list[i], list[j]] = [list[j], list[i]]; }
  }
  return list;
}

// Timing is authored in frames at 24fps and rescaled to the export frame rate.
export function timeline(p, nBlocks, nNav) {
  const k = p.fps / 24;
  const t = { start: p.start * k, stagger: p.stagger * k, travel: p.travel * k, navGap: 2 * k, navStagger: p.navStagger * k, navFade: p.navFade * k, hold: 30 * k };
  t.navStart = t.start + t.stagger * (nBlocks - 1) + t.travel + t.navGap;
  t.total = Math.ceil(t.navStart + t.navStagger * Math.max(0, nNav - 1) + t.navFade + t.hold);
  return t;
}

// Vertical offset of block i at (fractional) frame f, or null before it enters.
export function blockOffset(b, i, f, t, p, H) {
  const u = (f - (t.start + i * t.stagger)) / t.travel;
  if (u <= 0) return null;
  const from = p.dir === 'above' ? -(b.y + b.h + 60) : (H - b.y + 60);   // fully off-frame
  return from * (1 - EASE[p.ease](clamp01(u)));
}

// Render one frame into ctx.
export function renderFrame(ctx, f, S) {
  const { W, H, p, blocks, nav, t, acc } = S;
  ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1;
  ctx.fillStyle = p.bg; ctx.fillRect(0, 0, W, H);
  const N = p.blur, a = acc.getContext('2d');
  blocks.forEach((b, i) => {
    // motion blur: average N sub-frame positions across +/-0.4 frame (scaled to the frame rate)
    const span = 0.4 * (p.fps / 24);
    const ys = [];
    for (let s = 0; s < N; s++) {
      const o = blockOffset(b, i, f + (N === 1 ? 0 : -span + 2 * span * s / (N - 1)), t, p, H);
      if (o !== null) ys.push(o);
    }
    if (!ys.length) return;
    if (Math.max(...ys) - Math.min(...ys) < 0.5) { ctx.drawImage(b.tex, b.x, Math.round(b.y + ys[0])); return; }
    // accumulate premultiplied samples additively, then composite the average
    a.globalCompositeOperation = 'copy'; a.globalAlpha = 1; a.clearRect(0, 0, W, H);
    a.globalCompositeOperation = 'lighter'; a.globalAlpha = 1 / ys.length;
    for (const y of ys) a.drawImage(b.tex, b.x, Math.round(b.y + y));
    ctx.drawImage(acc, 0, 0);
  });
  // nav: opacity only, one sweep left to right
  nav.items.forEach(([x0, y0, x1, y1], j) => {
    const u = (f - (t.navStart + j * t.navStagger)) / t.navFade;
    if (u <= 0) return;
    ctx.globalAlpha = EASE.cubic(clamp01(u));
    ctx.drawImage(nav.img, x0, y0, x1 - x0, y1 - y0, x0, y0, x1 - x0, y1 - y0);
  });
  ctx.globalAlpha = 1;
}
