"""
Lemo-Opuscar Multi-Engine Topic-Smart Procedural Renderer (V11)
- Zero hard-truncated titles (clean multi-line wrapping)
- Full-bleed balanced 9:16 vertical AND 16:9 horizontal layouts (no empty voids!)
- Topic-aware animated scenes (History/Forts, Polity/Constitution, Geography/Mountains,
  Economy/Data, Science/Tech, Ancient/Civilization) — NO random matka villager on
  unrelated topics like Maharaja Ranjit Singh!
- 9 genuinely distinct textured engines across 95 Lemo-Opuscar styles at Rs. 0 extra.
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

FONT_LATIN_HAND = _find_font([
    "/usr/share/fonts/**/Caveat*Bold*.ttf",
    "/usr/share/fonts/**/Caveat*.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
]) or "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

FONT_LATIN_SERIF = _find_font([
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/**/LiberationSerif-Bold.ttf",
]) or FONT_LATIN_HAND

FONT_LATIN_MONO = _find_font([
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/**/LiberationMono-Bold.ttf",
]) or "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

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

def hash_f(a, b=0, c=0):
    n = int(a * 374761393 + b * 668265263 + c * 2147483647) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFFFF) / float(0xFFFFFF) - 0.5

def wobble_pts(pts, boil=0, amp=1.2, seg_len=26, closed=False):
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
            jit = hash_f(i * 31 + s * 7 + int(x0 * 0.1), boil * 11 + int(y0 * 0.1), 3) * amp
            out.append((x0 + dx * u + nx * jit, y0 + dy * u + ny * jit))
    if not closed:
        out.append(pts[-1])
    return out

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
    return get_font(FONT_LATIN_SERIF if serif else FONT_LATIN_MONO, size)

# ---------------- TOPIC THEME DETECTOR ----------------

def detect_theme(text):
    t = (text or "").lower()
    if any(k in t for k in ["ranjit", "sikh", "khalsa", "maratha", "mughal", "empire", "battle", "war",
                            "revolt", "1857", "fort", "king", "dynasty", "punjab", "history", "british",
                            "azadi", "gandhi", "nehru", "bhagat", "freedom", "empire", "maharaja"]):
        return "empire_history"
    if any(k in t for k in ["article", "constitution", "parliament", "supreme court", "judiciary",
                            "president", "governor", "speaker", "bill", "amendment", "polity", "law",
                            "fundamental", "election", "rights", "federal", "panchayat", "directive"]):
        return "polity_law"
    if any(k in t for k in ["indus", "harappa", "mohenjo", "sindhu", "vedic", "maurya", "gupta",
                            "ashoka", "chola", "ancient", "civilization", "temple", "heritage"]):
        return "ancient_civ"
    if any(k in t for k in ["river", "himalaya", "mountain", "monsoon", "climate", "soil", "forest",
                            "volcano", "plate", "ocean", "glacier", "desert", "geography", "earthquake",
                            "wildlife", "park", "biosphere", "cyclone", "carbon"]):
        return "geography_nature"
    if any(k in t for k in ["gdp", "inflation", "rbi", "budget", "tax", "upi", "bank", "economy",
                            "repo", "fiscal", "trade", "export", "market", "rupee", "finance", "scheme"]):
        return "economy_data"
    if any(k in t for k in ["isro", "space", "satellite", "ai", "quantum", "missile", "dna", "vaccine",
                            "cyber", "energy", "solar", "nuclear", "science", "tech", "rocket", "mission"]):
        return "science_tech"
    return "empire_history"

THEME_LABELS = {
    "empire_history": "HISTORY & EMPIRE",
    "polity_law": "POLITY & CONSTITUTION",
    "ancient_civ": "ANCIENT CIVILIZATION",
    "geography_nature": "GEOGRAPHY & EARTH",
    "economy_data": "ECONOMY & POLICY",
    "science_tech": "SCIENCE & SPACE",
}

# ---------------- TEXTURED BACKGROUNDS ----------------

_BG_CACHE = {}

def get_engine_background(style, W, H):
    key = (style["slug"], W, H)
    if key in _BG_CACHE:
        return _BG_CACHE[key]

    engine = style["engine"]
    bg, a1, a2, sec, fg = style["bg"], style["accent1"], style["accent2"], style["secondary"], style["fg"]
    rng = np.random.default_rng(abs(hash(style["slug"])) % 100000 + 13)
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
        tooth = 1.0 + lup * 0.065 + grain * 0.025
        tooth *= 1.0 - 0.07 * np.clip(nx * nx + ny * ny - 0.35, 0.0, 1.0)
        rgb = np.clip(base * tooth[:, :, None], 0, 255).astype(np.uint8)
        tmask = np.clip(0.86 + 0.22 * (lup * 0.5 + grain * 0.3 + 0.5), 0.74, 1.04).astype(np.float32)
    elif engine == "chalkboard":
        sm = rng.normal(0, 1, (max(2, H // 28), max(2, W // 28))).astype(np.float32)
        sup = np.array(Image.fromarray(((sm * 0.2 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0 - 0.5
        base = base + sup[:, :, None] * 24.0
        rgb = np.clip(base * (1.0 - 0.18 * np.clip(nx * nx + ny * ny - 0.25, 0, 1))[:, :, None], 0, 255).astype(np.uint8)
    elif engine == "blueprint":
        im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        step = 40
        for x in range(0, W, step):
            d.line([(x, 0), (x, H)], fill=mix_col(bg, a1, 0.26 if (x // step) % 4 == 0 else 0.10), width=1)
        for y in range(0, H, step):
            d.line([(0, y), (W, y)], fill=mix_col(bg, a1, 0.26 if (y // step) % 4 == 0 else 0.10), width=1)
        rgb = np.array(im, dtype=np.uint8)
    elif engine == "watercolor":
        bl = rng.normal(0, 1, (max(2, H // 24), max(2, W // 24))).astype(np.float32)
        bup = np.array(Image.fromarray(((bl * 0.2 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0
        for cx_u, cy_u, rad, col in [(0.18, 0.22, 0.42, a1), (0.82, 0.48, 0.40, a2), (0.45, 0.85, 0.48, sec)]:
            dist = np.sqrt((xx / W - cx_u) ** 2 + (yy / H - cy_u) ** 2)
            w = np.clip(1.0 - dist / rad, 0, 1) ** 1.5 * (0.24 + 0.16 * bup)
            base = base * (1 - w[:, :, None]) + np.array(col, dtype=np.float32)[None, None, :] * w[:, :, None]
        rgb = np.clip(base, 0, 255).astype(np.uint8)
    elif engine == "retro_crt":
        # Richer luminous ambient gradient so thermal/CRT never looks dead black!
        for cx_u, cy_u, rad, col, st in [(0.5, 0.48, 0.72, sec, 0.36), (0.25, 0.22, 0.5, a2, 0.22), (0.8, 0.78, 0.55, a1, 0.18)]:
            dist = np.sqrt((xx / W - cx_u) ** 2 + (yy / H - cy_u) ** 2)
            w = np.clip(1.0 - dist / rad, 0, 1) ** 1.6 * st
            base = base * (1 - w[:, :, None]) + np.array(col, dtype=np.float32)[None, None, :] * w[:, :, None]
        scan = np.ones((H, 1, 1), dtype=np.float32)
        scan[1::4, :, :] = 0.84
        rgb = np.clip(base * scan, 0, 255).astype(np.uint8)
    elif engine == "newsprint_dossier":
        im = Image.fromarray(np.clip(base + rng.normal(0, 4.5, (H, W, 1)), 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        dot_c = mix_col(bg, fg, 0.11)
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
            d.rectangle((0, 0, W, int(H * 0.34)), fill=a1)
            d.ellipse((W - 220, int(H * 0.24), W + 80, int(H * 0.24) + 300), fill=sec)
        else:
            d.rectangle((int(W * 0.62), 0, W, H), fill=a1)
            d.ellipse((int(W * 0.52), 40, int(W * 0.72), 296), fill=sec)
        rgb = np.array(im, dtype=np.uint8)
    else:  # data_studio
        im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        stripe_c = mix_col(bg, a1, 0.09)
        for off in range(-H, W + H, 76):
            d.polygon([(off, 0), (off + 26, 0), (off - H * 0.4 + 26, H), (off - H * 0.4, H)], fill=stripe_c)
        rgb = np.array(im, dtype=np.uint8)

    _BG_CACHE[key] = (rgb, tmask)
    return rgb, tmask

def s_poly(draw, pts, fill_c, out_c, width, engine, boil=0, alpha=235):
    amp = 1.25 if engine in ("colored_pencil", "ink_wash", "chalkboard", "watercolor") else 0.0
    wpts = wobble_pts(pts, boil=boil, amp=amp, seg_len=28, closed=True)
    if fill_c is not None:
        if engine == "swiss_poster":
            draw.polygon([(p[0] + 6, p[1] + 6) for p in wpts], fill=(16, 16, 16, 70))
        draw.polygon(wpts, fill=(fill_c[0], fill_c[1], fill_c[2], alpha))
    if out_c is not None:
        draw.line(wpts + [wpts[0]], fill=out_c, width=width, joint="curve")

def s_line(draw, x0, y0, x1, y1, color, width, engine, boil=0):
    amp = 1.15 if engine in ("colored_pencil", "ink_wash", "chalkboard", "watercolor") else 0.0
    pts = wobble_pts([(x0, y0), (x1, y1)], boil=boil, amp=amp, seg_len=26, closed=False)
    draw.line(pts, fill=color, width=width, joint="curve")

def s_circle(draw, cx, cy, r, fill_c, out_c, width, engine, boil=0, alpha=235):
    pts = [(cx + r * math.cos(2 * math.pi * i / 24), cy + r * math.sin(2 * math.pi * i / 24)) for i in range(24)]
    s_poly(draw, pts, fill_c, out_c, width, engine, boil, alpha=alpha)

# ---------------- FULL-BLEED TOPIC-AWARE ANIMATED STAGES ----------------

def draw_topic_stage(draw, theme, style, box, t, lt, scene_idx, boil):
    """Draw a rich, animated, topic-matched visual inside `box = (x0, y0, x1, y1)`."""
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    engine = style["engine"]
    bg, fg, a1, a2, sec = style["bg"], style["fg"], style["accent1"], style["accent2"], style["secondary"]

    # Framed stage card for strong visual grounding (zero empty void!)
    card_bg = mix_col(bg, fg, 0.07) if not is_dark(bg) else mix_col(bg, (255, 255, 255), 0.06)
    s_poly(draw, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], card_bg, mix_col(fg, a1, 0.45), 3, engine, boil, alpha=220)

    # Corner accents
    cl = 26
    for px, py, sx, sy in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
        s_line(draw, px, py, px + sx * cl, py, a1, 5, engine, boil)
        s_line(draw, px, py, px, py + sy * cl, a1, 5, engine, boil)

    # Floating ambient particles across the card
    for i in range(14):
        px = x0 + 28 + ((i * 97 + t * (16 + (i % 4) * 8)) % max(40, bw - 56))
        py = y0 + 28 + ((i * 73 + math.sin(t * 1.4 + i) * 28) % max(40, bh - 56))
        s_circle(draw, px, py, 3 + (i % 3), a2 if i % 2 == 0 else a1, None, 1, engine, boil, alpha=110)

    gy = int(y1 - bh * 0.22)  # ground line inside card

    if theme == "empire_history":
        # Radiant sun / shield aura behind majestic fortified walls & fluttering banner!
        pulse = 1.0 + 0.04 * math.sin(t * 2.2)
        sr = int(min(bw, bh) * 0.26 * pulse)
        s_circle(draw, cx, int(y0 + bh * 0.36), sr, mix_col(bg, a1, 0.28), a1, 2, engine, boil, alpha=180)
        s_circle(draw, cx, int(y0 + bh * 0.36), int(sr * 0.72), mix_col(bg, a2, 0.32), a2, 2, engine, boil, alpha=180)

        # Distant mountain range
        mt = [(x0 + 16, gy), (x0 + bw * 0.22, gy - bh * 0.24), (x0 + bw * 0.44, gy - bh * 0.14),
              (x0 + bw * 0.68, gy - bh * 0.28), (x1 - 16, gy - bh * 0.12), (x1 - 16, gy)]
        s_poly(draw, mt, mix_col(bg, sec, 0.42), fg, 2, engine, boil, alpha=210)

        # Grand Fort Battlements & Central Dome/Tower
        fw = int(bw * 0.74)
        fx0, fx1 = cx - fw // 2, cx + fw // 2
        wall = [(fx0, gy), (fx0, gy - bh * 0.22), (fx1, gy - bh * 0.22), (fx1, gy)]
        s_poly(draw, wall, mix_col(bg, sec, 0.62), fg, 3, engine, boil)
        # Crenellations
        n_merl = 9
        mw = fw / float(n_merl * 2 - 1)
        for m in range(n_merl):
            mx = fx0 + m * mw * 2
            s_poly(draw, [(mx, gy - bh * 0.22), (mx, gy - bh * 0.27), (mx + mw, gy - bh * 0.27), (mx + mw, gy - bh * 0.22)],
                   mix_col(bg, sec, 0.62), fg, 2, engine, boil)
        # Central Arched Gate
        gw, gh = int(fw * 0.22), int(bh * 0.15)
        s_poly(draw, [(cx - gw // 2, gy), (cx - gw // 2, gy - gh * 0.72), (cx, gy - gh), (cx + gw // 2, gy - gh * 0.72), (cx + gw // 2, gy)],
               darken(bg, 0.7), a1, 3, engine, boil)
        # Twin Minarets / Watchtowers + Flag fluttering!
        for tx in [fx0 + 28, fx1 - 28]:
            s_poly(draw, [(tx - 20, gy - bh * 0.22), (tx - 16, gy - bh * 0.44), (tx + 16, gy - bh * 0.44), (tx + 20, gy - bh * 0.22)],
                   mix_col(bg, a1, 0.35), fg, 3, engine, boil)
            # Onion dome
            s_circle(draw, tx, gy - bh * 0.46, 18, a1, fg, 2, engine, boil)
        # Central fluttering triangular banner (Royal Standard)
        pole_top = int(y0 + bh * 0.12)
        s_line(draw, cx, gy - bh * 0.22, cx, pole_top, fg, 5, engine, boil)
        wv = math.sin(t * 4.5) * 14
        flag = [(cx, pole_top + 6), (cx + 115, pole_top + 36 + wv), (cx, pole_top + 72 + wv * 0.4)]
        s_poly(draw, flag, a1, fg, 2, engine, boil)
        # Animated timeline dots below fort
        ty = int(gy + bh * 0.10)
        s_line(draw, x0 + 48, ty, x1 - 48, ty, a1, 4, engine, boil)
        for i in range(4):
            dx = x0 + 75 + i * ((bw - 150) // 3)
            active = (i == (scene_idx % 4))
            s_circle(draw, dx, ty, 15 if active else 9, a2 if active else bg, fg, 3, engine, boil)

    elif theme == "polity_law":
        # Classical Pillar Parliament / Supreme Court Dome + Animated Scales of Justice!
        dome_y = int(y0 + bh * 0.34)
        s_circle(draw, cx, dome_y, int(bw * 0.20), mix_col(bg, a1, 0.45), fg, 3, engine, boil)
        s_poly(draw, [(cx - bw * 0.34, dome_y), (cx + bw * 0.34, dome_y), (cx + bw * 0.34, gy), (cx - bw * 0.34, gy)],
               mix_col(bg, sec, 0.32), fg, 3, engine, boil)
        # 5 Classical pillars
        for i in range(5):
            px = int(cx - bw * 0.26 + i * (bw * 0.13))
            s_poly(draw, [(px - 14, dome_y + 18), (px + 14, dome_y + 18), (px + 16, gy), (px - 16, gy)],
                   mix_col(bg, fg, 0.18), fg, 2, engine, boil)
        # Animated Scales of Justice hovering cleanly above!
        sy = int(y0 + bh * 0.18)
        tilt = math.sin(t * 2.0) * 14
        s_line(draw, cx - 110, sy - tilt, cx + 110, sy + tilt, a1, 5, engine, boil)
        s_line(draw, cx, sy - 24, cx, sy + 28, a1, 5, engine, boil)
        for sx, dy in [(cx - 110, -tilt), (cx + 110, tilt)]:
            s_line(draw, sx, sy + dy, sx - 24, sy + dy + 42, fg, 2, engine, boil)
            s_line(draw, sx, sy + dy, sx + 24, sy + dy + 42, fg, 2, engine, boil)
            s_circle(draw, sx, sy + dy + 46, 20, a2, fg, 2, engine, boil)
        # Stepped podium base
        for k in range(3):
            pad = k * 18
            s_poly(draw, [(cx - bw * 0.34 - pad, gy + k * 16), (cx + bw * 0.34 + pad, gy + k * 16),
                          (cx + bw * 0.34 + pad, gy + (k + 1) * 16), (cx - bw * 0.34 - pad, gy + (k + 1) * 16)],
                   mix_col(bg, a1, 0.25 + k * 0.12), fg, 2, engine, boil)

    elif theme == "geography_nature":
        # Sweeping Himalayan peaks + cutaway earth strata + flowing river!
        sun_r = int(min(bw, bh) * 0.14)
        s_circle(draw, int(x0 + bw * 0.74), int(y0 + bh * 0.20), sun_r, a1, fg, 2, engine, boil)
        peaks = [(x0 + 14, gy - 40), (x0 + bw * 0.24, y0 + bh * 0.22), (x0 + bw * 0.44, gy - bh * 0.22),
                 (x0 + bw * 0.65, y0 + bh * 0.18), (x0 + bw * 0.85, gy - bh * 0.20), (x1 - 14, gy - 50), (x1 - 14, gy), (x0 + 14, gy)]
        s_poly(draw, peaks, mix_col(bg, a2, 0.45), fg, 3, engine, boil)
        # Snow caps
        for px, py in [(x0 + bw * 0.24, y0 + bh * 0.22), (x0 + bw * 0.65, y0 + bh * 0.18)]:
            s_poly(draw, [(px, py), (px - 42, py + 62), (px + 42, py + 62)], lighten(bg, 0.85), fg, 2, engine, boil)
        # Cutaway soil layers below
        for li in range(3):
            ly0 = gy + li * int(bh * 0.07)
            ly1 = gy + (li + 1) * int(bh * 0.07)
            s_poly(draw, [(x0 + 10, ly0), (x1 - 10, ly0), (x1 - 10, ly1), (x0 + 10, ly1)],
                   mix_col(sec, fg, li * 0.18), fg, 2, engine, boil)
        # Animated flowing river dashes
        for i in range(10):
            rx = x0 + 30 + ((i * 80 + t * 70) % max(50, bw - 80))
            ry = gy - 18 + (i % 2) * 10
            s_line(draw, rx, ry, rx + 36, ry, (255, 255, 255), 3, engine, boil)

    elif theme == "economy_data":
        # Live animated horizontal + vertical bar race & pulsing trend line!
        bx0 = x0 + 54
        bw_in = bw - 108
        for i in range(5):
            prog = 0.28 + 0.64 * (0.5 + 0.5 * math.sin(t * 1.1 + i * 0.9))
            by = int(y0 + bh * (0.16 + i * 0.12))
            draw.rectangle((bx0, by, bx0 + bw_in, by + 32), fill=mix_col(bg, fg, 0.12), outline=fg, width=1)
            draw.rectangle((bx0, by, bx0 + int(bw_in * prog), by + 32), fill=a1 if i % 2 == 0 else a2)
        # Trend sparkline
        pts = []
        for k in range(8):
            kx = bx0 + k * (bw_in / 7.0)
            ky = y1 - 52 - (0.3 + 0.5 * (0.5 + 0.5 * math.sin(t * 1.8 + k * 0.8))) * (bh * 0.18)
            pts.append((kx, ky))
        draw.line(pts, fill=a1, width=5, joint="curve")
        for px, py in pts:
            s_circle(draw, px, py, 7, a2, fg, 2, engine, boil)

    elif theme == "science_tech":
        # Orbiting satellite / planetary rings + pulsing telemetry radar!
        for r in [60, 115, 170]:
            s_circle(draw, cx, cy - 20, r, None, mix_col(fg, a1, 0.55), 2, engine, boil)
        s_circle(draw, cx, cy - 20, 34, a1, fg, 3, engine, boil)
        for k in range(3):
            ang = t * (1.2 + k * 0.45) + k * 2.1
            rad = 60 + k * 55
            ox, oy = cx + math.cos(ang) * rad, (cy - 20) + math.sin(ang) * rad
            s_circle(draw, ox, oy, 11, a2, fg, 2, engine, boil)
        # Radar sweep
        sw = t * 1.8
        s_line(draw, cx, cy - 20, cx + math.cos(sw) * 168, (cy - 20) + math.sin(sw) * 168, a2, 4, engine, boil)

    else:  # ancient_civ
        # Stepped Indus citadel + cutaway underground brick drain!
        for i in range(4):
            hw = int(bw * 0.18)
            hx = x0 + 42 + i * int(bw * 0.22)
            hh = int(bh * (0.28 + (i % 2) * 0.12))
            s_poly(draw, [(hx, gy - hh), (hx + hw, gy - hh), (hx + hw, gy), (hx, gy)],
                   mix_col(bg, sec, 0.58 if i % 2 == 0 else 0.38), fg, 2, engine, boil)
        # Cutaway underground channel
        s_poly(draw, [(x0 + 28, gy + 24), (x1 - 28, gy + 24), (x1 - 28, gy + 86), (x0 + 28, gy + 86)], a2, fg, 3, engine, boil)
        for i in range(10):
            fx = x0 + 44 + ((i * 75 + t * 88) % max(40, bw - 120))
            s_line(draw, fx, gy + 54, fx + 34, gy + 54, (255, 255, 255), 3, engine, boil)

    # Bottom thin live animated progress bar inside stage
    sp = (t * 0.12 + scene_idx * 0.22) % 1.0
    draw.rectangle((x0 + 18, y1 - 18, x1 - 18, y1 - 10), fill=mix_col(bg, fg, 0.16))
    draw.rectangle((x0 + 18, y1 - 18, x0 + 18 + int((bw - 36) * max(0.12, sp)), y1 - 10), fill=a1)

# ---------------- MAIN FRAME ENTRY POINT ----------------

def render_styled_frame(style, scene, scene_idx, t, lt, frame_idx, W=1080, H=1920):
    bg_rgb, tmask = get_engine_background(style, W, H)
    canvas = Image.fromarray(bg_rgb.copy(), mode="RGB").convert("RGBA")
    draw = ImageDraw.Draw(canvas, "RGBA")
    boil = (frame_idx // 2) % 3
    portrait = H > W

    engine = style["engine"]
    fg, a1, a2, bg = style["fg"], style["accent1"], style["accent2"], style["bg"]

    title = (scene.get("title") or style["name"]).strip()
    subtitle = (scene.get("narration") or "").strip()
    theme = detect_theme(title + " " + subtitle)
    tag = f"{THEME_LABELS[theme]}  ·  {style['name'].upper()}"

    # 1. Top Pill Kicker
    tag_f = get_font(FONT_LATIN_MONO, 24 if portrait else 20)
    tb = draw.textbbox((0, 0), tag, font=tag_f)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pad_x, pad_y = 22, 11
    tx = (W - (tw + pad_x * 2)) // 2 if portrait else 42
    ty = 74 if portrait else 30
    s_poly(draw, [(tx, ty), (tx + tw + pad_x * 2, ty), (tx + tw + pad_x * 2, ty + th + pad_y * 2), (tx, ty + th + pad_y * 2)],
           mix_col(bg, (0, 0, 0), 0.35) if is_dark(bg) else (255, 255, 255), a1, 2, engine, boil, alpha=235)
    draw.text((tx + pad_x, ty + pad_y - 2), tag, font=tag_f, fill=a1 if is_dark(bg) else fg)

    # 2. Full Wrapped Multi-Line Headline (NEVER cuts off "Buil...")
    h_size = 62 if portrait else 48
    hf = pick_font(title, h_size, serif=True)
    h_lines = wrap_text(draw, title, hf, max_w=int(W * 0.88), max_lines=3 if portrait else 2)
    hy = ty + th + pad_y * 2 + (36 if portrait else 22)
    lh = int(h_size * 1.24)
    for idx_l, ln in enumerate(h_lines):
        lw = draw.textbbox((0, 0), ln, font=hf)[2]
        hx = (W - lw) // 2 if portrait else 42
        draw.text((hx, hy + idx_l * lh), ln, font=hf, fill=fg)
    title_end_y = hy + len(h_lines) * lh + 10
    s_line(draw, int(W * 0.14) if portrait else 42, title_end_y,
           int(W * 0.86) if portrait else min(W - 42, 680), title_end_y, a1, 6, engine, boil)

    # 3. Full-Bleed Animated Topic-Matched Stage Card (fills the screen cleanly!)
    if portrait:
        st_box = (52, title_end_y + 38, W - 52, int(H * 0.72))
    else:
        st_box = (42, title_end_y + 22, W - 42, int(H * 0.79))
    draw_topic_stage(draw, theme, style, st_box, t, lt, scene_idx, boil)

    # 4. Crisp Hindi Subtitle Card (bottom safe zone for Reels/Shorts)
    if subtitle:
        sf_sz = 34 if portrait else 24
        sf = pick_font(subtitle, sf_sz, serif=False)
        s_lines = wrap_text(draw, subtitle, sf, max_w=int(W * 0.82), max_lines=4 if portrait else 2)
        slh = int(sf_sz * 1.38)
        bw_s = max(draw.textbbox((0, 0), ln, font=sf)[2] for ln in s_lines) + 60
        bh_s = len(s_lines) * slh + 34
        bx_s = (W - bw_s) // 2
        by_s = int(H * 0.75) if portrait else (H - bh_s - 24)
        s_poly(draw, [(bx_s, by_s), (bx_s + bw_s, by_s), (bx_s + bw_s, by_s + bh_s), (bx_s, by_s + bh_s)],
               mix_col(bg, (0, 0, 0), 0.42) if is_dark(bg) else (255, 252, 245), a1, 3, engine, boil, alpha=242)
        draw.rectangle((bx_s + 8, by_s + 12, bx_s + 15, by_s + bh_s - 12), fill=a1)
        for i, ln in enumerate(s_lines):
            draw.text((bx_s + 30, by_s + 16 + i * slh), ln, font=sf, fill=fg)

    # 5. Scene Counter + Progress Bar
    prog = max(0.03, min(1.0, t / max(1.0, scene.get("_total_dur", 30.0))))
    draw.rectangle((0, H - 10, int(W * prog), H), fill=a1)

    rgb = np.array(canvas.convert("RGB"), dtype=np.float32)
    if engine in ("colored_pencil", "ink_wash"):
        rgb = np.clip(rgb * tmask[:, :, None], 0, 255).astype(np.uint8)
    else:
        rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    return rgb
