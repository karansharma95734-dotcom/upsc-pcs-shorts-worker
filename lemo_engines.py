"""
Lemo-Opuscar Multi-Engine Procedural Animation Renderer (V10)
9 genuinely distinct rendering engines + articulated moving characters.
Zero paid APIs, pure CPU (Pillow + NumPy), supports both 16:9 and 9:16.
"""

import glob
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------- FONT DISCOVERY (Linux / GitHub Actions + local) ----------------

def _find_font(patterns, fallback_size=26):
    for pat in patterns:
        hits = sorted(glob.glob(pat, recursive=True))
        if hits:
            return hits[0]
    return None

FONT_DEVA_BOLD = _find_font([
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/**/NotoSansDevanagari*Bold*.ttf",
    "/usr/share/fonts/**/Lohit-Devanagari.ttf",
]) or "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

FONT_DEVA_SERIF = _find_font([
    "/usr/share/fonts/truetype/noto/NotoSerifDevanagari-Bold.ttf",
    "/usr/share/fonts/**/NotoSerifDevanagari*Bold*.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
]) or FONT_DEVA_BOLD

FONT_LATIN_HAND = _find_font([
    "/usr/share/fonts/**/Caveat*Bold*.ttf",
    "/usr/share/fonts/**/Caveat*.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
]) or "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

FONT_LATIN_MONO = _find_font([
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/**/LiberationMono-Bold.ttf",
]) or "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

FONT_LATIN_SANS = _find_font([
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/**/LiberationSans-Bold.ttf",
]) or FONT_LATIN_MONO

_FONT_CACHE = {}

def get_font(path, size):
    key = (path, int(size))
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(path, int(size))
    return _FONT_CACHE[key]

def has_devanagari(s):
    return any("\u0900" <= ch <= "\u097f" for ch in (s or ""))

def is_dark(rgb):
    lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    return lum < 128

def mix_col(c1, c2, u):
    u = max(0.0, min(1.0, u))
    return (
        int(c1[0] * (1 - u) + c2[0] * u),
        int(c1[1] * (1 - u) + c2[1] * u),
        int(c1[2] * (1 - u) + c2[2] * u),
    )

def darken(c, f=0.72):
    return (int(max(0, min(255, c[0] * f))), int(max(0, min(255, c[1] * f))), int(max(0, min(255, c[2] * f))))

def lighten(c, f=0.25):
    return mix_col(c, (255, 255, 255), f)

def hash_f(a, b=0, c=0):
    n = int(a * 374761393 + b * 668265263 + c * 2147483647) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFFFF) / float(0xFFFFFF) - 0.5

def wobble_pts(pts, boil=0, amp=1.3, seg_len=24, closed=False):
    if len(pts) < 2 or amp <= 0.05:
        return pts
    out = []
    n = len(pts)
    limit = n if closed else n - 1
    for i in range(limit):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        dist = math.hypot(dx, dy)
        steps = max(1, int(dist / seg_len))
        nx, ny = (-dy / (dist + 1e-6), dx / (dist + 1e-6))
        for s in range(steps):
            u = s / float(steps)
            px = x0 + dx * u
            py = y0 + dy * u
            jit = hash_f(i * 31 + s * 7 + int(x0 * 0.1), boil * 11 + int(y0 * 0.1), 3) * amp
            out.append((px + nx * jit, py + ny * jit))
    if not closed:
        out.append(pts[-1])
    return out

# ---------------- SURFACE TEXTURE CACHE ----------------

_BG_CACHE = {}

def get_engine_background(style, W, H):
    """Build authentic textured background canvas cached per (slug, W, H)."""
    key = (style["slug"], W, H)
    if key in _BG_CACHE:
        return _BG_CACHE[key]

    engine = style["engine"]
    bg = style["bg"]
    a1 = style["accent1"]
    a2 = style["accent2"]
    sec = style["secondary"]
    rng = np.random.default_rng(abs(hash(style["slug"])) % 100000 + 7)

    base = np.zeros((H, W, 3), dtype=np.float32)
    base[:, :, 0], base[:, :, 1], base[:, :, 2] = bg

    yy, xx = np.mgrid[0:H, 0:W]
    nx = (xx - W * 0.5) / (W * 0.5)
    ny = (yy - H * 0.5) / (H * 0.5)
    tooth = np.ones((H, W), dtype=np.float32)

    if engine == "colored_pencil":
        low = rng.normal(0, 1, (max(2, H // 16), max(2, W // 16))).astype(np.float32)
        low_up = np.array(Image.fromarray(((low * 0.15 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0 - 0.5
        grain = rng.normal(0, 1, (H, W)).astype(np.float32)
        fibers = rng.normal(0, 1, (H, max(2, W // 8))).astype(np.float32)
        fibers_up = np.array(Image.fromarray(((fibers * 0.2 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BILINEAR), dtype=np.float32) / 255.0 - 0.5
        tooth = 1.0 + low_up * 0.06 + grain * 0.025 + fibers_up * 0.028
        tooth *= 1.0 - 0.06 * np.clip(nx * nx + ny * ny - 0.4, 0.0, 1.0)
        rgb = np.clip(base * tooth[:, :, None], 0, 255).astype(np.uint8)
        tmask = np.clip(0.84 + 0.24 * (low_up * 0.5 + grain * 0.35 + fibers_up * 0.35 + 0.5), 0.72, 1.05).astype(np.float32)

    elif engine == "chalkboard":
        # Dusty eraser smudges across slate board
        smudge = rng.normal(0, 1, (max(2, H // 28), max(2, W // 28))).astype(np.float32)
        smudge_up = np.array(Image.fromarray(((smudge * 0.2 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0 - 0.5
        grain = rng.normal(0, 1, (H, W)).astype(np.float32)
        base = base + (smudge_up * 22.0 + grain * 4.0)[:, :, None]
        vig = 1.0 - 0.18 * np.clip(nx * nx + ny * ny - 0.25, 0.0, 1.0)
        rgb = np.clip(base * vig[:, :, None], 0, 255).astype(np.uint8)
        tmask = np.ones((H, W), dtype=np.float32)

    elif engine == "blueprint":
        rgb = np.clip(base, 0, 255).astype(np.uint8)
        im = Image.fromarray(rgb)
        d = ImageDraw.Draw(im)
        grid_minor = mix_col(bg, a1, 0.12)
        grid_major = mix_col(bg, a1, 0.28)
        step = 32 if W >= H else 36
        for x in range(0, W, step):
            d.line([(x, 0), (x, H)], fill=grid_major if (x // step) % 4 == 0 else grid_minor, width=1)
        for y in range(0, H, step):
            d.line([(0, y), (W, y)], fill=grid_major if (y // step) % 4 == 0 else grid_minor, width=1)
        rgb = np.array(im, dtype=np.uint8)
        tmask = np.ones((H, W), dtype=np.float32)

    elif engine == "ink_wash":
        fibers = rng.normal(0, 1, (max(2, H // 6), max(2, W // 18))).astype(np.float32)
        fup = np.array(Image.fromarray(((fibers * 0.18 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0 - 0.5
        grain = rng.normal(0, 1, (H, W)).astype(np.float32)
        tooth = 1.0 + fup * 0.055 + grain * 0.018
        tooth *= 1.0 - 0.09 * np.clip(nx * nx + ny * ny - 0.35, 0.0, 1.0)
        rgb = np.clip(base * tooth[:, :, None], 0, 255).astype(np.uint8)
        tmask = np.clip(0.88 + 0.18 * (fup + 0.5), 0.78, 1.04).astype(np.float32)

    elif engine == "watercolor":
        # Soft pastel wet-edge blooms
        bloom = rng.normal(0, 1, (max(2, H // 24), max(2, W // 24))).astype(np.float32)
        bup = np.array(Image.fromarray(((bloom * 0.22 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0
        for cx_u, cy_u, rad, col in [(0.22, 0.28, 0.36, a1), (0.78, 0.24, 0.34, a2), (0.5, 0.72, 0.45, sec)]:
            dist = np.sqrt(((xx / W - cx_u) ** 2) + ((yy / H - cy_u) ** 2))
            w = np.clip(1.0 - dist / rad, 0.0, 1.0) ** 1.6 * (0.20 + 0.14 * bup)
            c_arr = np.array(col, dtype=np.float32)
            base = base * (1.0 - w[:, :, None]) + c_arr[None, None, :] * w[:, :, None]
        grain = rng.normal(0, 1, (H, W)).astype(np.float32) * 3.0
        rgb = np.clip(base + grain[:, :, None], 0, 255).astype(np.uint8)
        tmask = np.ones((H, W), dtype=np.float32)

    elif engine == "retro_crt":
        # Subtle phosphor radial glow + horizontal scanlines
        glow = np.clip(1.0 - 0.55 * (nx * nx + ny * ny), 0.35, 1.0)
        base = base * glow[:, :, None]
        scan = np.ones((H, 1, 1), dtype=np.float32)
        scan[1::3, :, :] = 0.78
        base = base * scan
        rgb = np.clip(base, 0, 255).astype(np.uint8)
        tmask = np.ones((H, W), dtype=np.float32)

    elif engine == "newsprint_dossier":
        grain = rng.normal(0, 1, (H, W)).astype(np.float32) * 5.0
        base = np.clip(base + grain[:, :, None], 0, 255)
        im = Image.fromarray(base.astype(np.uint8))
        d = ImageDraw.Draw(im)
        # Subtle halftone dot corner wash
        dot_c = mix_col(bg, style["fg"], 0.11)
        for y in range(18, H, 22):
            for x in range(18, W, 22):
                if (x < W * 0.22 and y < H * 0.25) or (x > W * 0.78 and y > H * 0.75):
                    d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=dot_c)
        # Double newsprint border rule
        d.rectangle((14, 14, W - 14, H - 14), outline=style["fg"], width=2)
        d.rectangle((20, 20, W - 20, H - 20), outline=mix_col(bg, style["fg"], 0.45), width=1)
        rgb = np.array(im, dtype=np.uint8)
        tmask = np.ones((H, W), dtype=np.float32)

    elif engine == "swiss_poster":
        # Bold split constructivist backdrop
        im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        split_x = int(W * 0.62) if W >= H else W
        split_y = H if W >= H else int(H * 0.48)
        if W >= H:
            d.rectangle((split_x, 0, W, H), fill=a1)
            d.ellipse((split_x - 110, int(H * 0.12), split_x + 110, int(H * 0.12) + 220), fill=sec)
        else:
            d.rectangle((0, 0, W, split_y), fill=a1)
            d.ellipse((int(W * 0.58), int(split_y * 0.18), int(W * 0.58) + 240, int(split_y * 0.18) + 240), fill=sec)
        rgb = np.array(im, dtype=np.uint8)
        tmask = np.ones((H, W), dtype=np.float32)

    else:  # data_studio
        im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        # Subtle diagonal ambient stripe band
        stripe_c = mix_col(bg, a1, 0.08)
        for off in range(-H, W + H, 68):
            d.polygon([(off, 0), (off + 24, 0), (off - H * 0.45 + 24, H), (off - H * 0.45, H)], fill=stripe_c)
        rgb = np.array(im, dtype=np.uint8)
        tmask = np.ones((H, W), dtype=np.float32)

    _BG_CACHE[key] = (rgb, tmask)
    return rgb, tmask

# ---------------- STYLE-AWARE DRAWING PRIMITIVES ----------------

def style_wobble(engine):
    if engine == "colored_pencil":
        return 1.35
    if engine == "chalkboard":
        return 1.15
    if engine == "ink_wash":
        return 1.65
    if engine == "watercolor":
        return 1.4
    return 0.0  # crisp geometric for blueprint, retro_crt, newsprint, swiss, data_studio

def s_poly(draw, pts, fill_color, outline_color, width, engine, boil=0, hatch=False, alpha=225):
    amp = style_wobble(engine)
    wpts = wobble_pts(pts, boil=boil, amp=amp, seg_len=26, closed=True)
    if fill_color is not None:
        if engine == "swiss_poster":
            # screenprint offset shadow!
            sh_pts = [(p[0] + 6, p[1] + 6) for p in wpts]
            draw.polygon(sh_pts, fill=(18, 18, 18, 65))
        draw.polygon(wpts, fill=(fill_color[0], fill_color[1], fill_color[2], alpha))

    if hatch and fill_color is not None and engine in ("colored_pencil", "ink_wash", "newsprint_dossier"):
        xs = [p[0] for p in wpts]
        ys = [p[1] for p in wpts]
        W, H = draw._image.size
        x0, y0, x1, y1 = int(max(0, min(xs))), int(max(0, min(ys))), int(min(W, max(xs))), int(min(H, max(ys)))
        bw, bh = x1 - x0, y1 - y0
        if bw > 6 and bh > 6:
            mask = Image.new("L", (bw, bh), 0)
            ImageDraw.Draw(mask).polygon([(p[0] - x0, p[1] - y0) for p in wpts], fill=255)
            hl = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            hd = ImageDraw.Draw(hl)
            hc = darken(fill_color, 0.65) + (85,)
            diag = bw + bh
            step = 9 if engine == "colored_pencil" else 13
            for d in range(-bh, bw + bh, step):
                hd.line([(d, 0), (d + bh * 0.7, bh)], fill=hc, width=1)
            draw._image.paste(hl, (x0, y0), Image.composite(hl.split()[3], Image.new("L", (bw, bh), 0), mask))

    if outline_color is not None:
        draw.line(wpts + [wpts[0]], fill=outline_color, width=width, joint="curve")

def s_line(draw, x0, y0, x1, y1, color, width, engine, boil=0):
    amp = style_wobble(engine)
    pts = wobble_pts([(x0, y0), (x1, y1)], boil=boil, amp=amp, seg_len=24, closed=False)
    draw.line(pts, fill=color, width=width, joint="curve")

def s_ellipse(draw, cx, cy, rx, ry, fill_color, outline_color, width, engine, boil=0, alpha=230):
    amp = style_wobble(engine)
    pts = []
    for i in range(20):
        ang = 2 * math.pi * i / 20
        j = hash_f(i * 19 + int(cx), boil * 7 + int(cy), 5) * amp
        pts.append((cx + (rx + j) * math.cos(ang), cy + (ry + j) * math.sin(ang)))
    if fill_color is not None:
        draw.polygon(pts, fill=(fill_color[0], fill_color[1], fill_color[2], alpha))
    if outline_color is not None:
        draw.line(pts + [pts[0]], fill=outline_color, width=width, joint="curve")

# ---------------- ARTICULATED ANIMATED CHARACTER ----------------

def draw_character(draw, x, foot_y, scale, phase, style, boil, walking=True,
                   dir_x=1, gesture="walk", carrying=None):
    engine = style["engine"]
    fg = style["fg"]
    a1 = style["accent1"]
    a2 = style["accent2"]
    sec = style["secondary"]
    bg = style["bg"]

    # Choose character palette adapted to engine!
    if engine in ("blueprint", "retro_crt"):
        skin = bg
        tunic = mix_col(bg, a1, 0.25)
        shawl = a2
        line_c = a1 if engine == "retro_crt" else fg
        lw = 3
    elif engine == "chalkboard":
        skin = mix_col(bg, fg, 0.2)
        tunic = mix_col(bg, a2, 0.3)
        shawl = a1
        line_c = fg
        lw = 3
    elif engine == "ink_wash":
        skin = mix_col(bg, fg, 0.14)
        tunic = mix_col(bg, fg, 0.72)
        shawl = a1
        line_c = fg
        lw = 2
    else:
        skin = (206, 152, 114)
        tunic = lighten(bg, 0.25) if not is_dark(bg) else mix_col(bg, (245, 240, 228), 0.85)
        shawl = a1
        line_c = fg
        lw = 2

    s = scale
    d = dir_x
    stride = math.sin(phase) if walking else 0.0
    bob = abs(math.cos(phase)) * 5.5 * s if walking else math.sin(phase * 0.8) * 2.0 * s

    # Ground shadow
    sh_col = darken(bg, 0.7) if not is_dark(bg) else mix_col(bg, a1, 0.18)
    s_ellipse(draw, x, foot_y + 2, 22 * s, 5 * s, sh_col, None, 1, engine, boil, alpha=95)

    hip_y = foot_y - 52 * s - bob
    sh_y = hip_y - 44 * s
    head_y = sh_y - 22 * s

    # Legs
    for sgn, col in [(-1, darken(skin, 0.85)), (1, skin)]:
        ang = sgn * stride * 0.48
        kx = x + d * math.sin(ang) * 25 * s
        ky = hip_y + math.cos(ang) * 25 * s
        fx = kx + d * math.sin(ang - 0.16 * max(0, -sgn * stride)) * 27 * s
        fy = min(foot_y, ky + math.cos(ang - 0.16 * max(0, -sgn * stride)) * 27 * s)
        s_line(draw, x + sgn * d * 3 * s, hip_y, kx, ky, col if engine not in ("blueprint", "retro_crt") else line_c, max(3, int(8 * s)), engine, boil)
        s_line(draw, kx, ky, fx, fy, col if engine not in ("blueprint", "retro_crt") else line_c, max(3, int(7 * s)), engine, boil)
        s_ellipse(draw, fx + d * 4 * s, fy, 8 * s, 4 * s, line_c, line_c, 1, engine, boil)

    # Tunic / Dhoti
    sway = (-d * 9 * s - stride * 7 * s) if walking else math.sin(phase) * 3 * s
    skirt = [(x - 14 * s, sh_y + 4 * s), (x + 14 * s, sh_y + 4 * s),
             (x + 18 * s + sway * 0.6, hip_y + 22 * s), (x - 18 * s + sway * 0.8, hip_y + 22 * s)]
    s_poly(draw, skirt, tunic, line_c, lw, engine, boil, hatch=True)

    # Flowing Shawl / Scarf
    shawl_pts = [(x - d * 12 * s, sh_y + 2 * s), (x + d * 13 * s, sh_y + 9 * s),
                 (x + d * 5 * s, hip_y + 2 * s), (x - d * 22 * s + sway * 1.1, hip_y + 12 * s + math.sin(phase * 1.7) * 4 * s)]
    s_poly(draw, shawl_pts, shawl, line_c, lw, engine, boil, hatch=False)

    # Neck + Head
    neck = [(x - 5 * s, sh_y + 8 * s), (x + 5 * s, sh_y + 8 * s), (x + 5 * s, head_y + 11 * s), (x - 5 * s, head_y + 11 * s)]
    s_poly(draw, neck, skin, line_c, 1, engine, boil)
    s_ellipse(draw, x, head_y, 14 * s, 15 * s, skin, line_c, lw, engine, boil)
    # Headband / hair
    hair = [(x - 13 * s, head_y - 3 * s), (x - 11 * s, head_y - 15 * s),
            (x + 5 * s, head_y - 16 * s), (x + 13 * s, head_y - 8 * s), (x - 7 * s, head_y - 6 * s)]
    s_poly(draw, hair, line_c, line_c, 1, engine, boil, alpha=235)
    # Eye
    draw.ellipse((x + d * 5 * s - 2, head_y - 2, x + d * 5 * s + 2, head_y + 2), fill=line_c)

    # Front Arm
    if gesture == "point":
        ex, ey = x + d * 20 * s, sh_y + 3 * s
        hx, hy = x + d * 42 * s, sh_y - 14 * s + math.sin(phase * 1.5) * 5 * s
    elif gesture == "wave":
        ex, ey = x + d * 18 * s, sh_y - 8 * s
        hx, hy = x + d * (26 + math.sin(phase * 2.5) * 9) * s, sh_y - 30 * s
    elif gesture == "pot":
        ex, ey = x + d * 23 * s, sh_y - 12 * s
        hx, hy = x + d * 13 * s, head_y - 26 * s
    else:
        fang = -stride * 0.5
        ex = x + d * math.sin(fang) * 19 * s
        ey = sh_y + math.cos(fang) * 19 * s
        hx = ex + d * math.sin(fang + 0.35) * 17 * s
        hy = ey + math.cos(fang + 0.35) * 17 * s

    s_line(draw, x + d * 4 * s, sh_y + 4 * s, ex, ey, skin if engine not in ("blueprint", "retro_crt") else line_c, max(3, int(6 * s)), engine, boil)
    s_line(draw, ex, ey, hx, hy, skin if engine not in ("blueprint", "retro_crt") else line_c, max(3, int(5 * s)), engine, boil)

    if carrying == "matka":
        px, py = x, head_y - 31 * s
        s_ellipse(draw, px, py, 15 * s, 13 * s, sec, line_c, lw, engine, boil)
        s_ellipse(draw, px, py - 11 * s, 8 * s, 4 * s, darken(sec, 0.7), line_c, lw, engine, boil)
    elif carrying == "scroll":
        s_poly(draw, [(hx - 6 * s, hy - 14 * s), (hx + 18 * s, hy - 14 * s), (hx + 18 * s, hy + 2 * s), (hx - 6 * s, hy + 2 * s)],
               a2, line_c, lw, engine, boil)

def draw_bullock_cart(draw, cx, ground_y, t, style, boil, scale=1.0):
    engine = style["engine"]
    fg = style["fg"]
    a1 = style["accent1"]
    a2 = style["accent2"]
    sec = style["secondary"]
    bg = style["bg"]
    s = scale
    wr = 36 * s
    for ox in [-62 * s, 32 * s]:
        wx, wy = cx + ox, ground_y - wr + 2
        s_ellipse(draw, wx, wy, wr, wr, mix_col(bg, sec, 0.4), fg, 3, engine, boil)
        s_ellipse(draw, wx, wy, wr * 0.76, wr * 0.76, bg, fg, 2, engine, boil, alpha=180)
        for k in range(8):
            ang = t * 2.8 + k * math.pi / 4
            s_line(draw, wx, wy, wx + math.cos(ang) * (wr - 2), wy + math.sin(ang) * (wr - 2), fg, 2, engine, boil)
    bed = [(cx - 98 * s, ground_y - 38 * s), (cx + 72 * s, ground_y - 38 * s),
           (cx + 80 * s, ground_y - 58 * s), (cx - 104 * s, ground_y - 58 * s)]
    s_poly(draw, bed, sec, fg, 2, engine, boil, hatch=True)
    s_ellipse(draw, cx - 54 * s, ground_y - 72 * s, 28 * s, 20 * s, a2, fg, 2, engine, boil)
    s_ellipse(draw, cx - 14 * s, ground_y - 76 * s, 25 * s, 22 * s, a1, fg, 2, engine, boil)
    # Humped bull pulling cart
    bx = cx + 150 * s
    bob = math.sin(t * 5.0) * 3 * s
    stride = math.sin(t * 5.0) * 11 * s
    s_line(draw, cx + 65 * s, ground_y - 46 * s, bx - 16 * s, ground_y - 62 * s, fg, 4, engine, boil)
    for lx_off, sgn in [(-30 * s, 1), (-12 * s, -1), (20 * s, -1), (34 * s, 1)]:
        fx = bx + lx_off + sgn * stride
        s_line(draw, bx + lx_off, ground_y - 44 * s + bob, fx, ground_y, fg, max(3, int(6 * s)), engine, boil)
    bull_col = mix_col(bg, fg, 0.16) if not is_dark(bg) else mix_col(bg, fg, 0.25)
    body = [(bx - 42 * s, ground_y - 42 * s + bob), (bx - 38 * s, ground_y - 78 * s + bob),
            (bx + 10 * s, ground_y - 82 * s + bob), (bx + 24 * s, ground_y - 98 * s + bob),
            (bx + 38 * s, ground_y - 80 * s + bob), (bx + 44 * s, ground_y - 44 * s + bob)]
    s_poly(draw, body, bull_col, fg, 2, engine, boil, hatch=True)
    hx, hy = bx + 54 * s, ground_y - 76 * s + bob * 1.2
    s_ellipse(draw, hx, hy, 18 * s, 12 * s, bull_col, fg, 2, engine, boil)
    s_line(draw, hx - 4 * s, hy - 10 * s, hx - 12 * s, hy - 26 * s, fg, 3, engine, boil)
    s_line(draw, hx + 4 * s, hy - 10 * s, hx + 16 * s, hy - 24 * s, fg, 3, engine, boil)

# ---------------- TEXT, TAGS, SUBTITLE SLIPS ----------------

def pick_font(text, size, serif=False):
    if has_devanagari(text):
        return get_font(FONT_DEVA_SERIF if serif else FONT_DEVA_BOLD, size)
    return get_font(FONT_LATIN_HAND if serif else FONT_LATIN_MONO, size)

def draw_header(draw, title, tag, style, W, H, boil):
    engine = style["engine"]
    fg = style["fg"]
    a1 = style["accent1"]
    a2 = style["accent2"]
    bg = style["bg"]
    portrait = H > W

    # Top style pill / masthead tag
    tag_f = get_font(FONT_LATIN_MONO if engine in ("blueprint", "retro_crt", "data_studio") else FONT_LATIN_HAND,
                     22 if portrait else 21)
    tb = draw.textbbox((0, 0), tag, font=tag_f)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tx, ty = 34, 30 if not portrait else 66
    pill_bg = bg if engine not in ("swiss_poster",) else (255, 255, 255)
    s_poly(draw, [(tx, ty), (tx + tw + 28, ty), (tx + tw + 28, ty + th + 14), (tx, ty + th + 14)],
           pill_bg, fg, 2, engine, boil, alpha=235)
    draw.text((tx + 14, ty + 6), tag, font=tag_f, fill=a1 if is_dark(bg) else fg)

    # Headline
    title_sz = 46 if portrait else 48
    tf = pick_font(title, title_sz, serif=True)
    # Trim gently if super long
    display_t = title if len(title) <= 32 else title[:30].rstrip() + "…"
    bb = draw.textbbox((0, 0), display_t, font=tf)
    mw, mh = bb[2] - bb[0], bb[3] - bb[1]
    hx = (W - mw) // 2 if not (engine == "data_studio" and not portrait) else 40
    hy = (ty + th + 32) if portrait else 82
    halo = bg if not is_dark(bg) else (0, 0, 0)
    for ox, oy in [(-2, 0), (2, 0), (0, -2), (0, 2)]:
        draw.text((hx + ox, hy + oy), display_t, font=tf, fill=halo + (180,))
    draw.text((hx, hy), display_t, font=tf, fill=fg)
    # Accent underline
    s_line(draw, hx, hy + mh + 10, hx + mw, hy + mh + 8, a1, 4, engine, boil)
    if engine == "newsprint_dossier":
        s_line(draw, 32, hy + mh + 20, W - 32, hy + mh + 20, fg, 2, engine, boil)

def draw_subtitle(draw, text, style, W, H, boil):
    if not text:
        return
    engine = style["engine"]
    fg = style["fg"]
    a1 = style["accent1"]
    bg = style["bg"]
    portrait = H > W
    font_sz = 28 if portrait else 24
    sf = pick_font(text, font_sz, serif=False)

    # Simple 2-line wrap if needed
    max_w = int(W * 0.84)
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textbbox((0, 0), test, font=sf)[2] <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:3]

    line_h = int(font_sz * 1.38)
    bw = max(draw.textbbox((0, 0), ln, font=sf)[2] for ln in lines) + 52
    bh = len(lines) * line_h + 24
    bx = (W - bw) // 2
    by = H - bh - (120 if portrait else 26)

    box_bg = mix_col(bg, (255, 255, 255), 0.35) if not is_dark(bg) else mix_col(bg, (0, 0, 0), 0.35)
    s_poly(draw, [(bx, by), (bx + bw, by), (bx + bw, by + bh), (bx, by + bh)],
           box_bg, a1 if is_dark(bg) else fg, 2, engine, boil, alpha=238)
    draw.rectangle((bx + 6, by + 8, bx + 12, by + bh - 8), fill=a1)
    for i, ln in enumerate(lines):
        draw.text((bx + 26, by + 10 + i * line_h), ln, font=sf, fill=fg)

# ---------------- 5 REUSABLE ANIMATED SCENE STAGES ----------------

def draw_stage(draw, stage_idx, lt, t, style, W, H, boil):
    engine = style["engine"]
    fg = style["fg"]
    a1 = style["accent1"]
    a2 = style["accent2"]
    sec = style["secondary"]
    bg = style["bg"]
    portrait = H > W
    horizon_y = int(H * (0.56 if portrait else 0.62))
    stage = stage_idx % 5

    # Common ambient motion: birds / particles / radar rings
    if engine in ("blueprint", "retro_crt"):
        cx, cy = int(W * 0.78), int(H * (0.36 if portrait else 0.34))
        for r in [60, 105, 150]:
            s_ellipse(draw, cx, cy, r, r, None, mix_col(bg, a1, 0.45), 2, engine, boil)
        ang = t * 1.4
        s_line(draw, cx, cy, cx + math.cos(ang) * 148, cy + math.sin(ang) * 148, a2, 3, engine, boil)
    elif engine == "data_studio":
        # Live animated horizontal progress bars on right side
        bx0 = int(W * (0.14 if portrait else 0.56))
        by0 = int(H * (0.28 if portrait else 0.25))
        bar_w = int(W * (0.72 if portrait else 0.36))
        for i in range(4):
            prog = 0.38 + 0.52 * (0.5 + 0.5 * math.sin(t * 0.9 + i * 1.1))
            y = by0 + i * 38
            draw.rectangle((bx0, y, bx0 + bar_w, y + 20), fill=mix_col(bg, fg, 0.14))
            draw.rectangle((bx0, y, bx0 + int(bar_w * prog), y + 20), fill=a1 if i % 2 == 0 else a2)
    elif engine == "ink_wash":
        # Distant drifting sumi-e mountains & vermilion seal stamp
        mpts = [(-10, horizon_y - 30), (W * 0.25, horizon_y - 170), (W * 0.52, horizon_y - 95),
                (W * 0.78, horizon_y - 190), (W + 10, horizon_y - 110), (W + 10, horizon_y), (-10, horizon_y)]
        s_poly(draw, mpts, mix_col(bg, fg, 0.22), None, 1, engine, boil, alpha=180)
        # vermilion stamp
        stx, sty = W - 92, 34 if not portrait else 68
        draw.rectangle((stx, sty, stx + 48, sty + 48), fill=a1, outline=fg, width=2)
    else:
        # Drifting sketched birds / dust specks
        for i in range(4):
            bx = ((t * (28 + i * 8) + i * 240) % (W + 80)) - 40
            by = int(H * 0.24) + (i % 2) * 38 + math.sin(t * 2 + i) * 10
            flap = math.sin(t * 7 + i) * 6
            s_line(draw, bx - 12, by - flap, bx, by, fg, 2, engine, boil)
            s_line(draw, bx, by, bx + 12, by - flap, fg, 2, engine, boil)

    # Stage-specific animated world + characters
    if stage == 0:
        # River Valley + Walking Citizens
        river = [(-10, horizon_y - 45), (W + 10, horizon_y - 45), (W + 10, horizon_y + 28), (-10, horizon_y + 28)]
        s_poly(draw, river, mix_col(bg, a2, 0.45), fg, 2, engine, boil, hatch=True)
        for i in range(10):
            rx = ((i * 120 + t * 50) % (W + 60)) - 30
            ry = horizon_y - 26 + (i % 3) * 18
            s_line(draw, rx, ry, rx + 34, ry, (255, 255, 255) if is_dark(bg) else bg, 2, engine, boil)
        ground = [(-10, horizon_y + 28), (W + 10, horizon_y + 28), (W + 10, H + 10), (-10, H + 10)]
        s_poly(draw, ground, mix_col(bg, sec, 0.42), fg, 2, engine, boil, hatch=True)
        sc = 1.25 if portrait else 1.08
        x1 = int((lt * 46) % (W * 0.72)) + int(W * 0.14)
        x2 = x1 - int(95 * sc)
        draw_character(draw, x1, horizon_y + 72, sc, t * 5.0, style, boil, True, 1, "point")
        draw_character(draw, x2, horizon_y + 78, sc * 0.92, t * 5.0 + 1.3, style, boil, True, 1, "pot", "matka")

    elif stage == 1:
        # Cutaway City Skyline + Underground Flowing Conduit
        for i in range(4):
            hw = int(W * 0.19)
            hx = int(W * 0.08) + i * int(W * 0.22)
            hh = 115 + (i % 2) * 52
            hy = horizon_y - hh
            s_poly(draw, [(hx, hy), (hx + hw, hy), (hx + hw, horizon_y), (hx, horizon_y)],
                   mix_col(bg, sec, 0.50 if i % 2 == 0 else 0.32), fg, 2, engine, boil, hatch=True)
            s_poly(draw, [(hx + hw * 0.35, horizon_y - 46), (hx + hw * 0.65, horizon_y - 46),
                          (hx + hw * 0.65, horizon_y), (hx + hw * 0.35, horizon_y)],
                   mix_col(bg, fg, 0.45), fg, 1, engine, boil)
        # Soil cutaway + glowing underground channel
        ground = [(-10, horizon_y), (W + 10, horizon_y), (W + 10, H + 10), (-10, H + 10)]
        s_poly(draw, ground, mix_col(bg, sec, 0.62), fg, 2, engine, boil, hatch=True)
        cy0, cy1 = horizon_y + 58, horizon_y + 114
        s_poly(draw, [(int(W * 0.07), cy0), (int(W * 0.93), cy0), (int(W * 0.93), cy1), (int(W * 0.07), cy1)],
               a2, fg, 3, engine, boil)
        for i in range(12):
            fx = int(W * 0.09) + ((i * 82 + t * 88) % int(W * 0.78))
            s_line(draw, fx, cy0 + 18 + (i % 2) * 18, fx + 34, cy0 + 18 + (i % 2) * 18, (255, 255, 255), 3, engine, boil)
        sc = 1.15 if portrait else 1.0
        draw_character(draw, int(W * 0.30) + math.sin(t * 0.8) * 55, horizon_y + 6, sc, t * 4.5, style, boil, True, 1, "wave")
        draw_character(draw, int(W * 0.76) - ((lt * 40) % int(W * 0.45)), horizon_y + 10, sc, t * 5.0, style, boil, True, -1, "walk", "scroll")

    elif stage == 2:
        # Stepped Monument / Pool Cutaway + Animated Characters
        ground = [(-10, horizon_y), (W + 10, horizon_y), (W + 10, H + 10), (-10, H + 10)]
        s_poly(draw, ground, mix_col(bg, sec, 0.45), fg, 2, engine, boil, hatch=True)
        px0, px1 = int(W * 0.16), int(W * 0.84)
        py0, py1 = horizon_y + 12, horizon_y + 135
        s_poly(draw, [(px0, py0), (px1, py0), (px1, py1), (px0, py1)], a2, fg, 3, engine, boil)
        for si in range(4):
            sx = px0 + si * 28
            sy = py0 + si * 22
            s_poly(draw, [(sx, sy), (sx + 28, sy), (sx + 28, sy + 22), (sx, sy + 22)],
                   mix_col(bg, sec, 0.65), fg, 2, engine, boil)
        for i in range(9):
            rx = px0 + 95 + ((i * 70 + math.sin(t * 1.5 + i) * 18) % max(40, px1 - px0 - 140))
            ry = py0 + 30 + (i % 3) * 28
            s_line(draw, rx, ry, rx + 36, ry, (255, 255, 255), 2, engine, boil)
        sc = 1.15 if portrait else 1.02
        step_u = 0.5 + 0.5 * math.sin(t * 0.7)
        draw_character(draw, px0 + 30 + step_u * 68, py0 + 18 + step_u * 56, sc, t * 3.8, style, boil, True, 1, "walk")
        draw_character(draw, px1 + 26, horizon_y + 6, sc, t * 2.5, style, boil, False, -1, "pot", "matka")

    elif stage == 3:
        # Moving Bullock Cart + Spinning Wheels + Walking Companion
        ground = [(-10, horizon_y + 20), (W + 10, horizon_y + 20), (W + 10, H + 10), (-10, H + 10)]
        s_poly(draw, ground, mix_col(bg, sec, 0.42), fg, 2, engine, boil, hatch=True)
        cart_x = int(W * 0.22) + ((lt * 38) % int(W * 0.55))
        draw_bullock_cart(draw, cart_x, horizon_y + 62, t, style, boil, scale=1.08 if portrait else 0.96)
        sc = 1.08 if portrait else 0.96
        draw_character(draw, max(70, cart_x - 160), horizon_y + 68, sc, t * 5.2, style, boil, True, 1, "walk")

    else:
        # Timeline / Legacy Horizon + Marching Trio
        ground = [(-10, horizon_y + 16), (W + 10, horizon_y + 16), (W + 10, H + 10), (-10, H + 10)]
        s_poly(draw, ground, mix_col(bg, sec, 0.48), fg, 2, engine, boil, hatch=True)
        # Animated timeline line with glowing milestone dots
        ly = horizon_y - 46
        s_line(draw, int(W * 0.1), ly, int(W * 0.9), ly, a1, 4, engine, boil)
        for i in range(5):
            mx = int(W * 0.14) + i * int(W * 0.18)
            r = 12 if i == int(t) % 5 else 8
            s_ellipse(draw, mx, ly, r, r, a2 if r > 8 else bg, fg, 2, engine, boil)
        sc = 1.15 if portrait else 1.0
        base_x = int(W * 0.20) + ((lt * 36) % int(W * 0.52))
        draw_character(draw, base_x + 105, horizon_y + 62, sc, t * 4.8, style, boil, True, 1, "point")
        draw_character(draw, base_x + 25, horizon_y + 66, sc * 0.92, t * 4.8 + 1.0, style, boil, True, 1, "pot", "matka")
        draw_character(draw, base_x - 42, horizon_y + 70, sc * 0.68, t * 6.0 + 0.5, style, boil, True, 1, "wave")

def render_styled_frame(style, scene, scene_idx, t, lt, frame_idx, W=1280, H=720):
    """Render one complete animated frame in the selected Lemo-Opuscar style."""
    bg_rgb, tmask = get_engine_background(style, W, H)
    canvas = Image.fromarray(bg_rgb.copy(), mode="RGB").convert("RGBA")
    draw = ImageDraw.Draw(canvas, "RGBA")
    boil = (frame_idx // 2) % 3

    # Draw animated stage + moving characters (bright & populated from Frame 0!)
    draw_stage(draw, scene_idx, lt, t, style, W, H, boil)

    # Top style badge + scene title
    tag = f"{style['name'].upper()}  ·  SCENE {scene_idx + 1}"
    title = scene.get("title") or scene.get("headline") or style["name"]
    subtitle = scene.get("narration") or scene.get("subtitle") or ""
    draw_header(draw, title, tag, style, W, H, boil)
    draw_subtitle(draw, subtitle, style, W, H, boil)

    # Subtle bottom progress bar
    prog = max(0.02, min(1.0, t / max(1.0, scene.get("_total_dur", 30.0))))
    draw.rectangle((0, H - 6, int(W * prog), H), fill=style["accent1"])

    rgb = np.array(canvas.convert("RGB"), dtype=np.float32)
    if style["engine"] in ("colored_pencil", "ink_wash"):
        rgb = np.clip(rgb * tmask[:, :, None], 0, 255).astype(np.uint8)
    else:
        rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    return rgb
