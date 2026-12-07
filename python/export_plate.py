"""Export a blue-screen plate + per-frame screen data for one push-in shot, reproducing the delivered render's geometry exactly.
python3 export.py SHOT A0 A1   (SHOT: sky_framed sky_full space_framed space_full)"""
import json, sys, subprocess, cv2, numpy as np
SHOT, A0, A1 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
W, H = 4096, 2304; S = 3840 / 4096
SKY = SHOT.startswith('sky'); FULLV = SHOT.endswith('full')
if SKY:
    SRC = 'source/sky_source_4k_50fps.mp4'
    Q = np.array(json.load(open('source/sky_track.json'))['corners'], np.float64)
    T0, NE, NH = (200, 40, 20) if FULLV else (170, 30, 14)
else:
    SRC = 'source/space_source_4k_50fps.mp4'
    Q = np.array(json.load(open('source/space_track.json'))['corners'], np.float64)
    T0, NE, NH = (200, 40, 20) if FULLV else (170, 30, 14)
LAST = len(Q) - 1; TE = LAST + NE; n = TE - T0; TOT = TE + 1 + NH
CW, CH = (1920, 1080) if SKY else (1920, 1200)
# end framing
if SKY and not FULLV:
    MX = round(W * 0.045); TW_ = W - 2 * MX; TH_ = TW_ * 9 / 16
    FULL = np.array([[MX, H - TH_], [W - MX, H - TH_], [W - MX, H], [MX, H]], float)
elif SKY and FULLV:
    TW_ = W; FULL = np.array([[0, 0], [W, 0], [W, H], [0, H]], float)
    _c = FULL.mean(0); _g = 1.004 * (1 + 10.0 / (1.004 * W)); FULL = _c + (FULL - _c) / _g; TW_ = TW_ / _g
elif not FULLV:
    TH_ = H - 207; TW_ = TH_ * 1.6; MX = (W - TW_) / 2
    FULL = np.array([[MX, H - TH_], [W - MX, H - TH_], [W - MX, H], [MX, H]], float)
else:
    TW_ = W; TH_ = W / 1.6; FULL = np.array([[0, 0], [W, 0], [W, TH_], [0, TH_]], float)
    _g = 1.004 * (1 + 10.0 / (1.004 * W)); _c = FULL.mean(0); FULL = _c + (FULL - _c) / _g; TW_ = TW_ / _g
VEL = Q[-1] - Q[-2]; TAU = 18.0
def qvirt(t): return Q[min(t, LAST)] if (t <= LAST or not FULLV) else Q[LAST] + VEL * TAU * (1 - np.exp(-(t - LAST) / TAU))
wd = np.linalg.norm(Q[:, 1] - Q[:, 0], axis=1); L = np.log(wd)
v0 = (L[T0 + 2] - L[T0 - 2]) / 4 * n; s = np.arange(n + 1) / n
Lt = (2*s**3 - 3*s**2 + 1) * L[T0] + (s**3 - 2*s**2 + s) * v0 + (-2*s**3 + 3*s**2) * np.log(TW_)
RT, RB = 52, 26
def round_mask(rt, rb, S=4):
    """rounded-rect alpha for the screen with top radius rt and bottom radius rb (content px)"""
    if rt < 0.25 and rb < 0.25: return np.ones((CH, CW), np.float32)
    m = np.zeros((CH * S, CW * S), np.uint8); T, B = rt * S, rb * S
    cv2.rectangle(m, (int(T), 0), (int(CW * S - T), int(CH * S / 2)), 255, -1); cv2.rectangle(m, (0, int(T)), (CW * S, int(CH * S / 2) + 1), 255, -1)
    cv2.rectangle(m, (int(B), int(CH * S / 2)), (int(CW * S - B), CH * S), 255, -1); cv2.rectangle(m, (0, int(CH * S / 2)), (CW * S, int(CH * S - B)), 255, -1)
    for cx, cy, r in ((T, T, T), (CW * S - T, T, T), (B, CH * S - B, B), (CW * S - B, CH * S - B, B)):
        if r >= 1: cv2.circle(m, (int(round(cx)), int(round(cy))), int(round(r)), 255, -1, lineType=cv2.LINE_AA)
    return cv2.resize(m, (CW, CH), interpolation=cv2.INTER_AREA).astype(np.float32) / 255

def clean_corners(pl, q):
    """the display's corners are rounder than the plate's blue: turn any blue left in those corners into the bezel colour around it"""
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [CW, 0], [CW, CH], [0, CH]]), np.asarray(q, np.float32))
    x0, y0 = np.floor(np.asarray(q).min(0)).astype(int) - 4; x1, y1 = np.ceil(np.asarray(q).max(0)).astype(int) + 4
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    Mo = np.float32([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]]) @ M
    outside = 1 - cv2.warpPerspective(RMASK, Mo, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderValue=1.0)
    roi = pl[y0:y1, x0:x1].astype(np.float32)
    blue = np.clip((roi[..., 2] - np.maximum(roi[..., 0], roi[..., 1]) - 30) / 60, 0, 1)
    k = cv2.dilate(outside, np.ones((5, 5), np.uint8)) * blue
    if k.max() <= 0: return pl
    keep = (blue < 0.1).astype(np.float32)                                # bezel colour = blurred average of the non-blue pixels nearby
    num = cv2.GaussianBlur(roi * keep[..., None], (0, 0), 12); den = cv2.GaussianBlur(keep, (0, 0), 12)[..., None] + 1e-4
    out = pl.copy(); out[y0:y1, x0:x1] = np.clip(roi * (1 - k[..., None]) + (num / den) * k[..., None], 0, 255).astype(np.uint8)
    return out

if not SKY:
    RMASK = round_mask(RT, RB)
cap = cv2.VideoCapture(SRC); cur = [-1, None]
for _ in range(min(A0, LAST)): cap.grab(); cur[0] += 1
def plate(t):
    t = min(t, LAST)
    while cur[0] < t:
        ok, f = cap.read(); cur[0] += 1; cur[1] = cv2.cvtColor(f, cv2.COLOR_BGR2RGB)
    return cur[1]
def frame(t):
    """returns plate (4096x2304, pre-composite) and params"""
    t = min(t, TE)
    rt, rb, a = (0.0, 0.0, 0.0) if SKY else (float(RT), float(RB), 0.0)
    if t < T0:
        qc = Q[t]; pl = plate(t)
        if SKY: qp = qc.copy()
        else:
            c = qc.mean(0); qp = c + (qc - c) * 1.004; qp[0:2] -= (qp[3] - qp[0]) * 0.010
    else:
        k = t - T0; qplate = Q[min(t, LAST)]; qc = qvirt(t); wc = float(np.linalg.norm(qc[1] - qc[0]))
        w = float(np.clip((np.exp(Lt[k]) - wc) / (TW_ - wc), 0, 1))
        qt = qc + (FULL - qc) * w; pl = plate(t)
        if w > 1e-4: pl = cv2.warpPerspective(pl, cv2.getPerspectiveTransform(qplate.astype(np.float32), qt.astype(np.float32)), (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        c = qt.mean(0)
        if SKY: qp = c + (qt - c) * (1 + 0.004 * min(1.0, k / 25) ** 2)
        else:
            qp = c + (qt - c) * 1.004; qp[0:2] -= (qp[3] - qp[0]) * 0.010 * ((1 - s[k]) if FULLV else 1)
            if FULLV:
                e = float(np.clip((s[k] - 0.55) / 0.45, 0, 1)); e = e * e * (3 - 2 * e); rt, rb = RT * (1 - e), RB * (1 - e)
        a = float(np.clip((s[k] - 0.72) / 0.28, 0, 1)); a = a * a * (3 - 2 * a)
    if not SKY:
        c = qp.mean(0); qg = c + (qp - c) * (1 + 10.0 / float(np.linalg.norm(qp[1] - qp[0]))); pl = clean_corners(pl, qg)
    return pl, dict(quad=np.round(qp * S, 3).tolist(), clean=round(a, 5), radius_top=round(rt, 3), radius_bottom=round(rb, 3))
def enc(path, w, h, crf):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "50", "-i", "-",
        "-vf", f"scale={w}:{h}:flags=lanczos,scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", path], stdin=subprocess.PIPE)
pm, pp = enc(f'seg/{SHOT}_4k_{A0:03d}.mp4', 3840, 2160, 14), enc(f'seg/{SHOT}_1080_{A0:03d}.mp4', 1920, 1080, 17)
recs = []
for t in range(A0, min(A1, TOT)):
    pl, r = frame(t); r['frame'] = t; r['content_seconds'] = round(max(0.0, t / 50 - 0.15), 5) if t <= TE else round(TE / 50 - 0.15, 5); recs.append(r)
    by = pl.tobytes(); pm.stdin.write(by); pp.stdin.write(by)
for p in (pm, pp): p.stdin.close(); p.wait()
json.dump(dict(shot=SHOT, total=TOT, content_size=[CW, CH], frames=recs), open(f'seg/{SHOT}_{A0:03d}.json', 'w'))
print(SHOT, A0, 'done', TOT, flush=True)
