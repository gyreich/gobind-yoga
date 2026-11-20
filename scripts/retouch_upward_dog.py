import sys
import cv2
import numpy as np

"""Paint the other students out of the upward-dog photo (used as the phone
hero and in the gallery): the shirtless student and the student in the
yellow top and striped pants on the left, and the arm and hair of a student
in the bottom-right corner, plus the safety label and lock on the door
frame by her head. Swaran stays exactly as photographed, except
that the bottom of her right wrist, which the corner student's arm hid, is
continued from her forearm.

Usage: retouch_upward_dog.py <upward-dog-cropped.png> <upward-dog retouched.png>
Needs OpenCV (opencv-contrib-python-headless)."""
src, out = sys.argv[1:3]
a = cv2.imread(src).astype(np.float32)
H, W = a.shape[:2]
yy, xx = np.mgrid[0:H, 0:W]
rng = np.random.default_rng(7)


def poly(pts):
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, [np.array(pts, np.int32)], 255)
    return m > 0


def grow(m, r):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    return cv2.dilate(m.astype(np.uint8), k) > 0


def soft(m, r):
    return cv2.GaussianBlur(m.astype(np.float32), (0, 0), r)[..., None]


def noise(sd, blur=0.8):
    n = rng.normal(0, sd, (H, W)).astype(np.float32)
    return cv2.GaussianBlur(n, (0, 0), blur)[..., None]


def pushpull(img, known):
    w = known.astype(np.float32)
    S, Wt = [img * w[..., None]], [w]
    while max(Wt[-1].shape) > 1:      # down to one pixel, so no hole is left unfilled
        h, w = Wt[-1].shape
        size = (max(1, (w + 1) // 2), max(1, (h + 1) // 2))
        S.append(cv2.resize(S[-1], size, interpolation=cv2.INTER_AREA).reshape(size[1], size[0], 3))
        Wt.append(cv2.resize(Wt[-1], size, interpolation=cv2.INTER_AREA).reshape(size[1], size[0]))
    f = S[-1] / np.maximum(Wt[-1], 1e-4)[..., None]
    for k in range(len(S) - 2, -1, -1):
        up = cv2.resize(f, (S[k].shape[1], S[k].shape[0]), interpolation=cv2.INTER_LINEAR)
        al = np.clip(Wt[k] * 3, 0, 1)[..., None]
        f = al * S[k] / np.maximum(Wt[k], 1e-4)[..., None] + (1 - al) * up
    return f


def pingpong(i, n):
    i = np.mod(i, 2 * n)
    return np.where(i < n, i, 2 * n - 1 - i)


# --- The two students on the left, up to Swaran's outline ------------------
# Measured edge points: the shirtless student's back (top), then Swaran's
# throat, shoulder and the side of her tank top down to the mat.
LEFT = [(0, 96), (50, 103), (100, 130), (150, 160), (200, 193), (250, 226),
        (293, 266), (300, 282), (330, 286), (400, 286), (424, 290),
        (421, 330), (412, 360), (400, 384), (392, 398), (370, 404),
        (330, 406), (300, 409), (280, 417), (266, 431), (258, 455),
        (259, 500), (258, 560), (255, 630), (236, 668), (227, 690),
        (220, 725), (213, 760), (211, 800), (222, 840), (235, 870),
        (250, 900), (267, 940), (282, 970), (292, 1000), (300, 1030),
        (306, 1050), (0, 1050)]
left = poly(LEFT)
# The sill above the hands, so it's rebuilt at one height across.
left |= poly([(290, 266), (424, 266), (424, 292), (290, 292)]) & ~poly([(400, 200), (460, 200), (460, 300), (424, 300), (418, 266)])
# Edge pixels of the navy pants that the outline leaves along her tank top.
navy = (a.max(2) < 140) & (a[..., 0] - a[..., 2] > 15)
left |= navy & grow(left, 10) & (yy > 820) & (yy < 1060)
swaran_left = grow(~left, 0) & (xx < 450)

# --- The corner student's arm and hair --------------------------------------
ARM = [(1031, 1036), (1000, 1056), (947, 1129), (900, 1189), (853, 1269),
       (800, 1333), (780, 1364), (760, 1388), (720, 1424), (680, 1456),
       (640, 1484), (612, 1512), (598, 1525), (1031, 1525)]
corner = poly(ARM)

out_a = a.copy()


def apply(fill, mask, r=1.0, keep=None):
    global out_a
    m = soft(mask, r)
    if keep is not None:
        m = m * (1 - soft(keep, 0.7))
    out_a = out_a * (1 - m) + fill * m


# Left: the room behind them runs in level bands, each continued from where
# it shows on the right of the photo (mirrored back and forth, so its own
# texture carries over without a visible repeat seam).
WALL_Y, BAND_Y, FLOOR_Y, TEAL_Y, STRIP_Y, MAT_Y = 283, 297, 434, 526, 788, 828
fill = a.copy()
xs = np.arange(W)
for y in range(WALL_Y, 1041):
    if y < FLOOR_Y:                 # sill and dark window band: plain
        fill[y] = a[y, 815:870].mean(0)
        continue
    elif y < TEAL_Y:
        sx0, n = 820, 180           # wood floor
    elif y < MAT_Y:
        sx0, n = 760, 240           # teal mat, dark edge line, wood strip
    else:
        continue
    fill[y] = a[y, sx0 + pingpong(xs - 40, n)]
# Below the wood strip, the dark mat the students sat on, continued up from
# where it shows under the striped pants.
mat = a[1060:1126].mean(0)
for y in range(MAT_Y, 1053):
    fill[y] = mat
fill[MAT_Y:MAT_Y + 3] *= 0.75      # its far edge
# Wall above: plain light paint, from the wall around.
bright = (a.min(2) > 200) & (a.max(2) - a.min(2) < 20)
wall = (yy < WALL_Y - 3) & ~grow(left, 4) & bright
fill[:WALL_Y + 2] = (pushpull(a, wall) + noise(1.0))[:WALL_Y + 2]
fill[WALL_Y:1053] += noise(1.5)[WALL_Y:1053]
apply(fill, grow(left, 2), 1.0, keep=~grow(left, 2) & (xx < 460) & (yy > 180) & (yy < 1070))

# Bottom right: Swaran's thigh continues to the edge of the photo over the
# grey mat, with her purple mat below it.
upper = 960 + 0.54 * (xx - 800)      # top of her thigh against the grey mat
# underside of her thigh against her mat, rising past the arm as the thigh
# narrows toward her knee
lower = np.where(xx < 800, 1283 + 0.37 * (xx - 673), 1330 - 0.25 * (xx - 800))
gone = grow(corner, 2)
clean = ~gone
gray_z, maroon_z, purple_z = yy < upper, (yy >= upper) & (yy < lower), yy >= lower
arm_sw = (xx >= 575) & (xx <= 680) & (yy > 1330)          # her forearm
gray_k = gray_z & clean & (xx > 720) & (yy > 830) & (yy < upper - 4)
maroon_k = maroon_z & clean & (xx > 690) & (yy > upper + 5) & (yy < lower - 4)
purple_k = purple_z & clean & ~grow(arm_sw, 4) & (yy > lower + 5) & (xx > 300)
fill = np.where(gray_z[..., None], pushpull(a, gray_k),
                np.where(maroon_z[..., None], pushpull(a, maroon_k), pushpull(a, purple_k)))
fill = cv2.GaussianBlur(fill, (0, 0), 3) + noise(2.0, 0.8)
# a soft shadow along the underside of the thigh
fill *= 1 - 0.25 * np.exp(-((yy - lower) / 6.0) ** 2)[..., None] * (yy > lower)[..., None]
# Purple mat texture, lifted from the clean mat left of her arm.
tex = a[1330:1440, 300:560]
tex = tex - cv2.GaussianBlur(tex, (0, 0), 6)
reps = (H // tex.shape[0] + 1, W // tex.shape[1] + 1, 1)
fill += np.where(purple_z[..., None], np.tile(tex, reps)[:H, :W] * 0.9, 0)
apply(fill, gone & ~(arm_sw & (yy > 1450)), 1.0, keep=arm_sw & (yy <= 1458))

# Her wrist below where the arm crossed it: her forearm, carried down.
wrist = np.zeros_like(a)
wrist[1450:] = a[1375:1375 + H - 1450]
apply(wrist, gone & arm_sw & (yy > 1450), 0.8)

# The safety label and lock plate on the door frame by her head: plain dark
# frame, from the frame around them.
hw = poly([(915, 96), (986, 96), (986, 286), (1013, 286), (1016, 420), (897, 420),
           (894, 308), (897, 290), (906, 200)])
near = grow(hw, 30) & ~grow(hw, 3) & (xx > 880) & (yy > 40) & (yy < 430)
dark = near & (out_a.max(2) < 90)
fill = cv2.GaussianBlur(pushpull(out_a, dark), (0, 0), 2) + noise(1.5, 0.8)
apply(fill, grow(hw, 2), 1.2)

cv2.imwrite(out, np.clip(out_a, 0, 255).astype(np.uint8))
