// Screen composite: corner-pins the screen content onto the tracked screen in the plate, in WebGL2.
// Per pixel: inverse homography to content space, rounded-corner mask (radius from the track),
// soft edge, screen glare and falloff, grain, a glow that spills past the screen edge onto the bezel,
// and the clean settle at the end of the push (glare, falloff and grain fade out as the UI fills the frame).

const VS = `#version 300 es
in vec2 p; out vec2 uv;
void main(){ uv = p * .5 + .5; gl_Position = vec4(p, 0, 1); }`;

const FS = `#version 300 es
precision highp float;
in vec2 uv; out vec4 o;
uniform sampler2D plate, content, contentBlur;
uniform mat3 Hinv;          // output pixel -> content uv
uniform vec2 R;             // output size
uniform vec2 CS;            // content size (px)
uniform vec2 radius;        // top, bottom corner radius (content px)
uniform float feather, glow, halo, glare, grain, clean, seed, showPlate;

float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
// signed distance to a rect whose top and bottom corners have different radii (content px; <0 inside)
float sdScreen(vec2 p){
  vec2 c = CS * .5, q = abs(p - c) - c;
  float r = p.y < c.y ? radius.x : radius.y;
  q += r;
  return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - r;
}
void main(){
  vec2 px = vec2(uv.x, 1. - uv.y) * R;
  vec3 pl = texture(plate, vec2(uv.x, 1. - uv.y)).rgb;
  if (showPlate > .5) { o = vec4(pl, 1); return; }
  vec3 h = Hinv * vec3(px, 1.);
  if (h.z <= 0.) { o = vec4(pl, 1); return; }
  vec2 c = h.xy / h.z, p = c * CS;
  float d = sdScreen(p);
  float pxSize = max(length(fwidth(p)), 1e-4);          // content px per output px
  float a = clamp(-d / (pxSize * feather) + .5, 0., 1.);
  vec3 col = pl;
  // glow: soft light from the screen's edge colour, falling off with distance past the edge
  if (glow > 0. && d > 0.) {
    vec3 e = texture(contentBlur, clamp(c, 0., 1.)).rgb;
    // edge of a Gaussian-blurred screen (sigma 27 and 103 content px, plus a tight halo), approximated
    float x1 = d / 27., x2 = d / 103., x3 = d / 7.5;
    float g = .5 * (.22 * exp(-1.6 * x1 - .4 * x1 * x1) + .16 * exp(-1.6 * x2 - .4 * x2 * x2) + halo * exp(-1.6 * x3 - .4 * x3 * x3));
    col = 1. - (1. - col) * (1. - e * g * glow * (1. - clean));   // screen blend
  }
  if (a > 0.) {
    vec2 cc = clamp(c, 0., 1.);
    vec3 s = texture(content, cc).rgb;
    float k = 1. - clean;
    vec3 lit = s * mix(1., (1. - .07 * cc.y - .04 * cc.x) * .95, glare * k);
    lit += glare * k * .05 * pow(clamp(1. - abs(cc.x * .9 - cc.y * .6 - .18) / .28, 0., 1.), 2.);
    lit += grain * k * (hash(px + seed) - .5) * (2.4 * 2. / 255.);
    col = mix(col, lit, a);
  }
  o = vec4(col, 1);
}`;

export class Compositor {
  constructor(canvas) {
    const gl = canvas.getContext('webgl2', { preserveDrawingBuffer: true, premultipliedAlpha: false });
    if (!gl) throw new Error('WebGL2 is not available in this browser.');
    this.gl = gl;
    const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x);
      if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x)); return x; };
    const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(pr); gl.useProgram(pr); this.pr = pr;
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const l = gl.getAttribLocation(pr, 'p'); gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, 2, gl.FLOAT, false, 0, 0);
    this.u = n => gl.getUniformLocation(pr, n);
    this.tex = ['plate', 'content', 'contentBlur'].map((n, i) => {
      const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t);
      for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
      gl.uniform1i(this.u(n), i); return t;
    });
    this.blur = Object.assign(document.createElement('canvas'), { width: 160, height: 100 });
  }
  // frame: one entry of track.frames. style: {glow, halo, feather, glare, grain}
  draw(plateSource, contentCanvas, frame, track, style) {
    const gl = this.gl, W = gl.canvas.width, H = gl.canvas.height;
    gl.viewport(0, 0, W, H);
    const [CW, CH] = track.content_size, s = W / track.width;
    // grow the quad slightly past the screen edge (as in the offline render) so no blue shows
    let q = frame.q.map(([x, y]) => [x * s, y * s]);
    const cx = q.reduce((a, v) => a + v[0], 0) / 4, cy = q.reduce((a, v) => a + v[1], 0) / 4;
    const sw = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]), k = 1 + 5 * s / Math.max(sw, 1);
    q = q.map(([x, y]) => [cx + (x - cx) * k, cy + (y - cy) * k]);
    gl.uniformMatrix3fv(this.u('Hinv'), true, new Float32Array(invert(squareToQuad(q))));
    gl.uniform2f(this.u('R'), W, H); gl.uniform2f(this.u('CS'), CW, CH);
    gl.uniform2f(this.u('radius'), frame.rt, frame.rb);
    gl.uniform1f(this.u('feather'), style.feather); gl.uniform1f(this.u('glow'), style.glow); gl.uniform1f(this.u('halo'), style.halo);
    gl.uniform1f(this.u('glare'), style.glare); gl.uniform1f(this.u('grain'), style.grain);
    gl.uniform1f(this.u('clean'), frame.clean);
    gl.uniform1f(this.u('seed'), (track.frames.indexOf(frame) * 7.31) % 97);   // grain pattern fixed per frame, so preview and export match
    gl.uniform1f(this.u('showPlate'), style.showPlate ? 1 : 0);
    const b = this.blur.getContext('2d'); b.filter = 'blur(4px)'; b.drawImage(contentCanvas, 0, 0, 160, 100);
    const up = (i, src) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, this.tex[i]); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src); };
    up(0, plateSource); up(1, contentCanvas); up(2, this.blur);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }
}

// Homography mapping the unit square to quad q (corners TL, TR, BR, BL), row-major 3x3.
export function squareToQuad(q) {
  const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = q;
  const dx1 = x1 - x2, dx2 = x3 - x2, dy1 = y1 - y2, dy2 = y3 - y2, sx = x0 - x1 + x2 - x3, sy = y0 - y1 + y2 - y3;
  let g = 0, h = 0;
  if (Math.abs(sx) > 1e-9 || Math.abs(sy) > 1e-9) { const d = dx1 * dy2 - dx2 * dy1; g = (sx * dy2 - dx2 * sy) / d; h = (dx1 * sy - sx * dy1) / d; }
  return [x1 - x0 + g * x1, x3 - x0 + h * x3, x0, y1 - y0 + g * y1, y3 - y0 + h * y3, y0, g, h, 1];
}
export function invert(m) {
  const [a, b, c, d, e, f, g, h, i] = m, A = e * i - f * h, B = -(d * i - f * g), C = d * h - e * g, det = a * A + b * B + c * C;
  return [A / det, -(b * i - c * h) / det, (b * f - c * e) / det, B / det, (a * i - c * g) / det, -(a * f - c * d) / det, C / det, -(a * h - b * g) / det, (a * e - b * d) / det];
}
