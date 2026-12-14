import base64
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import urllib.parse
import wave
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

W, H = 1080, 1920
FPS = 30

THEMES = {
    "polity":    {"primary": "#EF4444", "secondary": "#F59E0B", "bg1": "#1E0B14", "bg2": "#0F172A"},
    "economy":   {"primary": "#10B981", "secondary": "#FBBF24", "bg1": "#06201A", "bg2": "#0F172A"},
    "history":   {"primary": "#F97316", "secondary": "#FACC15", "bg1": "#231208", "bg2": "#111827"},
    "geography": {"primary": "#06B6D4", "secondary": "#34D399", "bg1": "#082026", "bg2": "#0F172A"},
}


def find_chrome():
    for c in ("google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(c)
        if p:
            return p
    return None


def smart_crop_9_16(img):
    iw, ih = img.size
    target_ratio = W / H
    cur_ratio = iw / ih
    if cur_ratio > target_ratio:
        new_w = int(ih * target_ratio)
        left = (iw - new_w) // 2
        img = img.crop((left, 0, left + new_w, ih))
    else:
        new_h = int(iw / target_ratio)
        top = max(0, (ih - new_h) // 3)
        img = img.crop((0, top, iw, min(ih, top + new_h)))
    img = img.resize((W, H), Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.14)
    img = ImageEnhance.Color(img).enhance(1.18)
    return img


def apply_cinematic_vignette(img, layout):
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(grad)
    if layout == "hook":
        for y in range(H):
            a = int(50 + 160 * (y / H) ** 1.45)
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, min(215, a)))
    elif layout in ("spotlight", "contrast"):
        for y in range(H):
            if y < int(H * 0.42):
                a = int(35 + 35 * (y / (H * 0.42)))
            else:
                t = (y - H * 0.42) / (H * 0.58)
                a = int(75 + 150 * t)
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, min(225, a)))
    else:
        for y in range(H):
            a = int(90 + 120 * abs(y - H * 0.45) / (H * 0.55))
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, min(215, a)))
    return Image.alpha_composite(img.convert("RGBA"), grad).convert("RGB")


def fetch_gemini_art(prompt):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent?key={api_key}"
        r = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": f"Generate a vertical 9:16 portrait image: {prompt}"}]}],
                "generationConfig": {"responseModalities": ["IMAGE"]},
            },
            timeout=35,
        )
        if r.status_code == 200:
            for cand in r.json().get("candidates", []):
                for part in cand.get("content", {}).get("parts", []):
                    b64 = (part.get("inlineData") or {}).get("data")
                    if b64:
                        return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    except Exception as e:
        print(f"Gemini Flash Image skip: {e}")

    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={api_key}"
        r = requests.post(
            url,
            json={
                "instances": [{"prompt": prompt}],
                "parameters": {"sampleCount": 1, "aspectRatio": "9:16"},
            },
            timeout=35,
        )
        if r.status_code == 200:
            preds = r.json().get("predictions", [])
            if preds and preds[0].get("bytesBase64Encoded"):
                return Image.open(io.BytesIO(base64.b64decode(preds[0]["bytesBase64Encoded"]))).convert("RGB")
    except Exception as e:
        print(f"Imagen 3 skip: {e}")
    return None


def fetch_pexels_video(query, out_mp4):
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key or not query:
        return False
    try:
        r = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": api_key},
            params={"query": query, "orientation": "portrait", "per_page": 5},
            timeout=15,
        )
        if r.status_code != 200:
            return False
        for vid in r.json().get("videos", []):
            files = sorted(vid.get("video_files", []), key=lambda x: x.get("height", 0), reverse=True)
            for vf in files:
                if vf.get("file_type") == "video/mp4" and vf.get("height", 0) >= 720:
                    vr = requests.get(vf["link"], timeout=30)
                    if vr.status_code == 200 and len(vr.content) > 100000:
                        with open(out_mp4, "wb") as f:
                            f.write(vr.content)
                        return True
    except Exception as e:
        print(f"Pexels video skip: {e}")
    return False


def fetch_wikimedia_photo(query, used_urls):
    if not query:
        return None
    headers = {"User-Agent": "UPSCPCSShortsBot/1.0 (educational-automation)"}
    for q in [query, query.split(" ")[0] + " India"]:
        try:
            r = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                headers=headers,
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrnamespace": 6,
                    "gsrsearch": f"{q} filetype:bitmap",
                    "gsrlimit": 10,
                    "prop": "imageinfo",
                    "iiprop": "url|mime|dimensions",
                    "iiurlwidth": 1280,
                    "format": "json",
                },
                timeout=15,
            )
            if r.status_code != 200:
                continue
            for p in (r.json().get("query") or {}).get("pages", {}).values():
                info = (p.get("imageinfo") or [{}])[0]
                mime = info.get("mime", "")
                w, h = info.get("width", 0), info.get("height", 0)
                img_url = info.get("thumburl") or info.get("url")
                if not img_url or img_url in used_urls:
                    continue
                if mime not in ("image/jpeg", "image/png", "image/webp") or w < 640 or h < 420:
                    continue
                ir = requests.get(img_url, headers=headers, timeout=20)
                if ir.status_code == 200 and len(ir.content) > 25000:
                    used_urls.add(img_url)
                    return Image.open(io.BytesIO(ir.content)).convert("RGB")
        except Exception as e:
            print(f"Wikimedia search warn ({q}): {e}")
    return None


def fetch_pollinations_art(prompt, seed):
    url = (
        f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}"
        f"?width=720&height=1280&nologo=true&model=flux&seed={seed}"
    )
    for attempt in range(2):
        try:
            r = requests.get(url, timeout=40)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/") and len(r.content) > 20000:
                return Image.open(io.BytesIO(r.content)).convert("RGB")
        except Exception as e:
            print(f"Pollinations attempt {attempt+1} warn: {e}")
    return None


def build_procedural_bg(theme_cfg, idx):
    img = Image.new("RGB", (W, H), theme_cfg["bg2"])
    draw = ImageDraw.Draw(img)
    c1 = theme_cfg["primary"]
    ox = ((idx * 270) % 600) - 150
    oy = ((idx * 390) % 900) + 100
    draw.ellipse((ox, oy, ox + 900, oy + 900), fill=theme_cfg["bg1"])
    draw.ellipse((W - ox - 700, H - oy - 400, W - ox + 200, H - oy + 500), fill=c1)
    img = img.filter(ImageFilter.GaussianBlur(130))
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for gx in range(0, W, 90):
        od.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 14), width=1)
    for gy in range(0, H, 90):
        od.line([(0, gy), (W, gy)], fill=(255, 255, 255, 14), width=1)
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def prepare_scene_media(idx, title, slide, theme_cfg, used_urls, style="classic"):
    query = slide.get("visual_query") or f"{slide.get('heading', '')} {title.replace('#Shorts', '')}".strip()
    layout = slide.get("layout") or ["hook", "spotlight", "contrast", "hack"][idx % 4]
    out_mp4 = f"bg_vid_{idx}.mp4"
    out_bg = f"bg_{idx}.png"

    if style != "2.5d" and fetch_pexels_video(query, out_mp4):
        return ("video", out_mp4, layout)

    if style == "2.5d":
        ai_prompt = (
            f"2.5D isometric diorama educational 3D illustration of {query}, context: {title.replace('#Shorts', '')}, "
            "layered foreground and misty deep background depth separation, soft volumetric studio lighting, "
            "Pixar-meets-Vox 3D miniature model aesthetic, vertical 9:16 composition, strictly no text, no labels, no watermark"
        )
    else:
        ai_prompt = (
            f"Ultra-detailed cinematic documentary illustration of {query}, context: {title.replace('#Shorts', '')}, "
            "dramatic golden rim lighting, deep atmospheric perspective, editorial magazine style, "
            "vertical 9:16 composition, strictly no text, no letters, no watermark"
        )
    img = fetch_gemini_art(ai_prompt)
    if img:
        print(f"Slide {idx+1}: Gemini AI documentary art for '{query}'")
    else:
        img = fetch_wikimedia_photo(query, used_urls)
        if img:
            print(f"Slide {idx+1}: Wikimedia real photo for '{query}'")
        else:
            seed = int(hashlib.md5(f"{title}_{idx}".encode()).hexdigest()[:6], 16)
            img = fetch_pollinations_art(ai_prompt, seed)
            if img:
                print(f"Slide {idx+1}: Pollinations AI art for '{query}'")
            else:
                print(f"Slide {idx+1}: Procedural theme canvas")
                img = build_procedural_bg(theme_cfg, idx)

    img = apply_cinematic_vignette(smart_crop_9_16(img), layout)
    img.save(out_bg)
    return ("image", out_bg, layout)


def build_overlay_png(idx, total, title, slide, theme_cfg, layout, out_png):
    chrome = find_chrome()
    accent = slide.get("accent") or theme_cfg["primary"]
    sec_accent = theme_cfg["secondary"]
    badge = html.escape(slide.get("badge", f"POINT {idx+1}").upper())
    heading = html.escape(slide.get("heading", ""))
    body = html.escape(slide.get("body", ""))
    title_clean = html.escape(title.replace("#Shorts", "").strip())

    dots = "".join(
        f'<span class="dot {"active" if d == idx else ""}" style="{"background:"+accent+";box-shadow:0 0 14px "+accent if d==idx else ""}"></span>'
        for d in range(total)
    )

    if layout == "hook":
        main_block = f"""
        <div class="hook-stage">
          <div class="alert-pill" style="background:{accent};box-shadow:0 0 32px {accent}88;">⚡ {badge}</div>
          <div class="hook-big">{heading}</div>
          <div class="hook-sub">{body}</div>
        </div>"""
    elif layout == "spotlight":
        main_block = f"""
        <div class="spotlight-card" style="border-left:10px solid {accent};">
          <div class="card-top">
            <span class="badge" style="background:{accent};">{badge}</span>
            <span class="counter">{idx+1} / {total}</span>
          </div>
          <div class="heading">{heading}</div>
          <div class="body">{body}</div>
        </div>"""
    elif layout == "contrast":
        main_block = f"""
        <div class="contrast-card" style="border-top:8px solid {sec_accent};">
          <div class="contrast-header" style="background:linear-gradient(90deg, {accent}33, {sec_accent}22);">
            <span class="badge" style="background:{sec_accent};">{badge}</span>
            <span class="counter">{idx+1} / {total}</span>
          </div>
          <div class="contrast-body">
            <div class="heading" style="color:{sec_accent};">{heading}</div>
            <div class="body">{body}</div>
          </div>
        </div>"""
    elif layout == "poll":
        main_block = f"""
        <div class="hack-card" style="border:3px solid #FACC15;box-shadow:0 0 48px #FACC1555;background:rgba(15,23,42,0.92);">
          <div class="badge" style="background:#FACC15;margin-bottom:22px;display:inline-block;">⏱️ {badge}</div>
          <div class="heading" style="color:#FEF08A;">{heading}</div>
          <div class="body" style="color:#FFFFFF;">{body}</div>
          <div style="margin-top:24px;font-family:'Montserrat',sans-serif;font-weight:800;font-size:28px;color:#34D399;">👇 COMMENT A OR B BELOW!</div>
        </div>"""
    else:
        main_block = f"""
        <div class="hack-card" style="border:3px solid {sec_accent};box-shadow:0 0 48px {sec_accent}44;">
          <div class="badge" style="background:{sec_accent};margin-bottom:22px;display:inline-block;">★ {badge}</div>
          <div class="heading">{heading}</div>
          <div class="body" style="color:#FEF3C7;">{body}</div>
        </div>"""

    page_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@700;800;900&family=Inter:wght@500;600;700&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {W}px; height: {H}px;
    background: transparent !important;
    font-family: 'Inter', 'Liberation Sans', sans-serif;
    color: #fff; overflow: hidden;
  }}
  .wrap {{
    width: 100%; height: 100%;
    padding: 88px 56px 120px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .top-bar {{ display: flex; flex-direction: column; align-items: center; gap: 16px; }}
  .brand-pill {{
    background: rgba(15, 23, 42, 0.78);
    border: 1.5px solid {sec_accent};
    color: {sec_accent}; font-family: 'Montserrat', sans-serif;
    font-weight: 800; font-size: 22px; letter-spacing: 2.5px;
    padding: 10px 26px; border-radius: 999px; text-transform: uppercase;
  }}
  .title {{
    text-align: center; font-family: 'Montserrat', sans-serif;
    font-weight: 900; font-size: 46px; line-height: 1.15;
    color: #FFFFFF; text-shadow: 0 6px 26px rgba(0,0,0,0.9);
  }}
  .hook-stage {{
    margin-top: auto; margin-bottom: 110px;
    display: flex; flex-direction: column; align-items: flex-start; gap: 24px;
  }}
  .alert-pill {{
    color: #090D16; font-family: 'Montserrat', sans-serif;
    font-weight: 900; font-size: 28px; letter-spacing: 2px;
    padding: 12px 28px; border-radius: 14px;
  }}
  .hook-big {{
    font-family: 'Montserrat', sans-serif; font-weight: 900;
    font-size: 68px; line-height: 1.08; color: #FFFFFF;
    text-shadow: 0 8px 30px rgba(0,0,0,0.95);
  }}
  .hook-sub {{
    font-size: 38px; line-height: 1.35; font-weight: 600; color: #E2E8F0;
    background: rgba(15, 23, 42, 0.75); padding: 20px 26px; border-radius: 18px;
    border-left: 6px solid {sec_accent};
  }}
  .spotlight-card {{
    margin-top: auto; margin-bottom: 90px;
    background: rgba(10, 15, 28, 0.84);
    border-radius: 28px; padding: 44px 42px;
    box-shadow: 0 24px 60px rgba(0,0,0,0.72);
  }}
  .contrast-card {{
    margin-top: auto; margin-bottom: 90px;
    background: rgba(12, 18, 34, 0.88);
    border-radius: 28px; overflow: hidden;
    box-shadow: 0 24px 60px rgba(0,0,0,0.75);
  }}
  .contrast-header {{
    display: flex; justify-content: space-between; align-items: center;
    padding: 24px 38px;
  }}
  .contrast-body {{ padding: 34px 40px 44px; }}
  .hack-card {{
    margin-top: auto; margin-bottom: 90px;
    background: rgba(10, 18, 28, 0.88);
    border-radius: 32px; padding: 48px 44px;
  }}
  .card-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px; }}
  .badge {{
    color: #090D16; font-family: 'Montserrat', sans-serif;
    font-weight: 900; font-size: 26px; letter-spacing: 1.5px;
    padding: 10px 24px; border-radius: 12px;
  }}
  .counter {{ font-family: 'Montserrat', sans-serif; font-weight: 800; font-size: 28px; color: #94A3B8; }}
  .heading {{
    font-family: 'Montserrat', sans-serif; font-weight: 800;
    font-size: 52px; line-height: 1.15; color: #FFFFFF; margin-bottom: 20px;
  }}
  .body {{ font-size: 40px; line-height: 1.38; font-weight: 600; color: #E2E8F0; }}
  .dots {{ display: flex; justify-content: center; gap: 16px; margin-bottom: 18px; }}
  .dot {{ width: 14px; height: 14px; border-radius: 50%; background: rgba(255,255,255,0.28); }}
  .dot.active {{ width: 42px; border-radius: 99px; }}
  .footer {{
    text-align: center; font-family: 'Montserrat', sans-serif;
    font-weight: 700; font-size: 24px; letter-spacing: 1.2px; color: #E2E8F0;
    background: rgba(15, 23, 42, 0.76); border: 1px solid rgba(255,255,255,0.22);
    padding: 12px 26px; border-radius: 999px; align-self: center;
  }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="top-bar">
      <span class="brand-pill">UPSC &amp; PUNJAB PCS PRELIMS</span>
      <div class="title">{title_clean}</div>
    </div>
    <div>
      {main_block}
      <div class="dots">{dots}</div>
    </div>
    <div class="footer">📲 Telegram: t.me/UPSC_PCS_Auto &bull; Daily PDFs &amp; PYQs</div>
  </div>
</body>
</html>"""

    html_path = f"overlay_{idx}.html"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(page_html)

    if chrome:
        subprocess.run([
            chrome, "--headless", "--no-sandbox", "--disable-gpu",
            "--default-background-color=00000000",
            "--virtual-time-budget=2000",
            f"--window-size={W},{H}",
            f"--screenshot={out_png}",
            f"file://{os.path.abspath(html_path)}"
        ], check=True)
    else:
        raise RuntimeError("Chrome/Chromium not found for HTML overlay rendering")


def _find_font(bold=True):
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold else
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def _hex_to_rgb(hx):
    hx = str(hx or "#3B82F6").lstrip("#")
    if len(hx) != 6:
        return (59, 130, 246)
    return tuple(int(hx[i:i+2], 16) for i in (0, 2, 4))


def _wrap_text(draw, text, font, max_w):
    words = str(text or "").split()
    lines, cur = [], []
    for w in words:
        test = " ".join(cur + [w])
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_w or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines


def _perspective_coeffs(pa, pb):
    matrix = []
    for p1, p2 in zip(pa, pb):
        matrix.append([p1[0], p1[1], 1, 0, 0, 0, -p2[0]*p1[0], -p2[0]*p1[1]])
        matrix.append([0, 0, 0, p1[0], p1[1], 1, -p2[1]*p1[0], -p2[1]*p1[1]])
    A = np.array(matrix, dtype=np.float64)
    B = np.array(pb).reshape(8)
    return np.linalg.solve(A, B)


def _tilt_sprite_3d(sprite, yaw_deg):
    """Apply true 2.5D perspective Y-axis rotation to an RGBA sprite."""
    if abs(yaw_deg) < 0.4:
        return sprite
    w, h = sprite.size
    rad = np.deg2rad(max(-65.0, min(65.0, yaw_deg)))
    scale_x = max(0.18, abs(np.cos(rad)))
    dx = (1.0 - scale_x) * w * 0.5
    dy = abs(np.sin(rad)) * h * 0.10
    if yaw_deg >= 0:
        dst = [(dx, dy), (w - dx, 0), (w - dx, h), (dx, h - dy)]
    else:
        dst = [(dx, 0), (w - dx, dy), (w - dx, h - dy), (dx, h)]
    src_pts = [(0, 0), (w, 0), (w, h), (0, h)]
    coeffs = _perspective_coeffs(dst, src_pts)
    return sprite.transform((w, h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)


def _make_card_sprite(width, height, accent_rgb, label, text, font_lbl, font_txt, bg_rgba=(15, 23, 42, 232)):
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 3D extruded depth shadow
    d.rounded_rectangle((10, 14, width - 2, height - 2), radius=26, fill=(0, 0, 0, 145))
    d.rounded_rectangle((0, 0, width - 12, height - 12), radius=26, fill=bg_rgba, outline=accent_rgb + (220,), width=4)
    # Top accent bar
    d.rounded_rectangle((0, 0, width - 12, 14), radius=10, fill=accent_rgb + (255,))
    y_cur = 28
    if label:
        bbox = d.textbbox((0, 0), label, font=font_lbl)
        pw = (bbox[2] - bbox[0]) + 28
        ph = (bbox[3] - bbox[1]) + 14
        d.rounded_rectangle((24, y_cur, 24 + pw, y_cur + ph), radius=10, fill=accent_rgb + (255,))
        d.text((38, y_cur + 6), label, font=font_lbl, fill=(9, 13, 22, 255))
        y_cur += ph + 16
    for ln in _wrap_text(d, text, font_txt, width - 64)[:4]:
        d.text((26, y_cur), ln, font=font_txt, fill=(241, 245, 249, 255))
        y_cur += 40
    return img


def _paste_centered(canvas, sprite, cx, cy, scale=1.0, yaw_deg=0.0, alpha=1.0):
    if alpha <= 0.02 or scale <= 0.05:
        return
    sp = _tilt_sprite_3d(sprite, yaw_deg)
    if abs(scale - 1.0) > 0.02:
        nw = max(4, int(sp.width * scale))
        nh = max(4, int(sp.height * scale))
        sp = sp.resize((nw, nh), Image.Resampling.BILINEAR)
    if alpha < 0.99:
        r, g, b, a = sp.split()
        a = a.point(lambda p: int(p * alpha))
        sp = Image.merge("RGBA", (r, g, b, a))
    x0 = int(cx - sp.width / 2)
    y0 = int(cy - sp.height / 2)
    canvas.alpha_composite(sp, (x0, y0))


def render_25d_animated_clip(idx, total, title, slide, theme_cfg, bg_img_path, clip_dur, out_clip):
    from PIL import ImageFont
    fps_25d = FPS
    n_frames = max(24, int(clip_dur * fps_25d))
    accent_rgb = _hex_to_rgb(slide.get("accent") or theme_cfg["primary"])
    sec_rgb = _hex_to_rgb(theme_cfg["secondary"])
    f_bold_path = _find_font(True)
    f_reg_path = _find_font(False)
    f_title = ImageFont.truetype(f_bold_path, 42) if f_bold_path else ImageFont.load_default()
    f_head = ImageFont.truetype(f_bold_path, 46) if f_bold_path else ImageFont.load_default()
    f_lbl = ImageFont.truetype(f_bold_path, 22) if f_bold_path else ImageFont.load_default()
    f_txt = ImageFont.truetype(f_reg_path or f_bold_path, 30) if (f_reg_path or f_bold_path) else ImageFont.load_default()
    f_vs = ImageFont.truetype(f_bold_path, 32) if f_bold_path else ImageFont.load_default()

    # Preload high-res background (1280x2275) for smooth 2.5D camera pan/zoom
    bg_raw = Image.open(bg_img_path).convert("RGB").resize((1240, 2200), Image.Resampling.LANCZOS)

    title_clean = title.replace("#Shorts", "").strip()
    badge = str(slide.get("badge", f"VISUAL {idx+1}")).upper()
    heading = str(slide.get("heading", ""))
    body = str(slide.get("body", ""))
    vtype = str(slide.get("visual_type", "")).lower().strip()
    vitems = slide.get("visual_items") or []
    layout = str(slide.get("layout", "")).lower().strip()

    # Pre-render foreground HUD (title + pill + footer)
    hud = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hud)
    hd.rounded_rectangle((W // 2 - 250, 74, W // 2 + 250, 126), radius=26, fill=(15, 23, 42, 220), outline=sec_rgb + (255,), width=2)
    hd.text((W // 2, 100), "2.5D VISUAL SERIES • UPSC & PCS", font=f_lbl, fill=sec_rgb + (255,), anchor="mm")
    ty = 152
    for ln in _wrap_text(hd, title_clean, f_title, W - 120)[:2]:
        hd.text((W // 2 + 2, ty + 3), ln, font=f_title, fill=(0, 0, 0, 210), anchor="ma")
        hd.text((W // 2, ty), ln, font=f_title, fill=(255, 255, 255, 255), anchor="ma")
        ty += 50
    # Progress dots
    dot_start = W // 2 - ((total - 1) * 34) // 2
    for d_i in range(total):
        dcx = dot_start + d_i * 34
        col = accent_rgb + (255,) if d_i == idx else (255, 255, 255, 85)
        r_d = 10 if d_i == idx else 6
        hd.ellipse((dcx - r_d, 1748 - r_d, dcx + r_d, 1748 + r_d), fill=col)
    hd.rounded_rectangle((W // 2 - 290, 1780, W // 2 + 290, 1830), radius=25, fill=(15, 23, 42, 215), outline=(255, 255, 255, 70), width=1)
    hd.text((W // 2, 1805), "t.me/UPSC_PCS_Auto  •  Daily PDFs & PYQs", font=f_lbl, fill=(226, 232, 240, 255), anchor="mm")

    # Pre-render visual sprites based on visual_type
    sprites = []
    if vtype == "compare" and len(vitems) >= 2:
        l_it = vitems[0] if isinstance(vitems[0], dict) else {"label": "A", "detail": str(vitems[0])}
        r_it = vitems[1] if isinstance(vitems[1], dict) else {"label": "B", "detail": str(vitems[1])}
        sprites.append(_make_card_sprite(450, 390, accent_rgb, str(l_it.get("label", "CONCEPT A")), str(l_it.get("detail", "")), f_lbl, f_txt))
        sprites.append(_make_card_sprite(450, 390, sec_rgb, str(r_it.get("label", "CONCEPT B")), str(r_it.get("detail", "")), f_lbl, f_txt))
        mode = "compare"
    elif vtype in ("flow", "timeline") and len(vitems) >= 2:
        for n_i, it in enumerate(vitems[:3]):
            lbl = str(it.get("label", f"STEP {n_i+1}") if isinstance(it, dict) else f"STEP {n_i+1}")
            det = str(it.get("detail", "") if isinstance(it, dict) else it)
            col = accent_rgb if n_i % 2 == 0 else sec_rgb
            sprites.append(_make_card_sprite(880, 210, col, lbl, det, f_lbl, f_txt))
        mode = "flow"
    elif layout == "poll":
        sprites.append(_make_card_sprite(880, 340, (250, 204, 21), f"3-SEC QUIZ • {badge}", body, f_lbl, f_txt))
        mode = "poll"
    else:
        sprites.append(_make_card_sprite(900, 380, accent_rgb, badge, body, f_lbl, f_txt))
        mode = "single"

    # Particle seeds
    rng = np.random.default_rng(seed=42 + idx * 17)
    p_x = rng.uniform(40, W - 40, size=18)
    p_y = rng.uniform(180, H - 180, size=18)
    p_spd = rng.uniform(35, 110, size=18)
    p_rad = rng.integers(3, 8, size=18)

    ffmpeg_cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(fps_25d), "-i", "-",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", out_clip
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)

    try:
        for f_idx in range(n_frames):
            t = f_idx / fps_25d
            prog = f_idx / max(1, n_frames - 1)

            # Layer 0: Smooth 2.5D background pan/zoom
            zoom = 1.0 + 0.08 * prog
            cw, ch = int(W / zoom), int(H / zoom)
            pan_x = int((bg_raw.width - cw) * (0.5 + 0.35 * np.sin(prog * np.pi + idx)))
            pan_y = int((bg_raw.height - ch) * (0.5 + 0.25 * np.cos(prog * np.pi)))
            pan_x = max(0, min(bg_raw.width - cw, pan_x))
            pan_y = max(0, min(bg_raw.height - ch, pan_y))
            frame = bg_raw.crop((pan_x, pan_y, pan_x + cw, pan_y + ch)).resize((W, H), Image.Resampling.BILINEAR).convert("RGBA")

            # Layer 1: Dark atmospheric vignette + Animated 2.5D Perspective Floor Grid
            ov = Image.new("RGBA", (W, H), (6, 10, 22, 130))
            od = ImageDraw.Draw(ov)
            horizon_y = 1220
            # Vanishing rays
            for gx in range(-6, 7):
                od.line([(W // 2 + gx * 45, horizon_y), (W // 2 + gx * 260, H)], fill=accent_rgb + (55,), width=2)
            # Scrolling horizontal depth lines
            scroll = (t * 0.65) % 1.0
            for gy_i in range(8):
                depth = (gy_i + scroll) / 8.0
                y_line = int(horizon_y + (H - horizon_y) * (depth ** 1.7))
                alpha_l = int(20 + 65 * depth)
                od.line([(0, y_line), (W, y_line)], fill=sec_rgb + (alpha_l,), width=2)

            # Floating 2.5D depth particles
            for pi in range(len(p_x)):
                py_cur = (p_y[pi] - t * p_spd[pi]) % (H - 220) + 110
                px_cur = p_x[pi] + 18 * np.sin(t * 1.4 + pi)
                pr = int(p_rad[pi])
                od.ellipse((px_cur - pr, py_cur - pr, px_cur + pr, py_cur + pr), fill=sec_rgb + (135 if pi % 2 == 0 else 75,))

            # Animated Heading + left-to-right drawing underline bar
            h_alpha = min(1.0, max(0.0, (t - 0.15) / 0.45))
            if h_alpha > 0.05:
                hy = 340 + int(30 * (1.0 - h_alpha))
                for ln in _wrap_text(od, heading, f_head, W - 130)[:2]:
                    od.text((W // 2, hy), ln, font=f_head, fill=(255, 255, 255, int(255 * h_alpha)), anchor="ma")
                    hy += 54
                bar_w = int(340 * min(1.0, max(0.0, (t - 0.35) / 0.55)))
                if bar_w > 4:
                    od.rounded_rectangle((W // 2 - bar_w, hy + 8, W // 2 + bar_w, hy + 15), radius=4, fill=sec_rgb + (240,))

            # Layer 2: True 3D-tilting & sequentially revealed visual diagram
            float_y = 10 * np.sin(t * 1.7)
            if mode == "compare":
                p1 = min(1.0, max(0.0, (t - 0.55) / 0.55))
                e1 = 1.0 - (1.0 - p1) ** 3
                _paste_centered(ov, sprites[0], 295 - int(180 * (1 - e1)), 930 + float_y, scale=0.86 + 0.14 * e1, yaw_deg=26 * (1 - e1) + 4 * np.sin(t * 1.2), alpha=e1)

                p_vs = min(1.0, max(0.0, (t - 1.35) / 0.35))
                if p_vs > 0.05:
                    vs_r = int(42 * (0.5 + 0.5 * p_vs) + 4 * np.sin(t * 4.5))
                    od.ellipse((W // 2 - vs_r, 930 - vs_r, W // 2 + vs_r, 930 + vs_r), fill=sec_rgb + (255,), outline=(255, 255, 255, 230), width=3)
                    od.text((W // 2, 930), "VS", font=f_vs, fill=(9, 13, 22, 255), anchor="mm")

                p2 = min(1.0, max(0.0, (t - 1.75) / 0.55))
                e2 = 1.0 - (1.0 - p2) ** 3
                _paste_centered(ov, sprites[1], 785 + int(180 * (1 - e2)), 930 - float_y, scale=0.86 + 0.14 * e2, yaw_deg=-26 * (1 - e2) - 4 * np.sin(t * 1.2), alpha=e2)

            elif mode == "flow":
                y_slots = [670, 965, 1260]
                for ni, sp in enumerate(sprites):
                    t_start = 0.55 + ni * 1.15
                    pn = min(1.0, max(0.0, (t - t_start) / 0.50))
                    en = 1.0 - (1.0 - pn) ** 3
                    if en > 0.02:
                        _paste_centered(ov, sp, W // 2, y_slots[ni] + float_y * 0.5, scale=0.88 + 0.12 * en, yaw_deg=(1 if ni % 2 == 0 else -1) * 22 * (1 - en) + 3 * np.sin(t + ni), alpha=en)
                    # Draw animated glowing connector arrow to next node
                    if ni < len(sprites) - 1:
                        pa = min(1.0, max(0.0, (t - (t_start + 0.55)) / 0.45))
                        if pa > 0.05:
                            ay0 = y_slots[ni] + 102
                            ay1 = int(ay0 + 78 * pa)
                            od.line([(W // 2, ay0), (W // 2, ay1)], fill=sec_rgb + (255,), width=7)
                            if pa > 0.85:
                                od.polygon([(W // 2 - 14, ay1 - 4), (W // 2 + 14, ay1 - 4), (W // 2, ay1 + 16)], fill=sec_rgb + (255,))
            else:
                p1 = min(1.0, max(0.0, (t - 0.45) / 0.55))
                e1 = 1.0 - (1.0 - p1) ** 3
                _paste_centered(ov, sprites[0], W // 2, 920 + float_y, scale=0.85 + 0.15 * e1, yaw_deg=24 * (1 - e1) + 4 * np.sin(t * 1.1), alpha=e1)
                if mode == "poll":
                    # Animated 3-sec countdown timer bar
                    rem = max(0.0, 1.0 - max(0.0, (t - 1.2) / max(1.5, clip_dur - 1.5)))
                    od.rounded_rectangle((140, 1140, 940, 1164), radius=12, fill=(30, 41, 59, 220))
                    if rem > 0.02:
                        od.rounded_rectangle((140, 1140, 140 + int(800 * rem), 1164), radius=12, fill=(250, 204, 21, 255))

            frame = Image.alpha_composite(frame, ov)
            frame = Image.alpha_composite(frame, hud).convert("RGB")
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg 2.5D pipe exited with {ret}")


def _gemini_generate_threejs_code(idx, title, slide, clip_dur, api_key, fix_err=None, prev_code=None):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    if fix_err and prev_code:
        prompt = (
            "Fix this Three.js JavaScript scene code so it runs with zero errors.\n"
            "Return ONLY raw JS defining window.buildScene() and window.updateScene(t, dur). No markdown fences.\n\n"
            f"ERROR:\n{fix_err[:1000]}\n\nCODE:\n{prev_code}"
        )
    else:
        slide_json = json.dumps(slide, ensure_ascii=False)
        prompt = (
            "You are a 2.5D/3D educational motion-graphics director (Rick's Clips / Vox / CGP Grey style) using Three.js.\n"
            f"Write ONLY the JavaScript functions `window.buildScene()` and `window.updateScene(t, dur)` for Slide {idx+1} of a UPSC/PCS Prelims Short.\n"
            f"Topic: {title}\nSlide: {slide_json}\nDuration: {clip_dur:.2f}s.\n\n"
            "AVAILABLE GLOBALS IN TEMPLATE:\n"
            "- `THREE`, `scene`, `camera` (positioned at (0, 2.2, 9.5) looking at (0, 1.0, 0))\n"
            "- `makeStickman(hexColor, hasGlasses)` -> Group with `.head`, `.leftArm`, `.rightArm`, `.leftLeg`, `.rightLeg`\n"
            "- `makeLabelSprite(text, bgHex, textHex, fontSize)` -> crisp 3D billboard Sprite (keep text <= 28 chars, use \\n for 2 lines)\n"
            "- `makeBoxPillar(w, h, d, hexColor)` -> 3D beveled/outlined pillar Mesh\n"
            "- `makeArrow3D(fromVec3, toVec3, hexColor)` -> 3D glowing arrow Group\n"
            "- `makeGlobe(radius, hexColor)` -> 3D Earth wireframe + core Group\n\n"
            "RULES:\n"
            "1. Create a rich, visual 2.5D/3D scene (stickmen acting/pointing, pillars rising, arrows connecting, globes spinning, or comparison stages) — NOT static text walls.\n"
            "2. Keep all objects within x in [-3.4, 3.4], y in [0.0, 4.4], z in [-2.5, 2.5] so they stay centered between top title and bottom captions.\n"
            "3. Animate smoothly in `window.updateScene(t, dur)` as `t` goes from 0 to `dur` (move camera gently, animate stickman limbs/walking, scale/lift pillars, pulse highlights).\n"
            "4. Return ONLY valid JavaScript (no <script> tags, no markdown fences)."
        )

    r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=45)
    if r.status_code != 200:
        return None
    cands = r.json().get("candidates") or []
    parts = (cands[0].get("content") or {}).get("parts") or [] if cands else []
    code = "".join(p.get("text", "") for p in parts).strip()
    code = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", code, flags=re.MULTILINE).strip()
    return code if ("buildScene" in code and "updateScene" in code) else None


def _build_threejs_html(js_user_code, clip_dur):
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  * {{ margin: 0; padding: 0; }}
  html, body {{ width: 720px; height: 1280px; overflow: hidden; background: #070B19; }}
  canvas {{ display: block; width: 720px; height: 1280px; }}
</style>
<script src="https://unpkg.com/three@0.160.0/build/three.min.js"></script>
</head>
<body>
<script>
const W = 720, H = 1280;
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x070b19);
scene.fog = new THREE.FogExp2(0x070b19, 0.045);

const camera = new THREE.PerspectiveCamera(46, W / H, 0.1, 100);
camera.position.set(0, 2.2, 9.5);
camera.lookAt(0, 1.1, 0);

const renderer = new THREE.WebGLRenderer({{ antialias: true, preserveDrawingBuffer: true }});
renderer.setSize(W, H);
renderer.setPixelRatio(1);
renderer.shadowMap.enabled = true;
document.body.appendChild(renderer.domElement);

scene.add(new THREE.AmbientLight(0xffffff, 0.75));
const dirLight = new THREE.DirectionalLight(0xfff4d6, 1.35);
dirLight.position.set(5, 10, 7);
scene.add(dirLight);
const rimLight = new THREE.PointLight(0x38bdf8, 1.4, 25);
rimLight.position.set(-5, 4, -4);
scene.add(rimLight);

const grid = new THREE.GridHelper(28, 28, 0x3b82f6, 0x1e293b);
grid.position.y = 0;
scene.add(grid);

function makeBoxPillar(w, h, d, hexColor) {{
  const geo = new THREE.BoxGeometry(w, h, d);
  const mat = new THREE.MeshStandardMaterial({{ color: hexColor, roughness: 0.35, metalness: 0.15 }});
  const mesh = new THREE.Mesh(geo, mat);
  const edges = new THREE.EdgesGeometry(geo);
  const line = new THREE.LineSegments(edges, new THREE.LineBasicMaterial({{ color: 0xffffff, transparent: true, opacity: 0.45 }}));
  mesh.add(line);
  return mesh;
}}

function makeStickman(hexColor, hasGlasses) {{
  const g = new THREE.Group();
  const mat = new THREE.MeshStandardMaterial({{ color: hexColor, roughness: 0.4 }});
  const outlineMat = new THREE.MeshBasicMaterial({{ color: 0x0f172a }});
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.32, 18, 18), mat);
  head.position.y = 1.65;
  g.add(head);
  if (hasGlasses) {{
    const gl = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.12, 0.12), outlineMat);
    gl.position.set(0, 1.67, 0.28);
    g.add(gl);
  }}
  const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.11, 0.78, 12), mat);
  torso.position.y = 0.96;
  g.add(torso);
  function limb(x, y, len) {{
    const p = new THREE.Group();
    p.position.set(x, y, 0);
    const m = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.05, len, 10), mat);
    m.position.y = -len / 2;
    p.add(m);
    g.add(p);
    return p;
  }}
  g.head = head;
  g.leftArm = limb(-0.22, 1.28, 0.56);
  g.rightArm = limb(0.22, 1.28, 0.56);
  g.leftLeg = limb(-0.12, 0.58, 0.58);
  g.rightLeg = limb(0.12, 0.58, 0.58);
  return g;
}}

function makeLabelSprite(text, bgHex, textHex, fontSize) {{
  const canvas = document.createElement("canvas");
  canvas.width = 640;
  canvas.height = 192;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = bgHex || "#0f172a";
  ctx.strokeStyle = "#facc15";
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.roundRect(12, 12, 616, 168, 28);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = textHex || "#ffffff";
  ctx.font = "bold " + (fontSize || 38) + "px Arial, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const lines = String(text || "").split("\n").slice(0, 3);
  const lh = (fontSize || 38) * 1.18;
  const sy = 96 - ((lines.length - 1) * lh) / 2;
  lines.forEach((ln, idx) => ctx.fillText(ln, 320, sy + idx * lh, 580));
  const tex = new THREE.CanvasTexture(canvas);
  const mat = new THREE.SpriteMaterial({{ map: tex, transparent: true }});
  const sp = new THREE.Sprite(mat);
  sp.scale.set(3.4, 1.02, 1);
  return sp;
}}

function makeArrow3D(fromVec, toVec, hexColor) {{
  const dir = new THREE.Vector3().subVectors(toVec, fromVec);
  const len = Math.max(0.1, dir.length());
  return new THREE.ArrowHelper(dir.normalize(), fromVec, len, hexColor || 0xfacc15, 0.32, 0.18);
}}

function makeGlobe(radius, hexColor) {{
  const g = new THREE.Group();
  const core = new THREE.Mesh(
    new THREE.SphereGeometry(radius || 1.1, 24, 24),
    new THREE.MeshStandardMaterial({{ color: 0x0f2942, roughness: 0.6 }})
  );
  const wire = new THREE.Mesh(
    new THREE.SphereGeometry((radius || 1.1) * 1.02, 18, 18),
    new THREE.MeshBasicMaterial({{ color: hexColor || 0x38bdf8, wireframe: true }})
  );
  g.add(core);
  g.add(wire);
  return g;
}}

{js_user_code}

window.buildScene();
window.__renderAt = function(t) {{
  window.updateScene(t, {clip_dur:.3f});
  renderer.render(scene, camera);
}};
window.__renderAt(0);
window.__threeReady = true;
</script>
</body>
</html>"""


def _build_hud_overlay_png(idx, total, title, theme_cfg, out_png):
    from PIL import ImageFont
    accent_rgb = _hex_to_rgb(theme_cfg["primary"])
    sec_rgb = _hex_to_rgb(theme_cfg["secondary"])
    f_bold_path = _find_font(True)
    f_title = ImageFont.truetype(f_bold_path, 42) if f_bold_path else ImageFont.load_default()
    f_lbl = ImageFont.truetype(f_bold_path, 22) if f_bold_path else ImageFont.load_default()

    hud = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hud)
    hd.rounded_rectangle((W // 2 - 250, 74, W // 2 + 250, 126), radius=26, fill=(15, 23, 42, 220), outline=sec_rgb + (255,), width=2)
    hd.text((W // 2, 100), "3D VISUAL EXPLAINER • UPSC & PCS", font=f_lbl, fill=sec_rgb + (255,), anchor="mm")
    ty = 152
    for ln in _wrap_text(hd, title.replace("#Shorts", "").strip(), f_title, W - 120)[:2]:
        hd.text((W // 2 + 2, ty + 3), ln, font=f_title, fill=(0, 0, 0, 210), anchor="ma")
        hd.text((W // 2, ty), ln, font=f_title, fill=(255, 255, 255, 255), anchor="ma")
        ty += 50
    dot_start = W // 2 - ((total - 1) * 34) // 2
    for d_i in range(total):
        dcx = dot_start + d_i * 34
        col = accent_rgb + (255,) if d_i == idx else (255, 255, 255, 85)
        r_d = 10 if d_i == idx else 6
        hd.ellipse((dcx - r_d, 1748 - r_d, dcx + r_d, 1748 + r_d), fill=col)
    hd.rounded_rectangle((W // 2 - 290, 1780, W // 2 + 290, 1830), radius=25, fill=(15, 23, 42, 215), outline=(255, 255, 255, 70), width=1)
    hd.text((W // 2, 1805), "t.me/UPSC_PCS_Auto  •  Daily PDFs & PYQs", font=f_lbl, fill=(226, 232, 240, 255), anchor="mm")
    hud.save(out_png)


def render_threejs_25d_clip(idx, total, title, slide, theme_cfg, bg_img_path, clip_dur, out_clip):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        print(f"Slide {idx+1}: Playwright unavailable, using 2.5D motion fallback.")
        render_25d_animated_clip(idx, total, title, slide, theme_cfg, bg_img_path, clip_dur, out_clip)
        return

    if not api_key:
        render_25d_animated_clip(idx, total, title, slide, theme_cfg, bg_img_path, clip_dur, out_clip)
        return

    code = _gemini_generate_threejs_code(idx, title, slide, clip_dur, api_key)
    raw_mp4 = f"three_raw_{idx}.mp4"
    rendered_ok = False
    fps_3d = 24
    n_frames = max(24, int(clip_dur * fps_3d))

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"]
        )
        try:
            for attempt in range(2):
                if not code:
                    break
                html_path = f"three_scene_{idx}.html"
                with open(html_path, "w", encoding="utf-8") as f:
                    f.write(_build_threejs_html(code, clip_dur))

                errors = []
                page = browser.new_page(viewport={"width": 720, "height": 1280})
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.goto(f"file://{os.path.abspath(html_path)}", wait_until="networkidle", timeout=30000)

                ready = False
                try:
                    ready = page.evaluate("Boolean(window.__threeReady)")
                    if ready:
                        page.evaluate(f"window.__renderAt({clip_dur * 0.5:.3f})")
                except Exception as eval_err:
                    errors.append(str(eval_err))

                if ready and not errors:
                    proc = subprocess.Popen([
                        "ffmpeg", "-y", "-f", "image2pipe", "-vcodec", "mjpeg",
                        "-r", str(fps_3d), "-i", "-",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-pix_fmt", "yuv420p", raw_mp4
                    ], stdin=subprocess.PIPE)
                    try:
                        for f_i in range(n_frames):
                            t = f_i / fps_3d
                            page.evaluate(f"window.__renderAt({t:.3f})")
                            jpg_bytes = page.screenshot(type="jpeg", quality=90)
                            proc.stdin.write(jpg_bytes)
                    finally:
                        proc.stdin.close()
                        ret = proc.wait()
                    page.close()
                    if ret == 0 and os.path.exists(raw_mp4):
                        rendered_ok = True
                        break

                err_str = "; ".join(errors) or "Three.js scene did not initialize"
                print(f"Slide {idx+1} Three.js attempt {attempt+1} error: {err_str[:220]}")
                page.close()
                if attempt == 0:
                    code = _gemini_generate_threejs_code(idx, title, slide, clip_dur, api_key, fix_err=err_str, prev_code=code)
        finally:
            browser.close()

    if not rendered_ok:
        print(f"Slide {idx+1}: Three.js fallback to 2.5D motion engine.")
        render_25d_animated_clip(idx, total, title, slide, theme_cfg, bg_img_path, clip_dur, out_clip)
        return

    hud_png = f"three_hud_{idx}.png"
    _build_hud_overlay_png(idx, total, title, theme_cfg, hud_png)
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_mp4, "-loop", "1", "-i", hud_png,
        "-filter_complex",
        f"[0:v]scale={W}:{H}:flags=lanczos,fps={FPS},tpad=stop_mode=clone:stop_duration=10[base];"
        f"[1:v]scale={W}:{H},format=rgba[hud];"
        f"[base][hud]overlay=0:0,format=yuv420p[v]",
        "-map", "[v]", "-t", f"{clip_dur:.2f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", out_clip
    ], check=True)
    print(f"Slide {idx+1}: Rendered Three.js 3D/2.5D scene ({clip_dur:.1f}s)")


def _gemini_tts_chunk(text, voice_name, api_key, out_wav):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent?key={api_key}"
    directed_prompt = (
        "Read aloud as a warm, calm, articulate human UPSC mentor speaking at a natural, "
        "unhurried, engaging documentary pace with clear pauses between sentences:\n\n" + text
    )
    r = requests.post(
        url,
        json={
            "contents": [{"parts": [{"text": directed_prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "temperature": 0.7,
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": voice_name}
                    }
                },
            },
        },
        timeout=45,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Gemini TTS {r.status_code}: {r.text[:200]}")
    for cand in r.json().get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or {}
            b64 = inline.get("data")
            if b64:
                pcm_bytes = base64.b64decode(b64)
                with wave.open(out_wav, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(24000)
                    wf.writeframes(pcm_bytes)
                return True
    raise RuntimeError("Gemini TTS returned no audio payload")


def generate_segment_voiceover(text, title, seg_idx, out_wav):
    """Natural human voiceover: Gemini 2.5 Flash TTS primary, Kokoro-82M (0.90x calm pace) fallback."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            h = int(hashlib.md5(title.encode()).hexdigest()[:2], 16)
            voice_name = "Charon" if h % 2 == 0 else "Aoede"
            _gemini_tts_chunk(text, voice_name, api_key, out_wav)
            if os.path.exists(out_wav) and os.path.getsize(out_wav) > 5000:
                print(f"Segment {seg_idx+1}: Gemini 2.5 Flash TTS ({voice_name})")
                return
        except Exception as e:
            print(f"Segment {seg_idx+1} Gemini TTS fallback: {e}")

    try:
        import soundfile as sf
        from kokoro_onnx import Kokoro

        model_url = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx"
        voices_url = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
        if not os.path.exists("kokoro-v1.0.int8.onnx"):
            with open("kokoro-v1.0.int8.onnx", "wb") as f:
                f.write(requests.get(model_url, timeout=60).content)
        if not os.path.exists("voices-v1.0.bin"):
            with open("voices-v1.0.bin", "wb") as f:
                f.write(requests.get(voices_url, timeout=45).content)

        kokoro = Kokoro("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")
        h = int(hashlib.md5(title.encode()).hexdigest()[:2], 16)
        voice, lang = ("af_heart", "en-us") if h % 2 == 0 else ("bm_george", "en-gb")
        # Calm, unhurried pace (0.90x instead of 1.04x)
        samples, sample_rate = kokoro.create(text, voice=voice, speed=0.90, lang=lang)
        sf.write(out_wav, samples, sample_rate)
        if os.path.exists(out_wav) and os.path.getsize(out_wav) > 5000:
            print(f"Segment {seg_idx+1}: Kokoro-82M ({voice}, 0.90x)")
            return
    except Exception as e:
        print(f"Kokoro fallback to Piper: {e}")

    from gtts import gTTS
    gTTS(text=text, lang="en", tld="co.in", slow=False).save(f"voice_tmp_{seg_idx}.mp3")
    subprocess.run(["ffmpeg", "-y", "-i", f"voice_tmp_{seg_idx}.mp3", out_wav], check=True)


def split_narration_into_segments(narration, slide_narrations, n):
    if isinstance(slide_narrations, list) and len(slide_narrations) >= n:
        return [str(x).strip() for x in slide_narrations[:n]]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", narration.strip()) if s.strip()]
    if len(sentences) >= n:
        groups = [[] for _ in range(n)]
        for idx, s in enumerate(sentences):
            groups[min(n - 1, int(idx * n / len(sentences)))].append(s)
        return [" ".join(g) if g else narration for g in groups]
    words = narration.split()
    chunk = max(1, len(words) // n)
    return [" ".join(words[i * chunk:(i + 1) * chunk if i < n - 1 else len(words)]) for i in range(n)]


def build_synced_voiceover(segments, title):
    seg_durations = []
    padded_wavs = []
    for i, seg_text in enumerate(segments):
        raw_wav = f"seg_raw_{i}.wav"
        pad_wav = f"seg_pad_{i}.wav"
        generate_segment_voiceover(seg_text, title, i, raw_wav)
        # Add clean 0.35s breathing pause after each segment (0.60s on final slide)
        pad_sec = 0.60 if i == len(segments) - 1 else 0.35
        subprocess.run([
            "ffmpeg", "-y", "-i", raw_wav,
            "-af", f"aresample=24000,apad=pad_dur={pad_sec}",
            "-ar", "24000", "-ac", "1", pad_wav
        ], check=True)
        seg_durations.append(max(3.5, get_duration(pad_wav)))
        padded_wavs.append(pad_wav)

    with open("voice_concat.txt", "w", encoding="utf-8") as f:
        for pw in padded_wavs:
            f.write(f"file '{os.path.abspath(pw)}'\n")
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "voice_concat.txt",
        "-c:a", "pcm_s16le", "voice.wav"
    ], check=True)
    return seg_durations


def write_wav(path, audio_float, sr=24000):
    pcm = np.clip(audio_float * 32767, -32767, 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def synthesize_audio_assets(duration_sec, transition_times, hack_time):
    sr = 24000
    n_samples = int((duration_sec + 1.0) * sr)
    t = np.linspace(0, n_samples / sr, n_samples, dtype=np.float32)

    pad = (
        0.35 * np.sin(2 * np.pi * 146.83 * t) +
        0.25 * np.sin(2 * np.pi * 220.00 * t) +
        0.20 * np.sin(2 * np.pi * 261.63 * t) +
        0.15 * np.sin(2 * np.pi * 329.63 * t)
    )
    lfo = 0.65 + 0.35 * np.sin(2 * np.pi * 0.22 * t)
    write_wav("bgm_auto.wav", pad * lfo * 0.11, sr)

    sfx = np.zeros(n_samples, dtype=np.float32)
    rng = np.random.default_rng(42)
    whoosh_len = int(0.32 * sr)
    wt = np.linspace(0, 1, whoosh_len, dtype=np.float32)
    whoosh_env = np.sin(np.pi * wt) ** 2
    raw_noise = rng.normal(0, 1, whoosh_len).astype(np.float32)
    kernel = np.ones(18, dtype=np.float32) / 18.0
    whoosh = np.convolve(raw_noise, kernel, mode="same") * whoosh_env * 0.38

    for ts in transition_times:
        idx = int(max(0, ts - 0.15) * sr)
        end = min(n_samples, idx + whoosh_len)
        sfx[idx:end] += whoosh[:end - idx]

    ding_len = int(0.65 * sr)
    dt = np.linspace(0, 0.65, ding_len, dtype=np.float32)
    ding = (np.sin(2 * np.pi * 880 * dt) + 0.5 * np.sin(2 * np.pi * 1318.5 * dt)) * np.exp(-6.5 * dt) * 0.20
    h_idx = int(max(0, hack_time) * sr)
    h_end = min(n_samples, h_idx + ding_len)
    if h_end > h_idx:
        sfx[h_idx:h_end] += ding[:h_end - h_idx]
    write_wav("sfx_auto.wav", sfx, sr)


def get_duration(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ]).decode().strip()
    return float(out)


def fmt_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_synced_karaoke_ass(segments, seg_durations, out_ass):
    """Build readable 4-word gold-highlight captions synced directly to each segment's actual duration."""
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Montserrat,60,&H0000D7FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,6,3,2,60,60,210,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    cur_t = 0.0
    for seg_text, seg_dur in zip(segments, seg_durations):
        words = re.findall(r"\S+", seg_text)
        if not words:
            cur_t += seg_dur
            continue
        spoken_dur = max(1.0, seg_dur - 0.35)
        chunks = [words[i:i+4] for i in range(0, len(words), 4)]
        sec_per_word = spoken_dur / len(words)
        t_pos = cur_t
        for chunk in chunks:
            cdur = len(chunk) * sec_per_word
            t0 = fmt_ass_time(t_pos)
            t1 = fmt_ass_time(t_pos + cdur)
            k_cs = max(12, int(round(sec_per_word * 100)))
            karaoke_text = " ".join(f"{{\\kf{k_cs}}}{w.upper()}" for w in chunk)
            lines.append(f"Dialogue: 0,{t0},{t1},Cap,,0,0,0,,{karaoke_text}\n")
            t_pos += cdur
        cur_t += seg_dur
    with open(out_ass, "w", encoding="utf-8") as f:
        f.writelines(lines)


def main():
    payload = json.loads(os.environ["PAYLOAD_JSON"])
    title = payload.get("title", "UPSC & Punjab PCS Prelims")
    theme_key = str(payload.get("theme", "")).lower()
    if theme_key not in THEMES:
        tl = title.lower()
        if any(k in tl for k in ("economy", "rbi", "fiscal", "slr", "crr", "fdi", "cpi", "budget")):
            theme_key = "economy"
        elif any(k in tl for k in ("treaty", "temple", "buddh", "rock edict", "ryotwari", "kuka", "sculpt")):
            theme_key = "history"
        elif any(k in tl for k in ("wetland", "river", "doab", "park", "nino", "dam", "indus")):
            theme_key = "geography"
        else:
            theme_key = "polity"
    theme_cfg = THEMES[theme_key]
    slides = payload.get("slides", [])[:5]
    narration = payload.get("narration", "Subscribe for daily UPSC and Punjab PCS Prelims tricks.")
    slide_narrations = payload.get("slide_narrations")

    n = len(slides)
    segments = split_narration_into_segments(narration, slide_narrations, n)
    seg_durations = build_synced_voiceover(segments, title)
    dur = get_duration("voice.wav")

    fade = 0.45
    used_urls = set()
    clip_paths = []
    # Calmer, smoother Ken Burns camera motion
    motions = [
        f"scale=1280:-1,zoompan=z='min(zoom+0.0009,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={{frames}}:s={W}x{H}:fps={FPS}",
        f"scale=1280:-1,zoompan=z='1.08':x='min(iw-iw/zoom,on*0.8)':y='ih/2-(ih/zoom/2)':d={{frames}}:s={W}x{H}:fps={FPS}",
        f"scale=1280:-1,zoompan=z='max(1.0,1.10-0.0009*on)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={{frames}}:s={W}x{H}:fps={FPS}",
        f"scale=1280:-1,zoompan=z='1.08':x='max(0,iw-iw/zoom-on*0.8)':y='ih/2-(ih/zoom/2)':d={{frames}}:s={W}x{H}:fps={FPS}",
    ]

    style = str(payload.get("style", "classic")).lower().strip()
    print(f"Rendering Short in style={style}")

    for i, s in enumerate(slides):
        clip_dur = seg_durations[i] + (fade if i < n - 1 else 0.0)
        media_type, media_path, layout = prepare_scene_media(i, title, s, theme_cfg, used_urls, style=style)
        clip = f"clip_{i}.mp4"
        frames = int(clip_dur * FPS) + 2

        if media_type == "video":
            bg_filter = (
                f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},eq=brightness=-0.10:contrast=1.10,fps={FPS}[bg]"
            )
            bg_inputs = ["-stream_loop", "-1", "-i", media_path]
        else:
            bg_filter = f"[0:v]{motions[i % len(motions)].format(frames=frames)}[bg]"
            bg_inputs = ["-loop", "1", "-i", media_path]

        if style == "2.5d":
            render_threejs_25d_clip(i, n, title, s, theme_cfg, media_path, clip_dur, clip)
        else:
            ov = f"ov_{i}.png"
            build_overlay_png(i, n, title, s, theme_cfg, layout, ov)
            subprocess.run([
                "ffmpeg", "-y", *bg_inputs, "-loop", "1", "-i", ov,
                "-filter_complex",
                f"{bg_filter};"
                f"[1:v]scale={W}:{H},format=rgba,fade=t=in:st=0:d=0.45:alpha=1[ov];"
                f"[bg][ov]overlay=0:'max(0,90*(1-min(t/0.50,1)))':shortest=1,format=yuv420p[v]",
                "-map", "[v]", "-t", f"{clip_dur:.2f}", "-r", str(FPS),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", clip
            ], check=True)
        clip_paths.append(clip)

    transitions = ["fade", "slideleft", "smoothleft", "wipeleft"]
    inputs = []
    for c in clip_paths:
        inputs.extend(["-i", c])

    filter_parts = []
    transition_times = []
    last_label = "[0:v]"
    offset = seg_durations[0]
    for i in range(1, n):
        transition_times.append(offset)
        out_label = f"[v{i}]" if i < n - 1 else "[vcat]"
        tr = transitions[(i - 1) % len(transitions)]
        filter_parts.append(f"{last_label}[{i}:v]xfade=transition={tr}:duration={fade}:offset={offset:.2f}{out_label}")
        last_label = out_label
        offset += seg_durations[i]

    build_synced_karaoke_ass(segments, seg_durations, "captions.ass")
    pcolor = theme_cfg["secondary"]
    filter_parts.append(
        f"{last_label}drawbox=x=0:y=0:w='iw*t/{dur:.2f}':h=10:color={pcolor}:t=fill[vprog];"
        f"[vprog]ass=captions.ass[vfinal]"
    )

    hack_time = transition_times[-1] + 0.15 if transition_times else dur * 0.75
    synthesize_audio_assets(dur, transition_times, hack_time)
    bgm_file = "bgm.mp3" if os.path.exists("bgm.mp3") else "bgm_auto.wav"

    audio_inputs = ["-i", "voice.wav", "-stream_loop", "-1", "-i", bgm_file, "-i", "sfx_auto.wav"]
    audio_filter = (
        f"[{n}:a]loudnorm[vo];"
        f"[{n+1}:a]volume=0.09[bgm];"
        f"[{n+2}:a]volume=0.55[sfx];"
        f"[vo][bgm][sfx]amix=inputs=3:duration=first[afinal]"
    )

    subprocess.run([
        "ffmpeg", "-y", *inputs, *audio_inputs,
        "-filter_complex",
        ";".join(filter_parts) + ";" + audio_filter,
        "-map", "[vfinal]", "-map", "[afinal]",
        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "daily_short.mp4"
    ], check=True)
    print(f"Cinematic V5 daily_short.mp4 rendered ({dur:.1f}s, theme={theme_key})")


if __name__ == "__main__":
    main()
