// App: loads a shot (plate + track), renders the screen content for each frame,
// composites it onto the tracked screen, and handles playback and export.
import { prepareBlocks, orderBlocks, timeline, renderFrame } from './terminal.js';
import { Compositor } from './composite.js';
import { exportVideo } from './export.js';

const $ = s => document.querySelector(s);
const SHOT_STYLE = {                       // look settings matched to the delivered renders
  sky:   { glow: 1.0, halo: 0.0,  feather: 1.0 },
  space: { glow: 1.6, halo: 0.35, feather: 1.5 },
};
const DEFAULTS = { order: 'bottom', stagger: 5, travel: 11, ease: 'cubic' };
const status = t => { $('#status').textContent = t; };

const out = $('#out');
let comp;
try { comp = new Compositor(out); } catch (e) { status(e.message); throw e; }

const plate = Object.assign(document.createElement('video'), { muted: true, playsInline: true, loop: true, preload: 'auto' });
plate.crossOrigin = 'anonymous';
// kept in the document (invisible) so browsers keep decoding frames for it while paused and seeking
Object.assign(plate.style, { position: 'fixed', left: '0', top: '0', width: '2px', height: '2px', opacity: '0', pointerEvents: 'none' });
document.body.appendChild(plate);
const content = document.createElement('canvas');
const cctx = content.getContext('2d');

let layout, blockImgs, navImg, shot = 'sky', track = null, term = null, upload = null;
let frame = 0, playing = true, exporting = false;

const loadImg = src => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
// Seek the plate and wait until that exact frame has been decoded and presented,
// so the texture upload never picks up the previous frame.
const seek = t => new Promise(resolve => {
  let done = false; const finish = () => { if (!done) { done = true; resolve(); } };
  plate.requestVideoFrameCallback(finish);
  plate.addEventListener('seeked', () => setTimeout(finish, 250), { once: true });   // fallback if no new frame is presented
  plate.currentTime = t;
});

// ---- screen content ----
function buildTerminal() {
  const [CW, CH] = track.content_size;
  content.width = CW; content.height = CH;
  const p = { order: $('#order').value, dir: 'above', ease: $('#ease').value, start: 6, stagger: +$('#stagger').value,
    travel: +$('#travel').value, blur: 9, navStagger: 2, navFade: 6, seed: 7, fps: 24, bg: layout.background };
  const blocks = orderBlocks(prepareBlocks(layout.blocks.map((b, i) => ({ ...b, img: blockImgs[i] })), CH), p.order, p.seed);
  const t = timeline(p, blocks.length, layout.nav.items.length);
  const acc = term?.acc?.height === CH ? term.acc : Object.assign(document.createElement('canvas'), { width: CW, height: CH });
  term = { W: CW, H: CH, p, blocks, nav: { img: navImg, items: layout.nav.items }, t, acc };
  $('#v-stagger').textContent = `${p.stagger} fr`; $('#v-travel').textContent = `${p.travel} fr`;
}
async function drawContent(f, exact) {
  const sec = track.frames[f].cs;
  if (upload) {
    const { el, video } = upload, [CW, CH] = track.content_size;
    if (video && exact) await new Promise(r => { el.addEventListener('seeked', r, { once: true }); el.currentTime = Math.min(sec, Math.max(0, el.duration - 0.01)); });
    const w = video ? el.videoWidth : el.naturalWidth, h = video ? el.videoHeight : el.naturalHeight, s = Math.max(CW / w, CH / h);
    cctx.fillStyle = '#000'; cctx.fillRect(0, 0, CW, CH);
    cctx.drawImage(el, (CW - w * s) / 2, (CH - h * s) / 2, w * s, h * s);      // fill and centre-crop, never stretch
  } else {
    renderFrame(cctx, sec * 24, term);                                        // build timing is authored at 24fps
  }
}

// ---- one output frame ----
function style() {
  const s = SHOT_STYLE[shot];
  return { glow: s.glow * (+$('#glow').value / 10), halo: s.halo, feather: s.feather * (+$('#feather').value / 10),
    glare: $('#glare').checked ? 1 : 0, grain: $('#grain').checked ? 1 : 0, showPlate: $('#showPlate').checked };
}
async function render(f, exact = false) {
  await drawContent(f, exact);
  comp.draw(plate, content, track.frames[f], track, style());
  $('#scrub').value = f;
  $('#tc').textContent = `${f} / ${track.frames.length - 1}  ${(f / track.fps).toFixed(2)}s`;
}

// ---- playback: the plate video is the clock ----
function onVideoFrame(_, meta) {
  if (!exporting && track) {
    const f = Math.min(track.frames.length - 1, Math.floor(meta.mediaTime * track.fps + 0.01));
    if (upload?.video && f < frame) upload.el.currentTime = 0;
    frame = f; render(f);
  }
  plate.requestVideoFrameCallback(onVideoFrame);
}

async function loadShot(id) {
  shot = id; playing = false; plate.pause();
  for (const b of document.querySelectorAll('[data-shot]')) b.setAttribute('aria-pressed', b.dataset.shot === id);
  status('Loading shot');
  track = await (await fetch(`assets/${id}/track.json`)).json();
  $('#scrub').max = track.frames.length - 1;
  buildTerminal();
  plate.src = `assets/${id}/plate.mp4`;
  await new Promise((res, rej) => { plate.onloadeddata = res; plate.onerror = () => rej(new Error('Could not load the plate video.')); });
  frame = 0; await seek(0.5 / track.fps); await render(0);
  status(`${track.title}: ${track.frames.length} frames at ${track.fps}fps, screen content ${track.content_size.join('x')}.`);
  play(true);
}
function play(on) {
  playing = on; $('#play').textContent = on ? 'Pause' : 'Play';
  if (on) { plate.play().catch(() => play(false)); upload?.video && upload.el.play().catch(() => {}); }
  else { plate.pause(); upload?.video && upload.el.pause(); }
}

// ---- UI ----
async function init() {
  layout = await (await fetch('assets/layout.json')).json();
  blockImgs = await Promise.all(layout.blocks.map(b => loadImg(b.file)));
  navImg = await loadImg(layout.nav.file);
  plate.requestVideoFrameCallback(onVideoFrame);

  document.querySelectorAll('[data-shot]').forEach(b => b.onclick = () => loadShot(b.dataset.shot));
  $('#play').onclick = () => play(!playing);
  $('#scrub').oninput = async e => { play(false); frame = +e.target.value; await seek((frame + 0.5) / track.fps); render(frame, true); };
  for (const id of ['order', 'stagger', 'travel', 'ease']) $('#' + id).addEventListener('input', () => { buildTerminal(); if (!playing) render(frame); });
  for (const id of ['glow', 'feather', 'glare', 'grain', 'showPlate']) $('#' + id).addEventListener('input', () => { labels(); if (!playing) render(frame); });
  $('#source').onchange = e => { if (e.target.value === 'upload') $('#file').click(); else { upload = null; $('#termControls').disabled = false; if (!playing) render(frame); } };
  $('#file').onchange = e => {
    const f = e.target.files[0]; if (!f) { $('#source').value = upload ? 'upload' : 'terminal'; return; }
    const url = URL.createObjectURL(f), video = f.type.startsWith('video');
    const el = video ? Object.assign(document.createElement('video'), { src: url, muted: true, loop: true, playsInline: true }) : new Image();
    const ready = () => { upload = { el, video }; $('#termControls').disabled = true; if (video && playing) el.play(); render(frame); status(`Using ${f.name}. It fills the ${track.content_size.join('x')} screen and is centre-cropped if the shape differs.`); };
    if (video) el.onloadeddata = ready; else { el.onload = ready; el.src = url; }
  };
  $('#reset').onclick = () => {
    for (const [k, v] of Object.entries(DEFAULTS)) $('#' + k).value = v;
    $('#glow').value = 10; $('#feather').value = 10; $('#glare').checked = $('#grain').checked = true; $('#showPlate').checked = false;
    labels(); buildTerminal(); if (!playing) render(frame);
  };
  $('#export').onclick = async () => {
    const btn = $('#export'); btn.disabled = true; exporting = true; const was = playing; play(false);
    try {
      const n = track.frames.length;
      const { blob, ext } = await exportVideo({
        canvas: out, frames: n, fps: track.fps,
        renderAt: async i => { await seek((i + 0.5) / track.fps); await render(i, true); },
        onProgress: (i, total) => { btn.textContent = `Rendering ${Math.round(100 * i / total)}%`; },
      });
      const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: `vantage-${shot}-push-in.${ext}` });
      a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 10000);
      status(`Exported ${n} frames at ${track.fps}fps as ${ext.toUpperCase()}.`);
    } catch (e) { status('Export failed: ' + e.message); console.error(e); }
    finally { exporting = false; btn.disabled = false; btn.textContent = 'Export MP4'; if (was) play(true); }
  };
  labels();
  await loadShot('sky');
}
function labels() { $('#v-glow').textContent = (+$('#glow').value / 10).toFixed(1) + 'x'; $('#v-feather').textContent = (+$('#feather').value / 10).toFixed(1) + 'x'; }
init().catch(e => { status(e.message); console.error(e); });
