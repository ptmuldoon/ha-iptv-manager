"""Draw the IPTV Manager brand icon (pure Python, signed-distance shapes, AA)."""
import math, struct, sys, zlib

def png(path, w, h, rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))

def box(px, py, cx, cy, hw, hh, r):
    qx, qy = abs(px - cx) - hw + r, abs(py - cy) - hh + r
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r

def seg(px, py, ax, ay, bx, by, r):
    pax, pay, bax, bay = px - ax, py - ay, bx - ax, by - ay
    h = max(0, min(1, (pax * bax + pay * bay) / (bax * bax + bay * bay)))
    return math.hypot(pax - bax * h, pay - bay * h) - r

SLANT = 0.14   # italic slant of the lettering
LR = 12        # half the letter stroke width
WHITE = (255, 255, 255)
CYAN = (0x7F, 0xE6, 0xFF)          # "TV"
SCREEN = (0x08, 0x1A, 0x3D)        # dark navy screen, so the neon glow shows
GLOW_SIZE = 9.0                    # glow falloff in px (at 512)
GLOW_ALPHA = 0.75

def ip(px, py):
    """Distance to bold rounded "IP" (y 222..310)."""
    t, b = 222, 310
    i = seg(px, py, 133, t, 133, b, LR)
    p_stem = seg(px, py, 168, t, 168, b, LR)
    p_bowl = max(abs(box(px, py, 190, 249, 22, 27, 22)) - LR, 168 - px)
    return min(i, p_stem, p_bowl)

def tv(px, py):
    """Distance to bold rounded "TV"."""
    t, b = 222, 310
    t_bar = seg(px, py, 244, t, 294, t, LR)
    t_stem = seg(px, py, 269, t, 269, b, LR)
    v = min(seg(px, py, 326, t, 352, b, LR), seg(px, py, 378, t, 352, b, LR))
    return min(t_bar, t_stem, v)

def cov(d): return max(0.0, min(1.0, 0.5 - d))

def mix(c, col, w): return [c[i] * (1 - w) + col[i] * w for i in range(3)]

def glow(d):
    """Soft neon halo outside a shape (d in px at 512)."""
    return GLOW_ALPHA * math.exp(-max(d, 0.0) / GLOW_SIZE) if d < 60 else 0.0

def render(size):
    k = size / 512.0
    top, bot = (0x29, 0x86, 0xF0), (0x0D, 0x47, 0xA1)
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            px, py = (x + 0.5) / k, (y + 0.5) / k
            a = cov(box(px, py, 256, 256, 256, 256, 112) * k)
            if a == 0:
                row += (0, 0, 0, 0); continue
            t = py / 512
            c = [top[i] * (1 - t) + bot[i] * t for i in range(3)]
            screen = box(px, py, 256, 266, 160, 112, 40)
            c = mix(c, SCREEN, cov(screen * k))                       # dark screen
            sx = px + (py - 266) * SLANT                              # slanted lettering
            d_ip, d_tv = ip(sx, py), tv(sx, py)
            c = mix(c, WHITE, glow(d_ip) * 0.8)                       # neon halos
            c = mix(c, CYAN, glow(d_tv))
            frame = min(abs(screen) - 15,                             # TV outline, 30 px stroke
                        seg(px, py, 256, 152, 198, 92, 13), seg(px, py, 256, 152, 314, 92, 13),
                        box(px, py, 256, 412, 64, 13, 13))            # antennas, stand
            c = mix(c, WHITE, cov(frame * k))
            c = mix(c, WHITE, cov(d_ip * k))                          # letters on top
            c = mix(c, CYAN, cov(d_tv * k))
            row += (round(c[0]), round(c[1]), round(c[2]), round(a * 255))
        rows.append(row)
    return rows

# ------------------------------------------------------------------- logo
# Letters are drawn in "units": cap height 100 (y 0 top .. 100 bottom), stroke
# centre lines only; r is half the stroke width in units.

def _bowl(u, v, r, w=50, h=56):
    """Rounded bowl of P/R, open on the left (joins the stem at u=0)."""
    return max(abs(box(u, v, w / 2, h / 2, w / 2, h / 2, min(w, h) / 2)) - r, -u)

GLYPHS = {
    "I": (0, lambda u, v, r: seg(u, v, 0, 0, 0, 100, r)),
    "P": (50, lambda u, v, r: min(seg(u, v, 0, 0, 0, 100, r), _bowl(u, v, r))),
    "T": (60, lambda u, v, r: min(seg(u, v, 0, 0, 60, 0, r), seg(u, v, 30, 0, 30, 100, r))),
    "V": (64, lambda u, v, r: min(seg(u, v, 0, 0, 32, 100, r), seg(u, v, 64, 0, 32, 100, r))),
    "M": (74, lambda u, v, r: min(seg(u, v, 0, 100, 0, 0, r), seg(u, v, 0, 0, 37, 64, r),
                                  seg(u, v, 37, 64, 74, 0, r), seg(u, v, 74, 0, 74, 100, r))),
    "A": (68, lambda u, v, r: min(seg(u, v, 0, 100, 34, 0, r), seg(u, v, 34, 0, 68, 100, r),
                                  seg(u, v, 15, 64, 53, 64, r))),
    "N": (62, lambda u, v, r: min(seg(u, v, 0, 100, 0, 0, r), seg(u, v, 0, 0, 62, 100, r),
                                  seg(u, v, 62, 100, 62, 0, r))),
    "G": (68, lambda u, v, r: min(max(abs(box(u, v, 34, 50, 34, 50, 34)) - r,
                                      -box(u, v, 90, 15, 50, 39, 0)),   # cut the upper right
                                  seg(u, v, 40, 56, 68, 56, r), seg(u, v, 68, 56, 68, 72, r))),
    "E": (56, lambda u, v, r: min(seg(u, v, 0, 0, 0, 100, r), seg(u, v, 0, 0, 56, 0, r),
                                  seg(u, v, 0, 50, 46, 50, r), seg(u, v, 0, 100, 56, 100, r))),
    "R": (56, lambda u, v, r: min(seg(u, v, 0, 0, 0, 100, r), _bowl(u, v, r),
                                  seg(u, v, 26, 56, 56, 100, r))),
}
GAP, SPACE = 30, 80          # between letters / words, in units

def layout(word, x0):
    """[(x, glyph fn, width)] for a word starting at x0; returns (items, end x)."""
    items, x = [], x0
    for ch in word:
        w, fn = GLYPHS[ch]
        items.append((x, fn, w))
        x += w + GAP
    return items, x - GAP

def render_logo(height, dark):
    """Icon + "IPTV MANAGER" on transparent background, `height` px tall."""
    icon = render(height)
    k = height / 512.0
    unit = 1.36 * k                         # px per unit (cap height ~ 136/512 of logo height)
    bold_r, thin_r = 12, 8
    ip_col = CYAN if dark else (0x1A, 0x73, 0xE8)
    mg_col = (255, 255, 255) if dark else (0x26, 0x32, 0x38)
    ipt, end = layout("IPTV", 0)
    mgr, end = layout("MANAGER", end + SPACE)
    tx0 = height + 44 * k + bold_r * unit   # text start (px), after icon + gap
    ty0 = (height - 100 * unit) / 2         # cap top (px)
    width = int(tx0 + (end + bold_r) * unit + 6 * k) + 1
    words = [(ipt, bold_r, ip_col, SLANT), (mgr, thin_r, mg_col, 0.0)]
    rows = []
    for y in range(height):
        row = list(icon[y]) + [0, 0, 0, 0] * (width - height)
        v = ((y + 0.5) - ty0) / unit
        if -20 < v < 120:
            for x in range(height, width):
                u0 = ((x + 0.5) - tx0) / unit
                for items, r, col, slant in words:
                    u = u0 + (v - 50) * slant
                    d = min((fn(u - gx, v, r) for gx, fn, w in items
                             if gx - r - 2 <= u <= gx + w + r + 2), default=99)
                    a = cov(d * unit)
                    if a > 0:
                        i = x * 4
                        row[i:i + 4] = [col[0], col[1], col[2], round(a * 255)]
                        break
        rows.append(row)
    return width, rows

out = sys.argv[1]
png(f"{out}/icon@2x.png", 512, 512, render(512))
png(f"{out}/icon.png", 256, 256, render(256))
for name, h in (("logo", 256), ("logo@2x", 512)):
    for prefix, dark in (("", False), ("dark_", True)):
        w, rows = render_logo(h, dark)
        png(f"{out}/{prefix}{name}.png", w, h, rows)
print("ok")
