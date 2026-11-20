import sys
import cv2
import numpy as np

"""Paint the other students out of the training photo with Manju Jois
(IMG_3187), leaving only Swaran and Manju. Rebuilds the wall, window frame,
glass, sill, floor and the empty mat behind them.

Usage: retouch_training.py <IMG_3187.jpg> <IMG_3187 retouched.png>
Needs OpenCV (pip install opencv-contrib-python-headless). All coordinates
are in the gallery crop, whose origin in the full photo is (OX, OY)."""
src, out = sys.argv[1], sys.argv[2]
full = cv2.imread(src)                 # imread applies the EXIF rotation
OX, OY, CW, CH = 335, 2200, 3365, 2300
a = full[OY:OY + CH, OX:OX + CW].astype(np.float32)
H, W = a.shape[:2]
hsv = cv2.cvtColor(a.astype(np.uint8), cv2.COLOR_BGR2HSV).astype(int)
hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
rng = np.random.default_rng(3)
yy, xx = np.mgrid[0:H, 0:W]


def poly(pts):
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, [np.array(pts, np.int32)], 255)
    return m > 0


def grow(m, r):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    return cv2.dilate(m.astype(np.uint8), k) > 0


def clean(m, r=4):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, k)
    return cv2.morphologyEx(m, cv2.MORPH_CLOSE, k) > 0


def soft(m, r=3):
    return cv2.GaussianBlur(m.astype(np.float32), (0, 0), r)[..., None]


def noise(sd, blur=1.0):
    n = rng.normal(0, sd, (H, W)).astype(np.float32)
    return cv2.GaussianBlur(n, (0, 0), blur)[..., None]


def highpass(patch, r=6):
    return patch - cv2.GaussianBlur(patch, (0, 0), r)


def tile(patch, shape):
    reps = (shape[0] // patch.shape[0] + 1, shape[1] // patch.shape[1] + 1, 1)
    return np.tile(patch, reps)[:shape[0], :shape[1]]


def inpaint(img, mask, r=9):
    return cv2.inpaint(np.clip(img, 0, 255).astype(np.uint8),
                       mask.astype(np.uint8) * 255, r, cv2.INPAINT_TELEA).astype(np.float32)


def pushpull(img, known):
    w = known.astype(np.float32)
    S, Wt = [img * w[..., None]], [w]
    while min(Wt[-1].shape) > 8:
        S.append(cv2.resize(S[-1], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
        Wt.append(cv2.resize(Wt[-1], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
    f = S[-1] / np.maximum(Wt[-1], 1e-4)[..., None]
    for k in range(len(S) - 2, -1, -1):
        up = cv2.resize(f, (S[k].shape[1], S[k].shape[0]), interpolation=cv2.INTER_LINEAR)
        alpha = np.clip(Wt[k] * 3, 0, 1)[..., None]
        f = alpha * S[k] / np.maximum(Wt[k], 1e-4)[..., None] + (1 - alpha) * up
    return f

# --- Protect Swaran and Manju -------------------------------------------
legs = (hue >= 7) & (hue <= 18) & (sat > 158) & (val > 30)
legs = cv2.morphologyEx(legs.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
n, lab, stats, _ = cv2.connectedComponentsWithStats(legs)
legs = lab == (np.argmax(stats[1:, 4]) + 1)
legs |= poly([(1700, 520), (1790, 520), (1830, 580), (1843, 620), (1842, 700),
              (1828, 740), (1826, 800), (1830, 860), (1828, 1000), (1821, 1060),
              (1810, 1100), (1790, 1170), (1700, 1170)])            # far calf
legs = cv2.morphologyEx(legs.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)) > 0
ff = legs.astype(np.uint8) * 255
cv2.floodFill(ff, np.zeros((H + 2, W + 2), np.uint8), (0, 0), 255)
legs |= ff == 0
# Manju's sleeve and forearm, measured edge points from top to bottom.
MANJU_EDGE = [(2234, 700), (2228, 720), (2228, 800), (2208, 820), (2195, 840),
              (2185, 860), (2170, 880), (2151, 900), (2135, 920), (2119, 940),
              (2098, 960), (2073, 980), (2049, 1000), (2030, 1034), (2010, 1045),
              (1990, 1053), (1970, 1070), (1950, 1078), (1930, 1087), (1870, 1087),
              (1850, 1092)]
manju = poly([(2234, 0), (W, 0), (W, H), (1700, H), (1700, 1110)] + MANJU_EDGE[::-1])
ankle = poly([(1578, 1130), (1850, 1100), (1850, 1320), (1578, 1320)])  # her ankles in his hands
# A thin band along her thigh's pale top edge (measured: y = 541 - 0.296 (x - 1150)),
# which is too light for the colour key above.
thigh = poly([(1130, 541), (1600, 403), (1600, 440), (1130, 578)])
# The other student's arm, just above that edge, is close enough in colour
# to pass the key; nothing above the edge belongs to Swaran.
legs &= ~poly([(880, 300), (1600, 300), (1600, 400), (880, 612)])
keep = grow(legs, 3) | manju | ankle | thigh
out_a = a.copy()


def apply(fill, mask, r=2.0):
    """Blend fill in over mask, never touching Swaran or Manju."""
    global out_a
    m = soft(mask, r) * (1 - soft(keep, 1.2))
    out_a = out_a * (1 - m) + fill * m


# --- 1. Wall and floor behind the student holding the phone ---------------
shift = np.zeros_like(a)
shift[:, 150:] = a[:, :-150]
apply(shift, poly([(668, 420), (840, 420), (840, 740), (668, 740)]), 3)

# --- 2. Window post, glass and sill --------------------------------------
post = tile(a[335:385, 800:895], (H, 95, 3))
pf = out_a.copy(); pf[:, 800:895] = post
apply(pf, poly([(800, 380), (895, 380), (895, 668), (800, 668)]), 1.2)

sill = tile(a[615:700, 1900:2000], (85, W, 3))
sf = out_a.copy(); sf[615:700] = sill
apply(sf, poly([(895, 615), (1300, 615), (1300, 700), (895, 700)]), 1.2)

glass_box = poly([(895, 340), (1320, 340), (1320, 615), (895, 615)])
not_glass = glass_box & ~((val > 190) & (sat < 40))
not_glass = grow(not_glass, 8) & glass_box
not_glass |= poly([(958, 382), (988, 382), (1034, 478), (1000, 484)])  # faint edge beside the raised finger
glass_src = poly([(895, 300), (1600, 300), (1600, 615), (895, 615)])
clean_glass = glass_src & (val > 190) & (sat < 40) & ~grow(not_glass, 3) & ~grow(keep, 4)
gi = cv2.GaussianBlur(pushpull(out_a, clean_glass), (0, 0), 4)
apply(gi + noise(1.5, 0.8), not_glass, 1.5)

# --- 3. Floor where the lying student and her mat were --------------------
# Smooth light from the surrounding clean floor (push-pull fill), plus wood
# grain borrowed from a clean stretch of floor and scaled for distance.
top = 745 + 0.05 * (xx - 520)                  # far edge of the old mat
bot = 1131 + 0.047 * (xx - 100)                # near edge of the old mat
wall_line = np.where(xx < 450, 640 + (450 - xx) * 0.178, 646)   # foot of the walls
band = (yy > wall_line - 4) & (yy < top + 2) & (xx < 900)
# the lying student's head and the top of her shirt, above the old mat
person = grow(poly([(-5, 688), (178, 688), (178, 750), (-5, 750)]) |
              poly([(60, 752), (100, 728), (200, 710), (300, 698), (400, 692),
                    (455, 700), (512, 740), (560, 752)]), 6) & band
F = person | ((yy >= top - 3) & (yy <= bot + 22) & (xx < 1850))
F |= poly([(668, 734), (840, 734), (840, 775), (668, 775)])
area = (yy > wall_line + 3) & (yy < 1500) & (xx < 2300)
known = area & ~grow(F, 2) & ~grow(keep, 4) & (val > 95)
smooth = cv2.GaussianBlur(pushpull(out_a, known), (0, 0), 6)

# Wood grain from the clean floor just in front of the old mat, laid in
# overlapping random pieces that fade into each other (no visible tiling).
def quilt(src, h, w, th=200, tw=360, ov=90):
    acc = np.zeros((h + th, w + tw, 3), np.float32)
    wsum = np.zeros((h + th, w + tw, 1), np.float32)
    ramp_y = np.minimum(np.arange(th) + 1, th - np.arange(th)).clip(max=ov) / ov
    ramp_x = np.minimum(np.arange(tw) + 1, tw - np.arange(tw)).clip(max=ov) / ov
    win = (ramp_y[:, None] * ramp_x[None, :])[..., None].astype(np.float32)
    for y in range(0, h, th - ov):
        for x in range(0, w, tw - ov):
            sy = rng.integers(0, src.shape[0] - th)
            sx = rng.integers(0, src.shape[1] - tw)
            acc[y:y + th, x:x + tw] += src[sy:sy + th, sx:sx + tw] * win
            wsum[y:y + th, x:x + tw] += win
    return (acc / np.maximum(wsum, 1e-3))[:h, :w]

grain = np.zeros_like(a)
grain[640:1240, :1900] = quilt(highpass(a[1170:1480, 0:560], 8), 600, 1900) * 0.9
# Grain as brightness only, fading out toward the window glare on the right.
fade = np.clip((1750 - xx) / 550, 0.35, 1)[..., None]
grain_l = grain.mean(2, keepdims=True) * fade
apply(smooth * (1 + grain_l / 150) + noise(1.0, 0.8), F, 2)

# The sunlit strip along the foot of the left wall, continued under where
# the student's head was: copied from further right, following the slope
# of the wall.
sunlit = np.zeros_like(a)
sunlit[36:, :W - 200] = a[:-36, 200:]
apply(sunlit, (xx < 200) & (yy > wall_line - 6) & (yy < wall_line + 18), 2)

# --- 5. Bright floor beside Manju (feet, a foot, mat corners) -------------
zone = poly([(1820, 700)] + MANJU_EDGE + [(1820, 1092)])
bright = (val > 205) & (sat < 35)
stuff = grow(clean(zone & ~bright, 3), 9) & zone
clean_floor = grow(zone, 40) & bright & ~grow(stuff, 3) & ~grow(keep, 4)
ri = cv2.GaussianBlur(pushpull(out_a, clean_floor), (0, 0), 4)
apply(ri + noise(2.0, 1.0), stuff, 2)

res = full.copy()
res[OY:OY + CH, OX:OX + CW] = np.clip(out_a, 0, 255).astype(np.uint8)
cv2.imwrite(out, res)
