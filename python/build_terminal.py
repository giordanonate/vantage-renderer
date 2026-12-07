"""Vantage terminal build: the blocks drop in from above one by one (bottom row first, left to right), then the nav bar
items fade in left to right. Same motion as the delivered Vantage push-ins.

Two ways to feed it:

  A) From a layout (blocks exported from the Figma "Vantage Blocks" components):
       python3 build_terminal.py --layout layouts/trade_16x9.json --out build.mp4

  B) Straight from a screenshot of a light-mode Vantage view (the blocks and nav are cut out automatically):
       python3 build_terminal.py --screenshot my_view.png --out build.mp4 [--save-layout my_layout.json]

Options: --png-dir DIR also writes a PNG sequence. --fps 24 (default; the push-in templates expect 24fps content timing
           is handled by them, so 24 is right). Requires python3, numpy, opencv-python, pillow, ffmpeg on the PATH."""
import argparse, json, os, subprocess, sys
import numpy as np, cv2
from PIL import Image

# ---------- motion (matched to the delivered build; frame counts at 24fps) ----------
DEFAULT_TIMING = dict(start=6, stagger=5, travel=11, nav_gap=2, nav_stagger=2, nav_fade=6, hold=30)
def ease_out3(u):
    u = np.clip(u, 0, 1); return 1 - (1 - u) ** 3

def load_rgba(path):
    im = np.array(Image.open(path).convert('RGBA')).astype(np.float32)
    return im[..., :3], im[..., 3] / 255.0

def fit_block(rgb, a, w, h_max):
    """scale to the slot width (keeps aspect), then crop the bottom if it runs past h_max"""
    s = w / rgb.shape[1]; h = int(round(rgb.shape[0] * s))
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
    rgb = cv2.resize(rgb, (w, h), interpolation=interp); a = cv2.resize(a, (w, h), interpolation=interp)
    if h_max is not None and h > h_max: rgb, a = rgb[:h_max], a[:h_max]
    return rgb, np.clip(a, 0, 1)

class Build:
    def __init__(self, W, H, bg, blocks, nav_rgb, nav_items, timing):
        """blocks: list of (x, y, rgb, a) in drop order. nav_rgb: HxWx3 canvas-size image, nav_items: boxes (x0,y0,x1,y1)."""
        self.W, self.H, self.bg = W, H, np.array(bg, np.float32); self.blocks = blocks
        self.nav_rgb, self.nav = nav_rgb, sorted(nav_items, key=lambda b: b[0])   # one sweep left to right
        t = dict(DEFAULT_TIMING); t.update(timing or {}); self.t = t
        self.N0 = t['start'] + t['stagger'] * (len(blocks) - 1) + t['travel'] + t['nav_gap']
        self.total = self.N0 + t['nav_stagger'] * max(0, len(self.nav) - 1) + t['nav_fade'] + t['hold']
    def block_y(self, i, f):
        x, y, rgb, a = self.blocks[i]; start = -(y + a.shape[0] + 60)            # starts fully above the frame
        u = (f - (self.t['start'] + i * self.t['stagger'])) / self.t['travel']
        if u <= 0: return None
        return start * (1 - ease_out3(u))
    def frame(self, f):
        W, H = self.W, self.H; img = np.empty((H, W, 3), np.float32); img[:] = self.bg
        for i, (x0, y0, rgb, a) in enumerate(self.blocks):
            ys = [self.block_y(i, f + s) for s in np.linspace(-0.4, 0.4, 9)]     # motion blur: 9 sub-frame samples
            ys = [v for v in ys if v is not None]
            if not ys: continue
            h, w = a.shape; x1 = min(W, x0 + w); w2 = x1 - x0
            acc = np.zeros((H, W, 3), np.float32); aa = np.zeros((H, W), np.float32)
            samples = [ys[0]] if max(ys) - min(ys) < 0.5 else ys
            for v in samples:
                ya = int(round(y0 + v)); Y0, Y1 = max(0, ya), min(H, ya + h)
                if Y1 > Y0:
                    acc[Y0:Y1, x0:x1] += rgb[Y0 - ya:Y1 - ya, :w2] * a[Y0 - ya:Y1 - ya, :w2, None]; aa[Y0:Y1, x0:x1] += a[Y0 - ya:Y1 - ya, :w2]
            acc /= len(samples); aa /= len(samples)
            img = acc + img * (1 - aa[..., None])
        for j, (x0, y0, x1, y1) in enumerate(self.nav):                          # nav: opacity only, no movement
            u = (f - (self.N0 + j * self.t['nav_stagger'])) / self.t['nav_fade']
            if u <= 0: continue
            o = ease_out3(u); img[y0:y1, x0:x1] = self.nav_rgb[y0:y1, x0:x1] * o + img[y0:y1, x0:x1] * (1 - o)
        return img

# ---------- A) layout file ----------
def from_layout(path):
    L = json.load(open(path)); base = os.path.dirname(os.path.abspath(path))
    W, H = L['canvas']; bg = L.get('background', [242, 243, 245]); blocks = []
    for b in L['blocks']:                                                        # list order = drop order
        rgb, a = load_rgba(os.path.join(base, b['file']))
        hmax = b.get('h') if b.get('crop_to_slot', False) else (H + 40 - b['y'])
        rgb, a = fit_block(rgb, a, int(b['w']), int(hmax) if hmax else None)
        blocks.append((int(b['x']), int(b['y']), rgb, a))
    nav_rgb = np.zeros((H, W, 3), np.float32); items = []
    if L.get('nav'):
        nrgb, na = load_rgba(os.path.join(base, L['nav']['file']))
        nav_rgb = nrgb * na[..., None] + np.array(bg, np.float32) * (1 - na[..., None])
        items = L['nav'].get('items') or auto_nav_items(na > 0.5)
    return Build(W, H, bg, blocks, nav_rgb, [tuple(b) for b in items], L.get('timing')), L

def auto_nav_items(mask):
    """split a nav mask into items: each separate button / icon / logo becomes one item"""
    m = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    bx = [(int(x), int(y), int(x + w), int(y + h)) for x, y, w, h, area in st[1:] if area > 60]
    return [b for b in bx if not any(o != b and o[0] <= b[0] and o[1] <= b[1] and o[2] >= b[2] and o[3] >= b[3] for o in bx)]   # text inside a pill belongs to the pill

# ---------- B) screenshot ----------
def from_screenshot(path, bg=(242, 243, 245), nav_h=160):
    src = cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGB)
    if src.shape[1] != 1920:                                                     # work on a 1920-wide canvas
        s = 1920 / src.shape[1]; src = cv2.resize(src, (1920, int(round(src.shape[0] * s))), interpolation=cv2.INTER_AREA)
    SRC = src.astype(np.float32); H, W = SRC.shape[:2]; BG = np.array(bg, np.float32)
    est = np.median(SRC[nav_h:nav_h + 20].reshape(-1, 3), 0)                       # page colour taken from the gutter under the nav
    if np.abs(est - BG).sum() < 30: BG = est
    LUM = SRC.mean(2); BGL = float(BG.mean()); DIFF = np.abs(SRC - BG).sum(2)
    CARD = ((LUM > BGL + 6) | (DIFF > 40)).astype(np.uint8)
    CARD = cv2.morphologyEx(CARD, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    nb = CARD.copy(); nb[:nav_h] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(nb, connectivity=4); boxes = []
    for j in range(1, n):
        if st[j, 4] < 15000: continue
        x, y, w, h = st[j, :4]
        col = nb[y:y + h, x:x + w].any(1)
        col = cv2.morphologyEx(col.astype(np.uint8)[:, None], cv2.MORPH_CLOSE, np.ones((9, 1), np.uint8))[:, 0] > 0
        y0 = None
        for r in range(h + 1):
            on = r < h and col[r]
            if on and y0 is None: y0 = r
            if not on and y0 is not None:
                if r - y0 > 40: boxes.append((x, y + y0, x + w, y + r))
                y0 = None
    boxes = [b for b in boxes if not any(o != b and o[0] <= b[0] and o[1] <= b[1] and o[2] >= b[2] and o[3] >= b[3] for o in boxes)]
    # drop order: bottom row first, then upwards; left to right within a row (rows grouped by top edge)
    tops = sorted(set(b[1] for b in boxes)); rows = []
    for t in tops:
        if rows and t - rows[-1][-1] < 60: rows[-1].append(t)
        else: rows.append([t])
    rowof = lambda b: next(i for i, r in enumerate(rows) if b[1] in r)
    order = sorted(boxes, key=lambda b: (-rowof(b), b[0])); blocks = []
    for (x0, y0, x1, y1) in order:
        sub = CARD[y0:y1, x0:x1].copy()
        cs, _ = cv2.findContours(sub, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        M = np.zeros_like(sub); cv2.drawContours(M, [max(cs, key=cv2.contourArea)], -1, 1, -1)
        inner = cv2.erode(M, np.ones((5, 5), np.uint8))
        edge = np.clip((LUM[y0:y1, x0:x1] - BGL) / (255 - BGL), 0, 1) * cv2.dilate(M, np.ones((3, 3), np.uint8))
        a = np.where(inner > 0, 1.0, edge).astype(np.float32); rgb = SRC[y0:y1, x0:x1]
        col = np.where(a[..., None] > 0.05, (rgb - BG * (1 - a[..., None])) / np.maximum(a[..., None], 0.05), rgb)
        blocks.append((int(x0), int(y0), np.clip(col, 0, 255), a))
    navmask = (DIFF > 25); navmask[nav_h:] = False
    items = auto_nav_items(navmask)
    return Build(W, H, BG, blocks, SRC, items, None), order, items, SRC, BG

def main():
    ap = argparse.ArgumentParser(); g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--layout'); g.add_argument('--screenshot')
    ap.add_argument('--out', required=True); ap.add_argument('--png-dir'); ap.add_argument('--fps', type=int, default=24)
    ap.add_argument('--save-layout'); a = ap.parse_args()
    if a.layout: B, _ = from_layout(a.layout)
    else:
        B, order, items, SRC, BG = from_screenshot(a.screenshot)
        if a.save_layout:                                                         # write the cut-out blocks + nav as an editable layout
            d = os.path.dirname(os.path.abspath(a.save_layout)); os.makedirs(os.path.join(d, 'blocks_from_screenshot'), exist_ok=True)
            L = dict(canvas=[B.W, B.H], background=[float(v) for v in BG], blocks=[], nav=None)
            for i, (x, y, rgb, al) in enumerate(B.blocks):
                fn = f'blocks_from_screenshot/block_{i + 1:02d}.png'
                Image.fromarray(np.dstack([rgb, al[..., None] * 255]).clip(0, 255).astype(np.uint8), 'RGBA').save(os.path.join(d, fn))
                L['blocks'].append(dict(name=f'block {i + 1}', file=fn, x=x, y=y, w=int(rgb.shape[1]), h=int(rgb.shape[0]), crop_to_slot=True))
            nav = np.zeros((B.H, B.W, 4), np.uint8)
            for (x0, y0, x1, y1) in items: nav[y0:y1, x0:x1, :3] = SRC[y0:y1, x0:x1].clip(0, 255).astype(np.uint8); nav[y0:y1, x0:x1, 3] = 255
            Image.fromarray(nav, 'RGBA').save(os.path.join(d, 'blocks_from_screenshot/nav.png'))
            L['nav'] = dict(file='blocks_from_screenshot/nav.png', items=[list(b) for b in items])
            json.dump(L, open(a.save_layout, 'w'), indent=1); print('layout saved', a.save_layout)
    if a.png_dir: os.makedirs(a.png_dir, exist_ok=True)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{B.W}x{B.H}", "-r", str(a.fps), "-i", "-",
                          "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p",
                          "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    for f in range(B.total):
        im = np.clip(B.frame(f), 0, 255).astype(np.uint8); p.stdin.write(im.tobytes())
        if a.png_dir: cv2.imwrite(f"{a.png_dir}/vantage_terminal_{f:03d}.png", cv2.cvtColor(im, cv2.COLOR_RGB2BGR))
    p.stdin.close(); p.wait(); print('wrote', a.out, B.total, 'frames', round(B.total / a.fps, 2), 's,', len(B.blocks), 'blocks,', len(B.nav), 'nav items')

if __name__ == '__main__':
    main()
