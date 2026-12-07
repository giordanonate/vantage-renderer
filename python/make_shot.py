"""Vantage push-in template: put any screen content onto the tracked screen and render the shot.

    python3 make_shot.py --plate plate_4k.mp4 --track track.json --content my_screen.mp4 --out my_shot.mp4

  --content   an image (png/jpg) or a video. Sized to the track's content_size (1920x1080 for Sky, 1920x1200 for Space);
              anything else is scaled to fill and centre-cropped, never stretched.
  --plate     plate_4k.mp4 or plate_1080.mp4 (corners are scaled to match automatically).
  --offset    seconds to shift a video's timing (positive starts it later). Default 0.

Requires: python3, numpy, opencv-python, and ffmpeg on the PATH.
Everything that made the delivered versions is here: corner pin, edge cover, rounded display corners (Space), feathered
edge, two-layer screen glow, glare and falloff, grain, and the clean settle onto the UI at the end of the push."""
import numpy as np, cv2
def composite(plate_rgb, quad, content_rgb, rng=None, glare=True, cmask=None, glow=1.0, halo=0.0, feather=1.0, edge=10.0):
    H, W = plate_rgb.shape[:2]; TH, TW = content_rgb.shape[:2]
    img = plate_rgb.astype(np.float32); q = np.asarray(quad, np.float32)
    sw = float(np.linalg.norm(q[1] - q[0]))                      # screen width in px drives every size below
    k = sw / 1300.0
    c = q.mean(0); q2 = c + (q - c) * (1 + edge / max(sw, 1))       # grow the content past the screen edge (edge px in total, ~half per side) so no blue shows
    T = content_rgb.astype(np.float32)
    if glare:
        yy, xx = np.mgrid[0:TH, 0:TW].astype(np.float32)
        sheen = np.clip(1 - np.abs((xx / TW) * 0.9 - (yy / TH) * 0.6 - 0.18) / 0.28, 0, 1) ** 2 * 0.05
        fall = 1 - 0.07 * (yy / TH) - 0.04 * (xx / TW)
        T = T * fall[..., None] * 0.95 + 255 * sheen[..., None]
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [TW, 0], [TW, TH], [0, TH]]), q2)
    pad = int(260 * k) + 8
    x0, y0 = np.floor(q2.min(0)).astype(int) - pad; x1, y1 = np.ceil(q2.max(0)).astype(int) + pad
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 <= x0 or y1 <= y0: return plate_rgb
    Mo = np.float32([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]]) @ M
    wp = cv2.warpPerspective(T, Mo, (x1 - x0, y1 - y0), flags=cv2.INTER_CUBIC)
    al = cv2.warpPerspective(np.ones((TH, TW), np.float32) if cmask is None else cmask.astype(np.float32), Mo, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR)
    lit = wp * al[..., None]
    ds = max(1, int(k * 4))                                          # blur the glow at reduced size: same look, far faster
    sm = cv2.resize(lit, (max(1, lit.shape[1] // ds), max(1, lit.shape[0] // ds)), interpolation=cv2.INTER_AREA)
    gs = (cv2.GaussianBlur(sm, (0, 0), max(0.5, 18 * k / ds)) * 0.22 + cv2.GaussianBlur(sm, (0, 0), max(1, 70 * k / ds)) * 0.16) * glow
    g1 = cv2.resize(gs, (lit.shape[1], lit.shape[0]), interpolation=cv2.INTER_LINEAR)
    if halo > 0: g1 = g1 + cv2.GaussianBlur(lit, (0, 0), max(0.8, 5 * k)) * halo     # tight bloom hugging the screen edge, softens the seam
    roi = img[y0:y1, x0:x1]
    roi = 255 * (1 - (1 - roi / 255) * (1 - np.clip(g1 / 255, 0, 1)))                    # glow underneath, screen blend
    alr = cv2.GaussianBlur(al, (0, 0), max(0.6, 1.6 * min(1.0, k)) * feather)[..., None]           # soft edge
    wpr = cv2.GaussianBlur(wp, (0, 0), 0.6 * min(1.0, k) + 0.01)
    rng = rng or np.random.default_rng(0)
    grain = rng.normal(0, 2.4, (y1 - y0, x1 - x0, 1)).astype(np.float32)
    roi = roi * (1 - alr) + (wpr + grain) * alr
    img[y0:y1, x0:x1] = roi
    return np.clip(img, 0, 255).astype(np.uint8)

def round_mask(rt, rb, CW, CH, S=4):
    """rounded-rect alpha for the display: top corner radius rt, bottom radius rb (content px)"""
    if rt < 0.25 and rb < 0.25: return np.ones((CH, CW), np.float32)
    m = np.zeros((CH * S, CW * S), np.uint8); T, B = rt * S, rb * S
    cv2.rectangle(m, (int(T), 0), (int(CW * S - T), int(CH * S / 2)), 255, -1); cv2.rectangle(m, (0, int(T)), (CW * S, int(CH * S / 2) + 1), 255, -1)
    cv2.rectangle(m, (int(B), int(CH * S / 2)), (int(CW * S - B), CH * S), 255, -1); cv2.rectangle(m, (0, int(CH * S / 2)), (CW * S, int(CH * S - B)), 255, -1)
    for cx, cy, r in ((T, T, T), (CW * S - T, T, T), (B, CH * S - B, B), (CW * S - B, CH * S - B, B)):
        if r >= 1: cv2.circle(m, (int(round(cx)), int(round(cy))), int(round(r)), 255, -1, lineType=cv2.LINE_AA)
    return cv2.resize(m, (CW, CH), interpolation=cv2.INTER_AREA).astype(np.float32) / 255

def fit(img, CW, CH):
    h, w = img.shape[:2]; s = max(CW / w, CH / h)
    r = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    y, x = (r.shape[0] - CH) // 2, (r.shape[1] - CW) // 2
    return r[y:y + CH, x:x + CW]

class Content:
    def __init__(self, path, CW, CH):
        self.CW, self.CH = CW, CH; self.still = None
        im = cv2.imread(path, cv2.IMREAD_COLOR) if path.lower().rsplit('.', 1)[-1] in ('png', 'jpg', 'jpeg', 'webp', 'tif', 'tiff', 'bmp') else None
        if im is not None: self.still = fit(cv2.cvtColor(im, cv2.COLOR_BGR2RGB), CW, CH); return
        self.cap = cv2.VideoCapture(path); self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
        self.n = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)); self.i = -1; self.cur = None
    def at(self, sec):
        if self.still is not None: return self.still
        j = int(np.clip(np.floor(sec * self.fps + 1e-6), 0, max(0, self.n - 1)))
        while self.i < j:
            ok, f = self.cap.read()
            if not ok: break
            self.i += 1; self.cur = fit(cv2.cvtColor(f, cv2.COLOR_BGR2RGB), self.CW, self.CH)
        return self.cur

def main():
    import argparse, json, subprocess
    ap = argparse.ArgumentParser(); ap.add_argument('--plate', required=True); ap.add_argument('--track', required=True)
    ap.add_argument('--content', required=True); ap.add_argument('--out', required=True); ap.add_argument('--offset', type=float, default=0.0)
    ap.add_argument('--crf', type=int, default=17); a = ap.parse_args()
    tr = json.load(open(a.track)); CW, CH = tr['content_size']; st = tr['style']
    cap = cv2.VideoCapture(a.plate); W, H = int(cap.get(3)), int(cap.get(4)); sc = W / tr['width']
    con = Content(a.content, CW, CH); rng = np.random.default_rng(7); RECT = np.float32([[0, 0], [CW, 0], [CW, CH], [0, CH]])
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(tr['fps']), "-i", "-",
        "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
        "-color_trc", "bt709", "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    masks = {}
    for fr in tr['frames']:
        ok, f = cap.read()
        if not ok: break
        pl = cv2.cvtColor(f, cv2.COLOR_BGR2RGB); q = np.asarray(fr['quad'], np.float32) * sc
        content = con.at(fr['content_seconds'] - a.offset)
        key = (round(fr['radius_top'], 2), round(fr['radius_bottom'], 2))
        if key not in masks: masks[key] = round_mask(key[0], key[1], CW, CH) if st['rounded'] else None
        cm = masks[key]
        out = composite(pl, q, content, rng, cmask=cm, glow=st['glow'], halo=st['halo'], feather=st['feather'], edge=10.0 * sc).astype(np.float32)
        if fr['clean'] > 0:                                    # settle onto a clean frame of the UI as the push ends
            c = q.mean(0); qg = (c + (q - c) * (1 + 10.0 * sc / float(np.linalg.norm(q[1] - q[0])))).astype(np.float32)
            Mc = cv2.getPerspectiveTransform(RECT, qg)
            cw = cv2.warpPerspective(content, Mc, (W, H), flags=cv2.INTER_CUBIC).astype(np.float32)
            base = cm if cm is not None else np.ones((CH, CW), np.float32)
            mk = cv2.GaussianBlur(cv2.warpPerspective(base, Mc, (W, H), flags=cv2.INTER_LINEAR), (0, 0), 1.6 * sc)[..., None] * fr['clean']
            out = out * (1 - mk) + cw * mk
        enc.stdin.write(np.clip(out, 0, 255).astype(np.uint8).tobytes())
    enc.stdin.close(); enc.wait(); print('wrote', a.out)

if __name__ == '__main__':
    main()
