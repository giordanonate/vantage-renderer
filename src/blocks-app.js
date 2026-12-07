// Terminal build page: the screen content on its own, with its parameters exposed.
import { prepareBlocks, orderBlocks, timeline, renderFrame } from './terminal.js';
import { exportVideo } from './export.js';

const $ = s => document.querySelector(s);
const cv = $('#cv'), ctx = cv.getContext('2d'), W = 1920, H = 1080;
const DEFAULTS = { order: 'bottom', dir: 'above', ease: 'cubic', start: 6, stagger: 5, travel: 11, blur: 9, navStagger: 2, navFade: 6, seed: 7, fps: 24, bg: '#f2f3f5' };
const ids = Object.keys(DEFAULTS);
const loadImg = src => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
let base, S = null, f = 0, playing = true, busy = false, last = performance.now();

function params() { const p = {}; for (const k of ids) { const el = $('#' + k); p[k] = (el.type === 'range' || k === 'fps') ? Number(el.value) : el.value; } return p; }
function labels(p) {
  for (const k of ['start', 'stagger', 'travel', 'navStagger', 'navFade']) $('#v-' + k).textContent = `${p[k]} fr (${(p[k] / 24).toFixed(2)}s)`;
  $('#v-blur').textContent = p.blur; $('#v-seed').textContent = p.seed;
  $('#seed').closest('.field').style.display = p.order === 'random' ? '' : 'none';
}
function rebuild() {
  const p = params(); labels(p);
  const blocks = orderBlocks(base.blocks, p.order, p.seed);
  const t = timeline(p, blocks.length, base.nav.items.length);
  const acc = S?.acc || Object.assign(document.createElement('canvas'), { width: W, height: H });
  const frac = S ? f / S.t.total : 0;
  S = { W, H, p, blocks, nav: base.nav, t, acc };
  f = Math.min(t.total - 1, Math.round(frac * t.total)); $('#scrub').max = t.total - 1; draw();
}
function draw() { renderFrame(ctx, f, S); $('#scrub').value = f; $('#tc').textContent = `${f} / ${S.t.total - 1}  ${(f / S.p.fps).toFixed(2)}s`; }
function loop(now) {
  if (S && playing && !busy) { const step = Math.floor((now - last) / (1000 / S.p.fps)); if (step > 0) { last += step * 1000 / S.p.fps; f = (f + step) % S.t.total; draw(); } }
  else last = now;
  requestAnimationFrame(loop);
}
(async () => {
  const src = await (await fetch('src/terminal.js')).text(); $('#src').textContent = src.trim();
  const layout = await (await fetch('assets/layout.json')).json();
  const imgs = await Promise.all(layout.blocks.map(b => loadImg(b.file)));
  base = { blocks: prepareBlocks(layout.blocks.map((b, i) => ({ ...b, img: imgs[i] })), H), nav: { img: await loadImg(layout.nav.file), items: layout.nav.items } };
  for (const k of ids) $('#' + k).addEventListener('input', rebuild);
  $('#reset').onclick = () => { for (const k of ids) $('#' + k).value = DEFAULTS[k]; rebuild(); };
  $('#play').onclick = () => { playing = !playing; $('#play').textContent = playing ? 'Pause' : 'Play'; };
  $('#scrub').oninput = e => { playing = false; $('#play').textContent = 'Play'; f = +e.target.value; draw(); };
  $('#still').onclick = () => cv.toBlob(b => save(b, `terminal-build-frame-${String(f).padStart(3, '0')}.png`));
  $('#export').onclick = async () => {
    busy = true; const btn = $('#export'); btn.disabled = true;
    try {
      const { blob, ext } = await exportVideo({ canvas: cv, frames: S.t.total, fps: S.p.fps, renderAt: async i => renderFrame(ctx, i, S),
        onProgress: (i, n) => { btn.textContent = `Rendering ${Math.round(100 * i / n)}%`; } });
      save(blob, `terminal-build-${S.p.fps}fps.${ext}`); $('#status').textContent = `Exported ${S.t.total} frames at ${S.p.fps}fps as ${ext.toUpperCase()}.`;
    } catch (e) { $('#status').textContent = 'Export failed: ' + e.message; }
    finally { busy = false; btn.disabled = false; btn.textContent = 'Export MP4'; draw(); }
  };
  rebuild(); requestAnimationFrame(loop);
})();
function save(blob, name) { const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 10000); }
