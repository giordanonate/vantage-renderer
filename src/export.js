// Frame-exact export. The plate is stepped one frame at a time (seek, render, encode), so the file's
// timing never depends on how fast the browser renders.
// Primary path: WebCodecs VideoEncoder (H.264) muxed to MP4 with mp4-muxer.
// Fallback: MediaRecorder on the canvas stream (WebM), paced in real time.

export async function exportVideo({ canvas, frames, fps, renderAt, onProgress }) {
  if ('VideoEncoder' in window) {
    try { return await exportWebCodecs({ canvas, frames, fps, renderAt, onProgress }); }
    catch (e) { console.warn('WebCodecs export failed, falling back to MediaRecorder:', e); }
  }
  return exportMediaRecorder({ canvas, frames, fps, renderAt, onProgress });
}

async function exportWebCodecs({ canvas, frames, fps, renderAt, onProgress }) {
  const { Muxer, ArrayBufferTarget } = await import('./vendor/mp4-muxer.mjs');
  const W = canvas.width, H = canvas.height;
  const candidates = ['avc1.64002A', 'avc1.640033', 'avc1.4D402A', 'avc1.42E02A'];
  let config = null;
  for (const codec of candidates) {
    const c = { codec, width: W, height: H, bitrate: 20e6, framerate: fps };
    if ((await VideoEncoder.isConfigSupported(c)).supported) { config = c; break; }
  }
  if (!config) throw new Error('No supported H.264 encoder configuration.');
  const muxer = new Muxer({ target: new ArrayBufferTarget(), video: { codec: 'avc', width: W, height: H, frameRate: fps }, fastStart: 'in-memory' });
  let err = null;
  const enc = new VideoEncoder({ output: (chunk, meta) => muxer.addVideoChunk(chunk, meta), error: e => { err = e; } });
  enc.configure(config);
  for (let i = 0; i < frames; i++) {
    await renderAt(i);
    const vf = new VideoFrame(canvas, { timestamp: Math.round(i * 1e6 / fps), duration: Math.round(1e6 / fps) });
    enc.encode(vf, { keyFrame: i % fps === 0 }); vf.close();
    if (err) throw err;
    if (enc.encodeQueueSize > 8) await new Promise(r => setTimeout(r, 0));
    onProgress?.(i + 1, frames);
  }
  await enc.flush(); muxer.finalize();
  return { blob: new Blob([muxer.target.buffer], { type: 'video/mp4' }), ext: 'mp4' };
}

async function exportMediaRecorder({ canvas, frames, fps, renderAt, onProgress }) {
  const mimeType = ['video/webm;codecs=vp9', 'video/webm', 'video/mp4'].find(m => window.MediaRecorder && MediaRecorder.isTypeSupported(m));
  if (!mimeType) throw new Error('This browser cannot encode video from a canvas.');
  const stream = canvas.captureStream(0), track = stream.getVideoTracks()[0];
  const rec = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 20e6 }), parts = [];
  rec.ondataavailable = e => e.data.size && parts.push(e.data);
  const done = new Promise(r => rec.onstop = r);
  rec.start();
  for (let i = 0, next = performance.now(); i < frames; i++) {
    await renderAt(i); track.requestFrame(); onProgress?.(i + 1, frames);
    next += 1000 / fps; await new Promise(r => setTimeout(r, Math.max(0, next - performance.now())));
  }
  rec.stop(); await done; track.stop();
  return { blob: new Blob(parts, { type: mimeType.split(';')[0] }), ext: mimeType.includes('mp4') ? 'mp4' : 'webm' };
}
