#!/usr/bin/env python3
"""Astral Age Sprint — procedural pilot video generator.

Everything is generated from scratch by this program: nebula skies, chrome
geometry, glowing sigils, the hooded traveller, and the synth-pad soundtrack.
No stock footage, images, music, fonts beyond system DejaVu, or borrowed art.
Renders 540x960 @ 24fps, upscaled to 1080x1920 by ffmpeg.
"""
import argparse, math, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

W, H = 540, 960
FPS = 24
DUR = 60.0
SHOT = DUR / 8.0
RNG = np.random.default_rng(20261207)

FONT_BIG = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# ---------------------------------------------------------------- palette
INDIGO = (10, 6, 32)
VIOLET = (58, 16, 92)
MAGENTA = (255, 77, 157)
TEAL = (45, 226, 197)
GOLD = (255, 210, 122)
PINK = (255, 120, 200)
CHROME_HI = (235, 242, 255)
CHROME_MID = (150, 170, 210)
CHROME_LO = (60, 70, 110)

def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

# ---------------------------------------------------------------- nebula base
def nebula_base(top, mid, bot, blobs, nstars=260, seed=0):
    """Pre-rendered sky: vertical gradient + soft colour blobs + stars."""
    rng = np.random.default_rng(seed)
    yy = np.linspace(0, 1, H)[:, None]
    xx = np.linspace(0, 1, W)[None, :]
    top = np.array(top, float); mid = np.array(mid, float); bot = np.array(bot, float)
    grad = np.zeros((H, W, 3))
    for c in range(3):
        g = np.where(yy < 0.5,
                     top[c] + (mid[c] - top[c]) * (yy / 0.5),
                     mid[c] + (bot[c] - mid[c]) * ((yy - 0.5) / 0.5))
        grad[:, :, c] = g
    for (cx, cy, r, col, amp) in blobs:
        d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / (r * r)
        fall = np.exp(-d2 * 3.0) * amp
        for c in range(3):
            grad[:, :, c] += fall * col[c]
    img = Image.fromarray(np.clip(grad, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(nstars):
        x = rng.uniform(0, W); y = rng.uniform(0, H)
        r = rng.uniform(0.5, 1.8)
        b = rng.uniform(120, 255)
        warm = rng.random() < 0.25
        col = (255, int(b * 0.85), int(b * 0.7)) if warm else (int(b * 0.85), int(b * 0.9), 255)
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (255,))
        if rng.random() < 0.06:  # cross flare on a few bright stars
            L = r * 5
            d.line([x - L, y, x + L, y], fill=col + (120,), width=1)
            d.line([x, y - L, x, y + L], fill=col + (120,), width=1)
    return img

def glow_layer():
    return Image.new("RGBA", (W // 2, H // 2), (0, 0, 0, 0))

def apply_glow(frame, glow, blur=6, strength=1.0):
    """Composite a half-res glow layer additively onto the frame."""
    g = glow.resize((W, H), Image.BICUBIC)
    if blur:
        g = g.filter(ImageFilter.GaussianBlur(blur))
    if strength != 1.0:
        a = g.split()[3].point(lambda v: int(v * strength))
        g.putalpha(a)
    return ImageChops.add(frame.convert("RGB"), g.convert("RGB").point(lambda v: v))

def vignette(frame, strength=70):
    yy, xx = np.mgrid[0:H, 0:W]
    dx = (xx - W / 2) / (W / 2); dy = (yy - H / 2) / (H / 2)
    dist = np.clip(np.sqrt(dx * dx + dy * dy) - 0.55, 0, 1) ** 2
    arr = np.asarray(frame).astype(np.float32)
    arr *= (1 - dist[:, :, None] * (strength / 255.0))
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

def zoom(frame, t, z0=1.0, z1=1.10):
    z = z0 + (z1 - z0) * t
    w, h = int(W / z), int(H / z)
    x0, y0 = (W - w) // 2, (H - h) // 2
    return frame.crop((x0, y0, x0 + w, y0 + h)).resize((W, H), Image.LANCZOS)

# ---------------------------------------------------------------- traveller
def draw_traveller(d, x, y, s, rim=MAGENTA, staff=True, facing=1):
    """Hooded traveller silhouette, origin at feet centre, height ~ s."""
    dark = (8, 5, 20, 255)
    # cloak: wide trapezoid with wavy hem
    hem = s * 0.30
    pts = [(x - hem, y), (x - s * 0.16, y - s * 0.72), (x - s * 0.10, y - s * 0.86),
           (x + s * 0.10, y - s * 0.86), (x + s * 0.16, y - s * 0.72), (x + hem, y)]
    d.polygon(pts, fill=dark)
    # hood: pointed arc
    hx, hy, hr = x, y - s * 0.88, s * 0.115
    d.pieslice([hx - hr, hy - hr, hx + hr, hy + hr], 180, 360, fill=dark)
    d.polygon([(hx - hr, hy), (hx, hy - hr * 1.25), (hx + hr, hy)], fill=dark)
    # face shadow + faint rim on hood edge
    d.arc([hx - hr, hy - hr, hx + hr, hy + hr], 200, 340,
          fill=rim + (220,), width=max(2, int(s * 0.012)))
    # cloak rim light on one side
    d.line([(x + s * 0.16, y - s * 0.72), (x + hem, y)], fill=rim + (180,), width=max(2, int(s * 0.010)))
    # belt glow
    d.line([(x - s * 0.13, y - s * 0.42), (x + s * 0.13, y - s * 0.42)], fill=TEAL + (160,), width=2)
    if staff:
        sx = x + s * 0.24 * facing
        d.line([sx, y - s * 0.05, sx, y - s * 1.02], fill=(150, 140, 200, 255), width=max(3, int(s * 0.014)))
        return (sx, y - s * 1.05)
    return (x, y - s * 1.0)

def orb_glow(glow, cx, cy, r, col, pulse=1.0):
    g = ImageDraw.Draw(glow)
    x, y = cx / 2, cy / 2
    rr = r / 2 * pulse
    for k, a in ((1.5, 30), (0.95, 70), (0.5, 180)):
        g.ellipse([x - rr * k, y - rr * k, x + rr * k, y + rr * k], fill=col + (a,))
    g.ellipse([x - rr * 0.3, y - rr * 0.3, x + rr * 0.3, y + rr * 0.3], fill=(255, 255, 255, 235))

def rune_glyph(d, x, y, r, kind, col, rot=0.0):
    """Small geometric rune mark."""
    import math as m
    pts = []
    if kind == 0:  # triangle
        pts = [(x, y - r), (x + r, y + r), (x - r, y + r)]
        d.polygon(pts, outline=col, width=2)
    elif kind == 1:  # cross + circle
        d.ellipse([x - r, y - r, x + r, y + r], outline=col, width=2)
        d.line([x - r, y, x + r, y], fill=col, width=2)
        d.line([x, y - r, x, y + r], fill=col, width=2)
    elif kind == 2:  # zigzag
        d.line([(x - r, y + r), (x, y - r), (x + r, y + r)], fill=col, width=2)
    elif kind == 3:  # diamond dot
        d.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], outline=col, width=2)
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=col)
    else:  # fork
        d.line([(x, y + r), (x, y - r)], fill=col, width=2)
        d.line([(x, y), (x - r, y - r)], fill=col, width=2)
        d.line([(x, y), (x + r, y - r)], fill=col, width=2)

def sigil_circle(d, cx, cy, r, t, col, alpha=255):
    """Rotating double ring of rune glyphs."""
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col + (alpha,), width=3)
    d.ellipse([cx - r * 0.82, cy - r * 0.82, cx + r * 0.82, cy + r * 0.82], outline=col + (int(alpha * 0.7),), width=2)
    n = 12
    for k in range(n):
        a = 2 * math.pi * (k / n) + t * 0.25
        gx, gy = cx + r * 0.91 * math.cos(a), cy + r * 0.91 * math.sin(a)
        rune_glyph(d, gx, gy, 9, k % 5, col + (alpha,))
    # inner triangle
    tri = [(cx + r * 0.5 * math.cos(a), cy + r * 0.5 * math.sin(a))
           for a in (-math.pi / 2, math.pi / 6, 5 * math.pi / 6)]
    d.polygon(tri, outline=col + (int(alpha * 0.85),), width=2)

def chrome_poly(d, pts, hi=CHROME_HI, mid=CHROME_MID, lo=CHROME_LO):
    """Fake chrome: vertical gradient bands clipped to polygon + bright edge."""
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    grad = Image.new("RGB", (W, H))
    gd = ImageDraw.Draw(grad)
    ys = [p[1] for p in pts]; y0, y1 = min(ys), max(ys)
    bands = [lo, mid, hi, mid, lo, hi, mid]
    for i, c in enumerate(bands):
        ya = y0 + (y1 - y0) * i / len(bands)
        yb = y0 + (y1 - y0) * (i + 1) / len(bands)
        gd.rectangle([0, ya, W, yb], fill=c)
    frame = Image.new("RGB", (W, H))
    frame.paste(grad, (0, 0), mask)
    return frame

# ---------------------------------------------------------------- shot bases
BASES = {}
def base(i):
    if i in BASES:
        return BASES[i]
    if i == 0:
        img = nebula_base((8, 5, 28), (46, 14, 78), (120, 30, 90),
                          [(0.7, 0.28, 0.45, (150, 40, 120), 0.9),
                           (0.2, 0.55, 0.4, (30, 90, 140), 0.8),
                           (0.5, 0.85, 0.5, (180, 60, 60), 0.5)], seed=1)
    elif i == 1:
        img = nebula_base((6, 6, 30), (30, 16, 70), (70, 24, 80),
                          [(0.5, 0.3, 0.5, (90, 40, 140), 0.9),
                           (0.85, 0.7, 0.35, (40, 120, 130), 0.7)], seed=2)
    elif i == 2:
        img = nebula_base((5, 4, 22), (20, 10, 50), (40, 14, 60),
                          [(0.5, 0.4, 0.45, (60, 30, 110), 0.8),
                           (0.5, 0.75, 0.4, (140, 40, 110), 0.6)], seed=3)
    elif i == 3:
        img = nebula_base((8, 6, 34), (40, 16, 80), (90, 30, 90),
                          [(0.5, 0.2, 0.5, (120, 50, 130), 0.9),
                           (0.5, 0.6, 0.4, (40, 100, 140), 0.7)], seed=4)
    elif i == 4:
        img = nebula_base((10, 6, 36), (70, 20, 100), (140, 40, 110),
                          [(0.3, 0.35, 0.5, (160, 50, 130), 1.0),
                           (0.75, 0.5, 0.45, (40, 110, 150), 0.9),
                           (0.5, 0.8, 0.4, (200, 80, 90), 0.6)], seed=5)
    elif i == 5:
        img = nebula_base((6, 5, 26), (34, 14, 66), (80, 26, 86),
                          [(0.5, 0.35, 0.5, (130, 45, 130), 0.9),
                           (0.2, 0.7, 0.4, (40, 120, 130), 0.7)], seed=6)
    elif i == 6:
        img = nebula_base((12, 8, 40), (90, 30, 90), (220, 110, 90),
                          [(0.5, 0.75, 0.55, (230, 130, 80), 1.0),
                           (0.25, 0.3, 0.45, (120, 50, 140), 0.8)], seed=7)
    else:
        img = nebula_base((8, 5, 30), (52, 16, 86), (110, 30, 92),
                          [(0.5, 0.3, 0.5, (150, 45, 125), 0.9),
                           (0.8, 0.65, 0.4, (40, 110, 140), 0.7)], seed=8)
    BASES[i] = img
    return img

def draw_planet(d, cx, cy, r, ring=True):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(178, 70, 135))
    # shading + bands
    d.ellipse([cx - r, cy - r * 0.1, cx + r, cy + r * 0.55], fill=(205, 105, 160))
    d.ellipse([cx - r * 0.7, cy - r * 0.75, cx + r * 0.25, cy - r * 0.25], fill=(228, 150, 190))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 200, 230), width=2)
    if ring:
        d.ellipse([cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42],
                  outline=(255, 210, 122, 220), width=5)
        d.ellipse([cx - r * 1.6, cy - r * 0.3, cx + r * 1.6, cy + r * 0.3],
                  outline=(255, 240, 200, 140), width=3)

# ---------------------------------------------------------------- shots
def shot0(t, u):  # First Light — traveller on cliff, ringed planet
    f = zoom(base(0), t, 1.0, 1.08).convert("RGB")
    d = ImageDraw.Draw(f, "RGBA")
    draw_planet(d, 390, 250, 105)
    glow = glow_layer()
    orb_glow(glow, 390, 250, 60, (255, 120, 200), 1.0)
    # cliff
    cliff = [(0, 960), (0, 800), (120, 760), (230, 780), (330, 740), (430, 770), (540, 730), (540, 960)]
    d.polygon(cliff, fill=(6, 4, 16, 255))
    d.line([(0, 800), (120, 760), (230, 780), (330, 740), (430, 770), (540, 730)],
           fill=(255, 77, 157, 160), width=2)
    bob = math.sin(t * math.pi * 2) * 2
    draw_traveller(d, 270, 782 + bob, 210, rim=GOLD)
    # shooting star
    sx = 60 + t * 700
    d.line([sx, 120 - t * 120, sx + 60, 120 - t * 120 + 22], fill=(255, 255, 255, 200), width=2)
    f = apply_glow(f, glow)
    return vignette(f)

def shot1(t, u):  # Chrome Gate — giant tetrahedron
    f = zoom(base(1), t, 1.06, 1.0).convert("RGB")
    cx, cy = 270, 380
    pts = [(cx, cy - 260), (cx - 210, cy + 170), (cx + 210, cy + 170)]
    chrome = chrome_poly(ImageDraw.Draw(f), pts)
    f = ImageChops.add(f, chrome.point(lambda v: int(v * 0.55)))
    d = ImageDraw.Draw(f, "RGBA")
    # inner facet lines + bright edges
    d.polygon(pts, outline=(240, 245, 255, 255), width=3)
    d.line([cx, cy - 260, cx, cy + 170], fill=(255, 255, 255, 200), width=2)
    d.line([cx, cy + 170, cx - 210, cy + 170], fill=(120, 140, 190, 200), width=2)
    # horizon glow + ground mirror
    glow = glow_layer()
    orb_glow(glow, cx, cy + 170, 45, (45, 226, 197), 0.8 + 0.2 * math.sin(t * 4))
    orb_glow(glow, 270, 915, 25, (45, 226, 197), 0.8)
    d.polygon([(0, 960), (0, 700), (540, 700), (540, 960)], fill=(8, 6, 22, 255))
    d.line([(0, 700), (540, 700)], fill=(45, 226, 197, 150), width=2)
    draw_traveller(d, 270, 915, 230, rim=GOLD)
    f = apply_glow(f, glow)
    return vignette(f)

def shot2(t, u):  # Sigil Circle — kneeling traveller in rotating runes
    f = zoom(base(2), t, 1.0, 1.06).convert("RGB")
    d = ImageDraw.Draw(f, "RGBA")
    glow = glow_layer()
    pulse = 0.85 + 0.15 * math.sin(t * math.pi * 2)
    orb_glow(glow, 270, 560, 60, (255, 77, 157), pulse)
    sigil_circle(d, 270, 560, 185, t, MAGENTA)
    sigil_circle(d, 270, 560, 120, -t * 1.4, TEAL, alpha=200)
    # kneeling traveller (shorter, no staff)
    draw_traveller(d, 270, 700, 160, rim=MAGENTA, staff=False)
    f = apply_glow(f, glow)
    return vignette(f)

def shot3(t, u):  # Star Corridor — chrome pillars, walking traveller
    f = zoom(base(3), t, 1.0, 1.05).convert("RGB")
    d = ImageDraw.Draw(f, "RGBA")
    vx, vy = 270, 430  # vanishing point
    glow = glow_layer()
    orb_glow(glow, vx, vy, 30, (255, 255, 255), 1.0)
    # pillars converging
    for side in (-1, 1):
        for k in range(4):
            y0 = 960 - k * 130
            x_out = 270 + side * (330 - k * 60)
            x_in = 270 + side * (170 - k * 42)
            pts = [(x_out, 960), (x_out - side * 46, y0), (x_in, vy + k * 40), (x_in + side * 24, vy + k * 40)]
            d.polygon(pts, fill=(110 + k * 12, 120 + k * 12, 175 + k * 14, 255),
                      outline=(220, 235, 255, 220))
    # floor with glowing centre path
    d.polygon([(0, 960), (540, 960), (vx + 60, vy), (vx - 60, vy)], fill=(44, 32, 80, 255))
    d.polygon([(vx - 22, vy), (vx + 22, vy), (330, 960), (210, 960)], fill=(45, 226, 197, 46))
    d.line([(0, 960), (vx - 60, vy)], fill=(255, 77, 157, 130), width=3)
    d.line([(540, 960), (vx + 60, vy)], fill=(45, 226, 197, 130), width=3)
    d.line([(270, 960), (vx, vy)], fill=(45, 226, 197, 160), width=3)
    bob = abs(math.sin(t * math.pi * 6)) * 6
    draw_traveller(d, 270, 905 - bob, 280, rim=TEAL)
    f = apply_glow(f, glow)
    return vignette(f)

def shot4(t, u):  # Nebula Cathedral — arches + crystal stars
    f = zoom(base(4), t, 1.04, 1.0).convert("RGB")
    d = ImageDraw.Draw(f, "RGBA")
    glow = glow_layer()
    for k, (cx, cy, r) in enumerate([(270, 700, 260), (270, 700, 190), (270, 700, 120)]):
        col = [MAGENTA, TEAL, GOLD][k]
        d.arc([cx - r, cy - r, cx + r, cy + r], 180, 360, fill=col + (230,), width=6)
        orb_glow(glow, cx, cy - r, 16, col, 1.0)
    # crystal stars (4-point)
    for (x, y, s, col) in [(140, 300, 34, GOLD), (400, 220, 26, TEAL), (330, 420, 22, (255, 255, 255)), (190, 520, 18, PINK)]:
        tw = 1 + 0.25 * math.sin(t * 6 + x)
        pts = [(x, y - s * tw), (x + s * 0.25, y - s * 0.25), (x + s * tw, y),
               (x + s * 0.25, y + s * 0.25), (x, y + s * tw), (x - s * 0.25, y + s * 0.25),
               (x - s * tw, y), (x - s * 0.25, y - s * 0.25)]
        d.polygon(pts, fill=col + (230,))
    # floating orbs
    for k in range(5):
        ox = 70 + k * 100 + math.sin(t * 2 + k) * 12
        oy = 620 + ((k * 67) % 200) + math.cos(t * 1.5 + k) * 10
        orb_glow(glow, ox, oy, 9, TEAL if k % 2 else MAGENTA, 1.0)
    f = apply_glow(f, glow)
    return vignette(f)

def shot5(t, u):  # The Awakening — staff flare, sigil burst
    f = zoom(base(5), t, 1.0, 1.07).convert("RGB")
    d = ImageDraw.Draw(f, "RGBA")
    glow = glow_layer()
    flare = min(1.0, t * 1.6)
    sx, sy = 330, 300
    orb_glow(glow, sx, sy, 34 + 14 * flare, (255, 210, 122), 0.7 + 0.3 * flare)
    # expanding rings
    for k in range(3):
        rr = ((t * 260 + k * 90) % 300) + 20
        a = max(0, 200 - int(rr * 0.6))
        d.ellipse([270 - rr, 520 - rr * 0.6, 270 + rr, 520 + rr * 0.6], outline=(255, 210, 122, a), width=3)
    # light rays
    for k in range(8):
        a = 2 * math.pi * k / 8 + t * 0.2
        x2, y2 = sx + 320 * math.cos(a), sy + 320 * math.sin(a)
        d.line([sx, sy, x2, y2], fill=(255, 220, 150, int(60 * flare)), width=3)
    ox, oy = draw_traveller(d, 250, 880, 290, rim=GOLD)
    # staff tip at raised hand: draw staff to orb
    d.line([ox, oy + 40, sx, sy], fill=(40, 30, 70, 255), width=5)
    sigil_circle(d, 270, 560, 150 + 40 * flare, t * 0.5, GOLD, alpha=int(120 + 100 * flare))
    f = apply_glow(f, glow)
    return vignette(f)

def shot6(t, u):  # Planet Rise — chrome mandala over dawn horizon
    f = zoom(base(6), t, 1.05, 1.0).convert("RGB")
    d = ImageDraw.Draw(f, "RGBA")
    glow = glow_layer()
    # rising planet horizon
    d.ellipse([ -160, 620, 700, 1160], fill=(150, 60, 100))
    d.ellipse([ -160, 620, 700, 880], fill=(205, 120, 115))
    d.arc([-160, 480, 700, 860], 0, 180, fill=(170, 80, 112, 255), width=4)
    d.arc([-160, 580, 700, 1000], 0, 180, fill=(185, 95, 118, 255), width=4)
    d.arc([-160, 620, 700, 1160], 180, 360, fill=(255, 220, 160, 255), width=4)
    orb_glow(glow, 270, 640, 40, (255, 170, 110), 0.8)
    # chrome mandala: rotating rings + triangles
    cx, cy = 270, 300
    for k, r in enumerate([190, 145, 95]):
        col = [CHROME_HI, GOLD, TEAL][k]
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col + (220,), width=3)
        n = 6 + k * 2
        for j in range(n):
            a = 2 * math.pi * j / n + t * (0.3 if k % 2 == 0 else -0.3)
            x1, y1 = cx + r * math.cos(a), cy + r * math.sin(a)
            d.ellipse([x1 - 4, y1 - 4, x1 + 4, y1 + 4], fill=col + (255,))
    tri = [(cx + 55 * math.cos(a), cy + 55 * math.sin(a)) for a in (-math.pi / 2, math.pi / 6, 5 * math.pi / 6)]
    d.polygon(tri, outline=GOLD + (230,), width=3)
    f = apply_glow(f, glow)
    return vignette(f)

def shot7(t, u):  # Remember Me — traveller close-up + title
    f = zoom(base(7), t, 1.0, 1.06).convert("RGB")
    d = ImageDraw.Draw(f, "RGBA")
    glow = glow_layer()
    # big hooded figure, close
    cx = 270
    dark = (7, 4, 18, 255)
    s = 520
    y = 700
    pts = [(cx - 200, y), (cx - 110, y - 330), (cx - 70, y - 430), (cx + 70, y - 430),
           (cx + 110, y - 330), (cx + 200, y)]
    d.polygon(pts, fill=dark)
    hr = 95
    hx, hy = cx, y - 440
    d.pieslice([hx - hr, hy - hr, hx + hr, hy + hr], 180, 360, fill=dark)
    d.polygon([(hx - hr, hy), (hx, hy - hr * 1.55), (hx + hr, hy)], fill=dark)
    d.arc([hx - hr, hy - hr, hx + hr, hy + hr], 200, 340, fill=GOLD + (230,), width=4)
    # glowing eyes in the shadow
    ey = hy + 10
    for ex in (hx - 26, hx + 26):
        orb_glow(glow, ex, ey, 12, (255, 210, 122), 1.0 + 0.1 * math.sin(t * 5))
    # forehead mark: small gold triangle + teal dot
    tri = [(hx, hy - 78), (hx + 14, hy - 54), (hx - 14, hy - 54)]
    d.polygon(tri, outline=GOLD + (240,), width=2)
    d.ellipse([hx - 3, hy - 68, hx + 3, hy - 62], fill=TEAL + (255,))
    # title
    fnt_big = ImageFont.truetype(FONT_BIG, 64)
    fnt_small = ImageFont.truetype(FONT, 24)
    title = "ASTRAL AGE"
    tw = d.textlength(title, font=fnt_big)
    d.text((cx - tw / 2, 780), title, font=fnt_big, fill=(255, 240, 200, 255),
           stroke_width=2, stroke_fill=(120, 40, 90, 255))
    sub = "A NEW AGE SPACE FANTASY"
    sw = d.textlength(sub, font=fnt_small)
    d.text((cx - sw / 2, 860), sub, font=fnt_small, fill=(180, 220, 255, 230))
    f = apply_glow(f, glow)
    return vignette(f)

SHOTS = [shot0, shot1, shot2, shot3, shot4, shot5, shot6, shot7]

def render_frame(global_t):
    idx = min(7, int(global_t // SHOT))
    t = (global_t - idx * SHOT) / SHOT
    return SHOTS[idx](t, global_t)

# ---------------------------------------------------------------- audio
def make_audio(path):
    sr = 44100
    n = int(DUR * sr)
    tt = np.arange(n) / sr
    out = np.zeros(n)
    # chord progression: Am9 - Fmaj7 - Cmaj7 - G6, each 15s
    chords = [
        [110.0, 164.81, 196.0, 246.94, 329.63],   # A2 E3 G3 B3 E4
        [87.31, 130.81, 174.61, 220.0, 261.63],   # F2 C3 F3 A3 C4
        [130.81, 164.81, 196.0, 246.94, 329.63],  # C3 E3 G3 B3 E4
        [98.0, 146.83, 196.0, 246.94, 293.66],    # G2 D3 G3 B3 D4
    ]
    for ci, freqs in enumerate(chords):
        seg = slice(int(ci * 15 * sr), int(min((ci + 1) * 15, DUR) * sr))
        m = seg.stop - seg.start
        env = np.ones(m)
        a = int(3.0 * sr); r = int(3.0 * sr)
        env[:a] = np.linspace(0, 1, a) ** 2
        env[-r:] = np.linspace(1, 0, r) ** 2
        sig = np.zeros(m)
        st = np.arange(m) / sr
        for j, f0 in enumerate(freqs):
            for det in (-0.15, 0.15):
                f = f0 * (2 ** (det / 1200))
                ph = 2 * np.pi * f * st
                sig += np.sin(ph) * 0.5 + np.sin(2 * ph) * 0.18 + np.sin(3 * ph) * 0.07
        # gentle one-pole lowpass (vectorised)
        from scipy.signal import lfilter
        y = lfilter([alpha], [1, -(1 - alpha)], sig) if (alpha := 0.02) else sig
        out[seg] += y * env * 0.16
    # sparkle arpeggio (pentatonic, quiet, echoing)
    pent = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0]
    rng = np.random.default_rng(7)
    for k in range(48):
        st0 = k * 1.25 + rng.uniform(0, 0.4)
        f0 = pent[rng.integers(0, len(pent))]
        s0 = int(st0 * sr); L = int(1.1 * sr)
        if s0 + L > n:
            break
        st = np.arange(L) / sr
        note = np.sin(2 * np.pi * f0 * st) * np.exp(-st * 3.5) * 0.10
        out[s0:s0 + L] += note
        # echo
        e0 = s0 + int(0.32 * sr)
        if e0 + L < n:
            out[e0:e0 + L] += note * 0.35
    # soft wind noise swell (vectorised lowpass)
    from scipy.signal import lfilter
    noise = rng.standard_normal(n) * 0.012
    y = lfilter([0.005], [1, -0.995], noise)
    out += y * (0.6 + 0.4 * np.sin(2 * np.pi * tt / 30))
    # master: fade in/out, normalize, stereo widen
    out *= np.linspace(0, 1, int(2 * sr)).tolist() + [1] * (n - 2 * int(2 * sr)) if False else 1
    env = np.ones(n)
    env[: int(1.5 * sr)] = np.linspace(0, 1, int(1.5 * sr))
    env[-int(2 * sr):] = np.linspace(1, 0, int(2 * sr))
    out *= env
    peak = np.max(np.abs(out))
    out /= peak * 1.05
    stereo = np.stack([out, out * 0.92 + np.roll(out, 220) * 0.08], axis=1)
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    import wave
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    print("audio:", path, os.path.getsize(path))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=".")
    ap.add_argument("--seconds", type=float, default=DUR)
    ap.add_argument("--fps", type=int, default=FPS)
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    nframes = int(args.seconds * args.fps)
    wav = os.path.join(args.outdir, "pad.wav")
    make_audio(wav)
    mp4 = os.path.join(args.outdir, "video.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(args.fps),
           "-i", "-",
           "-i", wav,
           "-vf", "scale=1080:1920:flags=lanczos",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", mp4]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(nframes):
        gt = fi / args.fps
        frame = render_frame(gt)
        proc.stdin.write(np.asarray(frame.convert("RGB")).tobytes())
        if fi % 120 == 0:
            print(f"frame {fi}/{nframes} t={gt:.1f}s", flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        sys.exit(f"ffmpeg failed rc={proc.returncode}")
    print("video:", mp4, os.path.getsize(mp4))

if __name__ == "__main__":
    main()
