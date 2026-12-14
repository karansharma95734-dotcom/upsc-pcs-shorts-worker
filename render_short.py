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


def _render_html_png(chrome, html_str, html_path, out_png):
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_str)
    subprocess.run([
        chrome, "--headless", "--no-sandbox", "--disable-gpu",
        "--default-background-color=00000000",
        "--virtual-time-budget=2000",
        f"--window-size={W},{H}",
        f"--screenshot={out_png}",
        f"file://{os.path.abspath(html_path)}"
    ], check=True)


def build_25d_layers(idx, total, title, slide, theme_cfg, layout, stage_png, hud_png):
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Chrome/Chromium not found for 2.5D rendering")

    accent = slide.get("accent") or theme_cfg["primary"]
    sec_accent = theme_cfg["secondary"]
    badge = html.escape(slide.get("badge", f"VISUAL {idx+1}").upper())
    heading = html.escape(slide.get("heading", ""))
    body = html.escape(slide.get("body", ""))
    title_clean = html.escape(title.replace("#Shorts", "").strip())
    vtype = str(slide.get("visual_type", "")).lower().strip()
    vitems = slide.get("visual_items") or []

    tilt_y = "-4deg" if idx % 2 == 0 else "4deg"
    tilt_x = "5deg"

    if vtype == "compare" and len(vitems) >= 2:
        left = vitems[0] if isinstance(vitems[0], dict) else {"label": "A", "detail": str(vitems[0])}
        right = vitems[1] if isinstance(vitems[1], dict) else {"label": "B", "detail": str(vitems[1])}
        visual_inner = f"""
        <div class="d25-compare">
          <div class="d25-col" style="border-top:8px solid {accent};transform:rotateY(6deg) translateZ(18px);">
            <div class="d25-pill" style="background:{accent};">{html.escape(str(left.get('label', 'A')))}</div>
            <div class="d25-col-txt">{html.escape(str(left.get('detail', '')))}</div>
          </div>
          <div class="d25-vs">VS</div>
          <div class="d25-col" style="border-top:8px solid {sec_accent};transform:rotateY(-6deg) translateZ(18px);">
            <div class="d25-pill" style="background:{sec_accent};">{html.escape(str(right.get('label', 'B')))}</div>
            <div class="d25-col-txt">{html.escape(str(right.get('detail', '')))}</div>
          </div>
        </div>"""
    elif vtype in ("flow", "timeline") and len(vitems) >= 2:
        nodes_html = []
        for n_i, it in enumerate(vitems[:3]):
            lbl = html.escape(str(it.get("label", f"STEP {n_i+1}") if isinstance(it, dict) else f"STEP {n_i+1}"))
            det = html.escape(str(it.get("detail", "") if isinstance(it, dict) else it))
            arrow = '<div class="d25-arrow">&#9660;</div>' if n_i < min(len(vitems), 3) - 1 else ''
            nodes_html.append(
                f'<div class="d25-node" style="border-left:8px solid {accent if n_i % 2 == 0 else sec_accent};">'
                f'<span class="d25-node-lbl" style="color:{sec_accent};">{lbl}</span>'
                f'<span class="d25-node-det">{det}</span></div>{arrow}'
            )
        visual_inner = f'<div class="d25-flow">{"".join(nodes_html)}</div>'
    else:
        visual_inner = f'<div class="d25-body">{body}</div>'

    stage_html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@700;800;900&family=Inter:wght@600;700&display=swap" rel="stylesheet">
    <style>
      * {{ box-sizing: border-box; margin: 0; padding: 0; }}
      html, body {{ width:{W}px; height:{H}px; background:transparent !important; font-family:'Inter',sans-serif; color:#fff; overflow:hidden; }}
      .stage-wrap {{
        width:100%; height:100%; padding:360px 64px 290px;
        display:flex; align-items:center; justify-content:center;
        perspective:1200px;
      }}
      .d25-card {{
        width:100%;
        background:linear-gradient(155deg, rgba(15,23,42,0.92), rgba(9,14,28,0.86));
        border:2px solid rgba(255,255,255,0.22);
        border-bottom:14px solid {accent};
        border-radius:34px;
        padding:38px 38px 42px;
        transform:rotateX({tilt_x}) rotateY({tilt_y});
        box-shadow:0 38px 80px rgba(0,0,0,0.78), 0 0 42px {accent}44;
      }}
      .d25-top {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:20px; }}
      .d25-badge {{ background:{accent}; color:#090D16; font-family:'Montserrat',sans-serif; font-weight:900; font-size:24px; padding:10px 22px; border-radius:12px; letter-spacing:1.5px; }}
      .d25-step {{ font-family:'Montserrat',sans-serif; font-weight:800; font-size:24px; color:#94A3B8; }}
      .d25-head {{ font-family:'Montserrat',sans-serif; font-weight:900; font-size:46px; line-height:1.15; color:#FFF; margin-bottom:22px; text-shadow:0 4px 18px rgba(0,0,0,0.65); }}
      .d25-body {{ font-size:36px; line-height:1.38; color:#E2E8F0; font-weight:600; }}
      .d25-compare {{ display:flex; align-items:stretch; gap:18px; perspective:900px; }}
      .d25-col {{ flex:1; background:rgba(30,41,59,0.88); border-radius:22px; padding:24px 20px; box-shadow:0 18px 36px rgba(0,0,0,0.55); }}
      .d25-pill {{ display:inline-block; color:#090D16; font-family:'Montserrat',sans-serif; font-weight:900; font-size:22px; padding:8px 16px; border-radius:10px; margin-bottom:14px; }}
      .d25-col-txt {{ font-size:30px; line-height:1.32; color:#F1F5F9; font-weight:600; }}
      .d25-vs {{ align-self:center; background:{sec_accent}; color:#090D16; font-family:'Montserrat',sans-serif; font-weight:900; font-size:24px; padding:12px 14px; border-radius:999px; box-shadow:0 0 24px {sec_accent}88; }}
      .d25-flow {{ display:flex; flex-direction:column; gap:10px; }}
      .d25-node {{ background:rgba(30,41,59,0.9); border-radius:18px; padding:18px 22px; box-shadow:0 12px 26px rgba(0,0,0,0.45); }}
      .d25-node-lbl {{ display:block; font-family:'Montserrat',sans-serif; font-weight:900; font-size:22px; letter-spacing:1px; margin-bottom:6px; }}
      .d25-node-det {{ display:block; font-size:30px; line-height:1.3; color:#F8FAFC; font-weight:600; }}
      .d25-arrow {{ text-align:center; font-size:24px; color:{sec_accent}; line-height:1; }}
    </style></head><body>
      <div class="stage-wrap">
        <div class="d25-card">
          <div class="d25-top">
            <span class="d25-badge">&#10022; {badge}</span>
            <span class="d25-step">{idx+1} / {total}</span>
          </div>
          <div class="d25-head">{heading}</div>
          {visual_inner}
        </div>
      </div>
    </body></html>"""

    dots = "".join(
        f'<span class="dot {"active" if d == idx else ""}" style="{"background:"+accent+";box-shadow:0 0 14px "+accent if d==idx else ""}"></span>'
        for d in range(total)
    )
    hud_html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
    <link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@700;800;900&display=swap" rel="stylesheet">
    <style>
      * {{ box-sizing: border-box; margin: 0; padding: 0; }}
      html, body {{ width:{W}px; height:{H}px; background:transparent !important; font-family:'Montserrat',sans-serif; color:#fff; overflow:hidden; }}
      .hud {{ width:100%; height:100%; padding:84px 56px 110px; display:flex; flex-direction:column; justify-content:space-between; align-items:center; }}
      .top {{ display:flex; flex-direction:column; align-items:center; gap:14px; }}
      .pill {{ background:rgba(15,23,42,0.84); border:2px solid {sec_accent}; color:{sec_accent}; font-weight:900; font-size:21px; letter-spacing:2px; padding:10px 24px; border-radius:999px; }}
      .title {{ text-align:center; font-weight:900; font-size:44px; line-height:1.15; text-shadow:0 6px 26px rgba(0,0,0,0.92); }}
      .bot {{ display:flex; flex-direction:column; align-items:center; gap:16px; }}
      .dots {{ display:flex; gap:14px; }}
      .dot {{ width:14px; height:14px; border-radius:50%; background:rgba(255,255,255,0.28); }}
      .dot.active {{ width:42px; border-radius:99px; }}
      .footer {{ font-weight:700; font-size:22px; color:#E2E8F0; background:rgba(15,23,42,0.82); border:1px solid rgba(255,255,255,0.24); padding:10px 24px; border-radius:999px; }}
    </style></head><body>
      <div class="hud">
        <div class="top">
          <span class="pill">2.5D VISUAL SERIES &bull; UPSC &amp; PCS</span>
          <div class="title">{title_clean}</div>
        </div>
        <div class="bot">
          <div class="dots">{dots}</div>
          <div class="footer">📲 t.me/UPSC_PCS_Auto &bull; Daily PDFs &amp; PYQs</div>
        </div>
      </div>
    </body></html>"""

    _render_html_png(chrome, stage_html, f"stage_{idx}.html", stage_png)
    _render_html_png(chrome, hud_html, f"hud_{idx}.html", hud_png)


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
            stage_png = f"stage_{i}.png"
            hud_png = f"hud_{i}.png"
            build_25d_layers(i, n, title, s, theme_cfg, layout, stage_png, hud_png)
            # 3-plane 2.5D parallax: drifting background + floating 2.5D visual stage + anchored foreground HUD
            subprocess.run([
                "ffmpeg", "-y", *bg_inputs, "-loop", "1", "-i", stage_png, "-loop", "1", "-i", hud_png,
                "-filter_complex",
                f"{bg_filter};"
                f"[1:v]scale={W}:{H},format=rgba,fade=t=in:st=0:d=0.40:alpha=1[st];"
                f"[2:v]scale={W}:{H},format=rgba[hud];"
                f"[bg][st]overlay='16*sin(t*1.2)':'max(0,110*(1-min(t/0.45,1)))+12*cos(t*1.5)':shortest=1[mid];"
                f"[mid][hud]overlay=0:0:shortest=1,format=yuv420p[v]",
                "-map", "[v]", "-t", f"{clip_dur:.2f}", "-r", str(FPS),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", clip
            ], check=True)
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
