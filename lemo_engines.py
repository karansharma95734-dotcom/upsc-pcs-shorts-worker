"""
Lemo-Opuscar True-Rotation Multi-Engine Renderer (V12)
Fixes the repeated-fort bug permanently:
- Consecutive videos rotate BOTH style/palette (95 styles, 9 engines) AND structural
  layout architecture (6 genuinely different visual geometries: framed hero, split poster,
  orbital HUD, edge-to-edge cutaway strata, editorial broadsheet, animated bar race).
- Removed blind "punjab" -> empire_history keyword trap so farming/river/economy/science
  videos get their own distinct visuals instead of the same fort every time.
- Clean multi-line wrapped titles, zero tofu boxes, bright populated Frame 0.
"""

import glob
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------- FONT DISCOVERY ----------------

def _find_font(patterns):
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

FONT_LATIN_SERIF = _find_font([
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/**/LiberationSerif-Bold.ttf",
]) or "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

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
    return (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) < 128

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

def wrap_text(draw, text, font, max_w, max_lines=3):
    words = (text or "").split()
    if not words:
        return []
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textbbox((0, 0), test, font=font)[2] <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and draw.textbbox((0, 0), last + "…", font=font)[2] > max_w:
            last = last[:-1].rstrip()
        lines[-1] = last + "…"
    return lines

def pick_font(text, size, serif=False):
    if has_devanagari(text):
        return get_font(FONT_DEVA_SERIF if serif else FONT_DEVA_BOLD, size)
    return get_font(FONT_LATIN_SERIF if serif else FONT_LATIN_SANS, size)

# ---------------- SMART TOPIC LABEL (NO BLIND "PUNJAB" TRAP) ----------------

def detect_topic_label(text):
    t = (text or "").lower()
    if any(k in t for k in ["agrarian", "farmer", "crop", "tax", "revenue", "gdp", "inflation", "rbi", "budget",
                            "upi", "bank", "economy", "trade", "export", "market", "finance", "लगान", "किसान"]):
        return "ECONOMY & AGRARIAN"
    if any(k in t for k in ["geographic", "river", "satluj", "himalaya", "mountain", "monsoon", "climate",
                            "soil", "forest", "ocean", "glacier", "desert", "terrain", "नदी", "भूभाग", "सतलुज"]):
        return "GEOGRAPHY & TERRAIN"
    if any(k in t for k in ["article", "constitution", "parliament", "supreme court", "judiciary",
                            "president", "governor", "speaker", "bill", "amendment", "polity", "law", "rights"]):
        return "POLITY & CONSTITUTION"
    if any(k in t for k in ["isro", "space", "satellite", "ai", "quantum", "missile", "dna", "crispr",
                            "stem cell", "gene", "vaccine", "cyber", "solar", "nuclear", "science"]):
        return "SCIENCE & TECH"
    if any(k in t for k in ["indus", "harappa", "mohenjo", "sindhu", "vedic", "maurya", "gupta", "ashoka"]):
        return "ANCIENT CIVILIZATION"
    if any(k in t for k in ["battle", "war", "revolt", "1857", "fort", "ranjit", "khalsa", "maratha",
                            "mughal", "empire", "freedom", "namdhari", "kuka", "mutiny", "king"]):
        return "HISTORY & MOVEMENTS"
    return "UPSC / PCS BRIEF"

# ---------------- TEXTURED BACKGROUNDS ----------------

_BG_CACHE = {}

def get_engine_background(style, W, H):
    key = (style["slug"], W, H)
    if key in _BG_CACHE:
        return _BG_CACHE[key]

    engine = style["engine"]
    bg, a1, a2, sec, fg = style["bg"], style["accent1"], style["accent2"], style["secondary"], style["fg"]
    rng = np.random.default_rng(abs(hash(style["slug"])) % 100000 + 19)
    base = np.zeros((H, W, 3), dtype=np.float32)
    base[:, :, 0], base[:, :, 1], base[:, :, 2] = bg
    yy, xx = np.mgrid[0:H, 0:W]
    nx = (xx - W * 0.5) / (W * 0.5)
    ny = (yy - H * 0.5) / (H * 0.5)
    tmask = np.ones((H, W), dtype=np.float32)

    if engine in ("colored_pencil", "ink_wash"):
        low = rng.normal(0, 1, (max(2, H // 18), max(2, W // 18))).astype(np.float32)
        lup = np.array(Image.fromarray(((low * 0.16 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0 - 0.5
        grain = rng.normal(0, 1, (H, W)).astype(np.float32)
        tooth = (1.0 + lup * 0.065 + grain * 0.025) * (1.0 - 0.07 * np.clip(nx * nx + ny * ny - 0.35, 0, 1))
        rgb = np.clip(base * tooth[:, :, None], 0, 255).astype(np.uint8)
        tmask = np.clip(0.87 + 0.20 * (lup * 0.5 + grain * 0.3 + 0.5), 0.76, 1.04).astype(np.float32)
    elif engine == "chalkboard":
        sm = rng.normal(0, 1, (max(2, H // 28), max(2, W // 28))).astype(np.float32)
        sup = np.array(Image.fromarray(((sm * 0.2 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0 - 0.5
        rgb = np.clip((base + sup[:, :, None] * 24.0) * (1.0 - 0.18 * np.clip(nx * nx + ny * ny - 0.25, 0, 1))[:, :, None], 0, 255).astype(np.uint8)
    elif engine == "blueprint":
        im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        for x in range(0, W, 40):
            d.line([(x, 0), (x, H)], fill=mix_col(bg, a1, 0.26 if (x // 40) % 4 == 0 else 0.10), width=1)
        for y in range(0, H, 40):
            d.line([(0, y), (W, y)], fill=mix_col(bg, a1, 0.26 if (y // 40) % 4 == 0 else 0.10), width=1)
        rgb = np.array(im, dtype=np.uint8)
    elif engine == "watercolor":
        bl = rng.normal(0, 1, (max(2, H // 24), max(2, W // 24))).astype(np.float32)
        bup = np.array(Image.fromarray(((bl * 0.2 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0
        for cx_u, cy_u, rad, col in [(0.18, 0.22, 0.44, a1), (0.82, 0.48, 0.42, a2), (0.45, 0.85, 0.5, sec)]:
            dist = np.sqrt((xx / W - cx_u) ** 2 + (yy / H - cy_u) ** 2)
            w = np.clip(1.0 - dist / rad, 0, 1) ** 1.5 * (0.25 + 0.15 * bup)
            base = base * (1 - w[:, :, None]) + np.array(col, dtype=np.float32)[None, None, :] * w[:, :, None]
        rgb = np.clip(base, 0, 255).astype(np.uint8)
    elif engine == "retro_crt":
        for cx_u, cy_u, rad, col, st in [(0.5, 0.48, 0.72, sec, 0.38), (0.22, 0.22, 0.5, a2, 0.24), (0.8, 0.78, 0.55, a1, 0.20)]:
            dist = np.sqrt((xx / W - cx_u) ** 2 + (yy / H - cy_u) ** 2)
            w = np.clip(1.0 - dist / rad, 0, 1) ** 1.6 * st
            base = base * (1 - w[:, :, None]) + np.array(col, dtype=np.float32)[None, None, :] * w[:, :, None]
        scan = np.ones((H, 1, 1), dtype=np.float32)
        scan[1::4, :, :] = 0.85
        rgb = np.clip(base * scan, 0, 255).astype(np.uint8)
    elif engine == "newsprint_dossier":
        im = Image.fromarray(np.clip(base + rng.normal(0, 4.5, (H, W, 1)), 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        dot_c = mix_col(bg, fg, 0.12)
        for y in range(20, H, 26):
            for x in range(20, W, 26):
                if (x < W * 0.28 and y < H * 0.18) or (x > W * 0.72 and y > H * 0.82):
                    d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=dot_c)
        d.rectangle((18, 18, W - 18, H - 18), outline=fg, width=3)
        d.rectangle((26, 26, W - 26, H - 26), outline=mix_col(bg, fg, 0.45), width=1)
        rgb = np.array(im, dtype=np.uint8)
    elif engine == "swiss_poster":
        im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        if H > W:
            d.rectangle((0, 0, W, int(H * 0.36)), fill=a1)
            d.ellipse((W - 210, int(H * 0.25), W + 90, int(H * 0.25) + 300), fill=sec)
        else:
            d.rectangle((int(W * 0.62), 0, W, H), fill=a1)
            d.ellipse((int(W * 0.52), 40, int(W * 0.72), 296), fill=sec)
        rgb = np.array(im, dtype=np.uint8)
    else:  # data_studio
        im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        stripe_c = mix_col(bg, a1, 0.10)
        for off in range(-H, W + H, 74):
            d.polygon([(off, 0), (off + 26, 0), (off - H * 0.4 + 26, H), (off - H * 0.4, H)], fill=stripe_c)
        rgb = np.array(im, dtype=np.uint8)

    _BG_CACHE[key] = (rgb, tmask)
    return rgb, tmask

# ---------------- 6 GENUINELY DIFFERENT STRUCTURAL LAYOUTS ----------------

def draw_subtitle_card(draw, text, style, W, H, by_pos=None):
    if not text:
        return
    bg, fg, a1 = style["bg"], style["fg"], style["accent1"]
    portrait = H > W
    sf_sz = 33 if portrait else 24
    sf = pick_font(text, sf_sz, serif=False)
    lines = wrap_text(draw, text, sf, max_w=int(W * 0.82), max_lines=4 if portrait else 2)
    slh = int(sf_sz * 1.38)
    bw = max(draw.textbbox((0, 0), ln, font=sf)[2] for ln in lines) + 56
    bh = len(lines) * slh + 32
    bx = (W - bw) // 2
    by = by_pos if by_pos is not None else (int(H * 0.77) if portrait else (H - bh - 26))
    card_bg = mix_col(bg, (0, 0, 0), 0.44) if is_dark(bg) else (255, 252, 245)
    draw.rectangle((bx, by, bx + bw, by + bh), fill=card_bg, outline=a1, width=3)
    draw.rectangle((bx + 8, by + 10, bx + 15, by + bh - 10), fill=a1)
    for i, ln in enumerate(lines):
        draw.text((bx + 28, by + 15 + i * slh), ln, font=sf, fill=fg)

def layout_split_poster(draw, style, title, tag, subtitle, scene_idx, t, W, H):
    """LAYOUT 0: Bold 2-tone split poster with giant translucent scene number + bar graphic."""
    bg, fg, a1, a2, sec = style["bg"], style["fg"], style["accent1"], style["accent2"], style["secondary"]
    portrait = H > W
    # Solid bold top block (no inner bordered box!)
    top_h = int(H * (0.40 if portrait else 0.44))
    draw.rectangle((0, 0, W, top_h), fill=a1)
    fg_on_a1 = (255, 252, 244) if is_dark(a1) else (18, 18, 18)

    # Giant translucent index numeral
    idx_f = get_font(FONT_LATIN_SERIF, 210 if portrait else 150)
    num_str = f"0{scene_idx + 1}"
    draw.text((W - (310 if portrait else 240), 26), num_str, font=idx_f, fill=mix_col(a1, fg_on_a1, 0.22))

    # Tag & big bold stacked title
    tf = get_font(FONT_LATIN_MONO, 22 if portrait else 18)
    draw.text((54, 72 if portrait else 34), tag, font=tf, fill=fg_on_a1)
    hf = pick_font(title, 66 if portrait else 50, serif=False)
    lines = wrap_text(draw, title, hf, int(W * 0.86), 3 if portrait else 2)
    hy = 136 if portrait else 78
    for i, ln in enumerate(lines):
        draw.text((54, hy + i * int((66 if portrait else 50) * 1.18)), ln, font=hf, fill=fg_on_a1)

    # Lower half: clean full-width animated equalizer / stepped impact bars!
    by0 = top_h + (86 if portrait else 44)
    n_bars = 6
    gap = 24
    bw_bar = (W - 108 - gap * (n_bars - 1)) // n_bars
    max_bh = int(H * (0.28 if portrait else 0.28))
    for i in range(n_bars):
        u = 0.25 + 0.72 * (0.5 + 0.5 * math.sin(t * 1.5 + i * 0.85))
        bh = int(max_bh * u)
        bx0 = 54 + i * (bw_bar + gap)
        draw.rectangle((bx0, by0 + max_bh - bh, bx0 + bw_bar, by0 + max_bh), fill=a2 if i % 2 == 0 else sec, outline=fg, width=2)
    draw.line([(46, by0 + max_bh), (W - 46, by0 + max_bh)], fill=fg, width=4)
    draw_subtitle_card(draw, subtitle, style, W, H)

def layout_orbital_hud(draw, style, title, tag, subtitle, scene_idx, t, W, H):
    """LAYOUT 1: Edge-to-edge radar/orbital telemetry rings + crosshair (zero card box!)."""
    bg, fg, a1, a2, sec = style["bg"], style["fg"], style["accent1"], style["accent2"], style["secondary"]
    portrait = H > W
    cx, cy = W // 2, int(H * (0.52 if portrait else 0.54))
    max_r = int(min(W, H) * (0.36 if portrait else 0.30))

    # Concentric dashed-feel orbital rings
    for k, frac in enumerate([0.32, 0.58, 0.82, 1.0]):
        r = int(max_r * frac)
        col = a1 if k % 2 == 0 else a2
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=col, width=3 if k == 3 else 2)
        # Orbiting node dots
        ang = t * (0.9 + k * 0.35) * (1 if k % 2 == 0 else -1) + k * 1.4
        ox, oy = cx + math.cos(ang) * r, cy + math.sin(ang) * r
        draw.ellipse((ox - 12, oy - 12, ox + 12, oy + 12), fill=col, outline=fg, width=2)

    # Radar sweep line
    sw = t * 1.7
    draw.line([(cx, cy), (cx + math.cos(sw) * max_r, cy + math.sin(sw) * max_r)], fill=a1, width=5)
    draw.ellipse((cx - 26, cy - 26, cx + 26, cy + 26), fill=a2, outline=fg, width=3)

    # Top title anchored left
    tf = get_font(FONT_LATIN_MONO, 22 if portrait else 18)
    draw.text((48, 72 if portrait else 28), f"// {tag}", font=tf, fill=a1)
    hf = pick_font(title, 58 if portrait else 46, serif=True)
    for i, ln in enumerate(wrap_text(draw, title, hf, int(W * 0.88), 3 if portrait else 2)):
        draw.text((48, (124 if portrait else 62) + i * int((58 if portrait else 46) * 1.22)), ln, font=hf, fill=fg)
    draw_subtitle_card(draw, subtitle, style, W, H)

def layout_strata_landscape(draw, style, title, tag, subtitle, scene_idx, t, W, H):
    """LAYOUT 2: Full-bleed edge-to-edge mountains + flowing river + layered earth cutaway."""
    bg, fg, a1, a2, sec = style["bg"], style["fg"], style["accent1"], style["accent2"], style["secondary"]
    portrait = H > W
    gy = int(H * (0.58 if portrait else 0.62))

    # Radiant sun
    sr = int(min(W, H) * 0.13)
    draw.ellipse((int(W * 0.72) - sr, int(H * 0.28) - sr, int(W * 0.72) + sr, int(H * 0.28) + sr), fill=a1, outline=fg, width=2)

    # Edge-to-edge mountain ridges
    m1 = [(0, gy), (int(W * 0.22), int(gy - H * 0.19)), (int(W * 0.45), int(gy - H * 0.09)),
          (int(W * 0.72), int(gy - H * 0.22)), (W, int(gy - H * 0.10)), (W, gy)]
    draw.polygon(m1, fill=mix_col(bg, a2, 0.46), outline=fg)
    # Animated flowing river ribbon
    draw.rectangle((0, gy - 28, W, gy + 16), fill=a2, outline=fg, width=2)
    for i in range(12):
        rx = ((i * 110 + t * 75) % (W + 80)) - 40
        ry = gy - 12 + (i % 2) * 14
        draw.line([(rx, ry), (rx + 42, ry)], fill=(255, 255, 255), width=3)

    # Cutaway geological strata bands
    for li in range(3):
        y0 = gy + 16 + li * int(H * 0.055)
        y1 = y0 + int(H * 0.055)
        draw.rectangle((0, y0, W, y1), fill=mix_col(sec, fg, li * 0.2), outline=fg, width=2)

    # Centered clean headline above landscape
    tf = get_font(FONT_LATIN_MONO, 22 if portrait else 18)
    tw = draw.textbbox((0, 0), tag, font=tf)[2]
    draw.text(((W - tw) // 2, 76 if portrait else 28), tag, font=tf, fill=fg)
    hf = pick_font(title, 60 if portrait else 48, serif=True)
    for i, ln in enumerate(wrap_text(draw, title, hf, int(W * 0.88), 3 if portrait else 2)):
        lw = draw.textbbox((0, 0), ln, font=hf)[2]
        draw.text(((W - lw) // 2, (128 if portrait else 62) + i * int((60 if portrait else 48) * 1.24)), ln, font=hf, fill=fg)
    draw_subtitle_card(draw, subtitle, style, W, H)

def layout_broadsheet(draw, style, title, tag, subtitle, scene_idx, t, W, H):
    """LAYOUT 3: Newspaper / dossier masthead + double rules + vertical timeline spine."""
    bg, fg, a1, a2 = style["bg"], style["fg"], style["accent1"], style["accent2"]
    portrait = H > W

    # Masthead header
    mf = get_font(FONT_LATIN_SERIF, 28 if portrait else 24)
    mtxt = "UPSC CHRONICLE"
    mw = draw.textbbox((0, 0), mtxt, font=mf)[2]
    my = 64 if portrait else 26
    draw.text(((W - mw) // 2, my), mtxt, font=mf, fill=fg)
    draw.line([(48, my + 42), (W - 48, my + 42)], fill=fg, width=4)
    draw.line([(48, my + 50), (W - 48, my + 50)], fill=a1, width=2)

    # Big headline
    hf = pick_font(title, 64 if portrait else 48, serif=True)
    hy = my + 78
    lines = wrap_text(draw, title, hf, int(W * 0.86), 3 if portrait else 2)
    for i, ln in enumerate(lines):
        draw.text((54, hy + i * int((64 if portrait else 48) * 1.22)), ln, font=hf, fill=fg)
    hy_end = hy + len(lines) * int((64 if portrait else 48) * 1.22) + 26

    # Animated vertical editorial timeline spine on left
    tx = 110
    ty0, ty1 = hy_end + 40, int(H * 0.72)
    draw.line([(tx, ty0), (tx, ty1)], fill=fg, width=4)
    step = (ty1 - ty0) // 4
    active = int(t * 0.8) % 5
    labels = ["CONTEXT", "KEY FACTOR", "TURNING POINT", "IMPACT", "EXAM TAKEAWAY"]
    lf = get_font(FONT_LATIN_MONO, 26 if portrait else 20)
    for i in range(5):
        ny = ty0 + i * step
        r = 18 if i == active else 11
        draw.ellipse((tx - r, ny - r, tx + r, ny + r), fill=a1 if i == active else bg, outline=fg, width=3)
        draw.text((tx + 44, ny - 14), labels[i], font=lf, fill=a1 if i == active else fg)
        bar_w = int((W - tx - 140) * (0.35 + 0.55 * (0.5 + 0.5 * math.sin(t * 1.4 + i))))
        draw.rectangle((tx + 44, ny + 18, tx + 44 + bar_w, ny + 26), fill=a2 if i == active else mix_col(bg, fg, 0.25))

    draw_subtitle_card(draw, subtitle, style, W, H)

def layout_bar_race(draw, style, title, tag, subtitle, scene_idx, t, W, H):
    """LAYOUT 4: Full-width animated horizontal data bar race + sparkline trend."""
    bg, fg, a1, a2, sec = style["bg"], style["fg"], style["accent1"], style["accent2"], style["secondary"]
    portrait = H > W

    tf = get_font(FONT_LATIN_MONO, 22 if portrait else 18)
    draw.text((52, 74 if portrait else 28), tag, font=tf, fill=a1)
    hf = pick_font(title, 58 if portrait else 46, serif=False)
    lines = wrap_text(draw, title, hf, int(W * 0.88), 3 if portrait else 2)
    hy = 126 if portrait else 62
    for i, ln in enumerate(lines):
        draw.text((52, hy + i * int((58 if portrait else 46) * 1.2)), ln, font=hf, fill=fg)

    # Full-width animated horizontal bars
    by_start = hy + len(lines) * int((58 if portrait else 46) * 1.2) + (68 if portrait else 34)
    bw_max = W - 104
    bh = 44 if portrait else 30
    gap = 42 if portrait else 22
    for i in range(5):
        y = by_start + i * (bh + gap)
        prog = 0.24 + 0.70 * (0.5 + 0.5 * math.sin(t * 1.15 + i * 0.95))
        draw.rectangle((52, y, 52 + bw_max, y + bh), fill=mix_col(bg, fg, 0.14), outline=fg, width=2)
        draw.rectangle((52, y, 52 + int(bw_max * prog), y + bh), fill=a1 if i % 2 == 0 else a2)

    # Trend sparkline below bars
    sp_y = by_start + 5 * (bh + gap) + 32
    pts = []
    for k in range(8):
        kx = 52 + k * (bw_max / 7.0)
        ky = sp_y + int(70 * (0.5 + 0.5 * math.sin(t * 1.8 + k * 0.85)))
        pts.append((kx, ky))
    draw.line(pts, fill=sec, width=6, joint="curve")
    for px, py in pts:
        draw.ellipse((px - 8, py - 8, px + 8, py + 8), fill=a1, outline=fg, width=2)

    draw_subtitle_card(draw, subtitle, style, W, H)

def layout_minimal_quote(draw, style, title, tag, subtitle, scene_idx, t, W, H):
    """LAYOUT 5: Clean dramatic left-accent editorial card + drifting geometric motifs."""
    bg, fg, a1, a2, sec = style["bg"], style["fg"], style["accent1"], style["accent2"], style["secondary"]
    portrait = H > W

    # Soft animated background shapes (zero clutter!)
    for i in range(3):
        cx = int(W * (0.2 + i * 0.3)) + int(math.sin(t * 0.8 + i) * 35)
        cy = int(H * (0.34 + (i % 2) * 0.24)) + int(math.cos(t * 0.7 + i) * 30)
        r = 120 + i * 35
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=mix_col(bg, a1 if i % 2 == 0 else a2, 0.22))

    # Giant accent bar on left edge
    draw.rectangle((48, int(H * 0.14), 64, int(H * 0.70)), fill=a1)

    tf = get_font(FONT_LATIN_MONO, 24 if portrait else 18)
    draw.text((98, int(H * 0.15)), tag, font=tf, fill=a1)

    hf = pick_font(title, 70 if portrait else 54, serif=True)
    lines = wrap_text(draw, title, hf, int(W * 0.76), 4 if portrait else 2)
    hy = int(H * 0.21)
    for i, ln in enumerate(lines):
        draw.text((98, hy + i * int((70 if portrait else 54) * 1.24)), ln, font=hf, fill=fg)

    # Subtitle right inside editorial flow (no separate box needed!)
    sf = pick_font(subtitle, 36 if portrait else 26, serif=False)
    s_lines = wrap_text(draw, subtitle, sf, int(W * 0.76), 5 if portrait else 3)
    sy = hy + len(lines) * int((70 if portrait else 54) * 1.24) + 52
    draw.line([(98, sy - 24), (320, sy - 24)], fill=a2, width=5)
    for i, ln in enumerate(s_lines):
        draw.text((98, sy + i * int((36 if portrait else 26) * 1.42)), ln, font=sf, fill=fg)

LAYOUTS = [
    layout_split_poster,
    layout_orbital_hud,
    layout_strata_landscape,
    layout_broadsheet,
    layout_bar_race,
    layout_minimal_quote,
]

def render_styled_frame(style, scene, scene_idx, t, lt, frame_idx, W=1080, H=1920, run_num=0):
    bg_rgb, tmask = get_engine_background(style, W, H)
    canvas = Image.fromarray(bg_rgb.copy(), mode="RGB").convert("RGBA")
    draw = ImageDraw.Draw(canvas, "RGBA")

    title = (scene.get("title") or style["name"]).strip()
    subtitle = (scene.get("narration") or "").strip()
    topic_lbl = detect_topic_label(title + " " + subtitle)
    tag = f"{topic_lbl} · {style['name'].upper()}"

    # Rotate structural layout across BOTH run_num AND scene_idx!
    r_seed = int(run_num if run_num else scene.get("_run_num", 0))
    layout_fn = LAYOUTS[(r_seed + scene_idx) % len(LAYOUTS)]
    layout_fn(draw, style, title, tag, subtitle, scene_idx, t, W, H)

    # Bottom progress bar
    prog = max(0.03, min(1.0, t / max(1.0, scene.get("_total_dur", 30.0))))
    draw.rectangle((0, H - 10, int(W * prog), H), fill=style["accent1"])

    rgb = np.array(canvas.convert("RGB"), dtype=np.float32)
    if style["engine"] in ("colored_pencil", "ink_wash"):
        rgb = np.clip(rgb * tmask[:, :, None], 0, 255).astype(np.uint8)
    else:
        rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    return rgb
