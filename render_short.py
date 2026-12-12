import hashlib
import html
import io
import json
import math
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
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.15)
    return img


def apply_cinematic_vignette(img, layout):
    """Keep top/middle showcase bright and readable; darken only where text sits."""
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(grad)
    if layout == "hook":
        for y in range(H):
            a = int(60 + 150 * (y / H) ** 1.4)
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, min(215, a)))
    elif layout in ("spotlight", "contrast"):
        for y in range(H):
            if y < int(H * 0.42):
                a = int(45 + 35 * (y / (H * 0.42)))
            else:
                t = (y - H * 0.42) / (H * 0.58)
                a = int(80 + 145 * t)
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, min(225, a)))
    else:
        for y in range(H):
            a = int(95 + 115 * abs(y - H * 0.45) / (H * 0.55))
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, min(215, a)))
    return Image.alpha_composite(img.convert("RGBA"), grad).convert("RGB")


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
                        print(f"Fetched Pexels HD video for '{query}'")
                        return True
    except Exception as e:
        print(f"Pexels video skip: {e}")
    return False


def fetch_wikimedia_photo(query, idx, used_urls, out_bg):
    if not query:
        return False
    headers = {"User-Agent": "UPSCPCSShortsBot/1.0 (educational-automation)"}
    search_variants = [query, query.split(" ")[0] + " India"]
    for q in search_variants:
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
            pages = list((r.json().get("query") or {}).get("pages", {}).values())
            for p in pages:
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
                    img = Image.open(io.BytesIO(ir.content)).convert("RGB")
                    used_urls.add(img_url)
                    return img
        except Exception as e:
            print(f"Wikimedia search warn ({q}): {e}")
    return None


def fetch_pollinations_art(prompt, seed, out_bg):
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
    c1, c2 = theme_cfg["primary"], theme_cfg["secondary"]
    ox = ((idx * 270) % 600) - 150
    oy = ((idx * 390) % 900) + 100
    draw.ellipse((ox, oy, ox + 900, oy + 900), fill=theme_cfg["bg1"])
    draw.ellipse((W - ox - 700, H - oy - 400, W - ox + 200, H - oy + 500), fill=c1)
    img = img.filter(ImageFilter.GaussianBlur(130))
    # Subtle architectural grid lines
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for gx in range(0, W, 90):
        od.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 14), width=1)
    for gy in range(0, H, 90):
        od.line([(0, gy), (W, gy)], fill=(255, 255, 255, 14), width=1)
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def prepare_scene_media(idx, title, slide, theme_cfg, used_urls):
    query = slide.get("visual_query") or f"{slide.get('heading', '')} {title.replace('#Shorts', '')}".strip()
    layout = slide.get("layout") or ["hook", "spotlight", "contrast", "hack"][idx % 4]
    out_mp4 = f"bg_vid_{idx}.mp4"
    out_bg = f"bg_{idx}.png"

    if fetch_pexels_video(query, out_mp4):
        return ("video", out_mp4, layout)

    img = fetch_wikimedia_photo(query, idx, used_urls, out_bg)
    if img:
        print(f"Slide {idx+1}: Wikimedia real photo for '{query}'")
    else:
        seed = int(hashlib.md5(f"{title}_{idx}".encode()).hexdigest()[:6], 16)
        ai_prompt = (
            f"cinematic editorial documentary photography of {query}, {title}, "
            "dramatic golden hour lighting, rich textures, architectural depth, no text, no watermark"
        )
        img = fetch_pollinations_art(ai_prompt, seed, out_bg)
        if img:
            print(f"Slide {idx+1}: AI editorial art for '{query}'")
        else:
            print(f"Slide {idx+1}: Procedural theme canvas")
            img = build_procedural_bg(theme_cfg, idx)

    img = apply_cinematic_vignette(smart_crop_9_16(img), layout)
    img.save(out_bg)
    return ("image", out_bg, layout)


def build_overlay_png(idx, total, title, hook, slide, theme_cfg, layout, out_png):
    chrome = find_chrome()
    accent = slide.get("accent") or theme_cfg["primary"]
    sec_accent = theme_cfg["secondary"]
    badge = html.escape(slide.get("badge", f"POINT {idx+1}").upper())
    heading = html.escape(slide.get("heading", ""))
    body = html.escape(slide.get("body", ""))
    title_clean = html.escape(title.replace("#Shorts", "").strip())
    hook_clean = html.escape(hook)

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
    <div class="footer">@UPSC_PCS_Auto &bull; Save &amp; Follow</div>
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


def generate_voiceover(text, title, out_wav):
    # Primary: Kokoro-82M Neural TTS (warm, expressive, human-like)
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
        # Alternate between top natural voices (warm storytelling vs crisp British narrator)
        h = int(hashlib.md5(title.encode()).hexdigest()[:2], 16)
        if h % 2 == 0:
            voice, lang = "af_heart", "en-us"
        else:
            voice, lang = "bm_george", "en-gb"
        samples, sample_rate = kokoro.create(text, voice=voice, speed=1.04, lang=lang)
        sf.write(out_wav, samples, sample_rate)
        if os.path.exists(out_wav) and os.path.getsize(out_wav) > 5000:
            print(f"Voiceover generated with Kokoro-82M ({voice})")
            return
    except Exception as e:
        print(f"Kokoro fallback to Piper: {e}")

    # Secondary: Piper neural voice
    try:
        model_url = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/alba/medium/en_GB-alba-medium.onnx"
        if not os.path.exists("voice_model.onnx"):
            with open("voice_model.onnx", "wb") as f:
                f.write(requests.get(model_url, timeout=30).content)
            with open("voice_model.onnx.json", "wb") as f:
                f.write(requests.get(model_url + ".json", timeout=15).content)
        subprocess.run(
            ["piper", "--model", "voice_model.onnx", "--output_file", out_wav],
            input=text.encode("utf-8"), check=True
        )
        if os.path.exists(out_wav) and os.path.getsize(out_wav) > 5000:
            print("Voiceover generated with Piper Alba")
            return
    except Exception as e:
        print(f"Piper fallback to gTTS: {e}")

    from gtts import gTTS
    gTTS(text=text, lang="en", tld="co.in", slow=False).save("voice_tmp.mp3")
    subprocess.run(["ffmpeg", "-y", "-i", "voice_tmp.mp3", out_wav], check=True)


def synthesize_ambient_bgm(duration_sec, out_wav):
    """Warm, subtle harmonic ambient pad so Shorts feel cinematic without any external file."""
    sr = 24000
    n_samples = int((duration_sec + 1.0) * sr)
    t = np.linspace(0, n_samples / sr, n_samples, dtype=np.float32)
    # Soft D-minor / F-major ambient chord progression
    pad = (
        0.35 * np.sin(2 * np.pi * 146.83 * t) +
        0.25 * np.sin(2 * np.pi * 220.00 * t) +
        0.20 * np.sin(2 * np.pi * 261.63 * t) +
        0.15 * np.sin(2 * np.pi * 329.63 * t)
    )
    lfo = 0.65 + 0.35 * np.sin(2 * np.pi * 0.22 * t)
    audio = (pad * lfo * 0.14)
    pcm = np.clip(audio * 32767, -32767, 32767).astype(np.int16)
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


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


def build_karaoke_ass(narration, total_dur, out_ass):
    words = re.findall(r"\S+", narration)
    chunks = [" ".join(words[i:i+3]) for i in range(0, len(words), 3)]
    if not chunks:
        chunks = ["UPSC & Punjab PCS Prelims"]
    sec_per_chunk = total_dur / len(chunks)

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Montserrat,62,&H0000E5FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,6,3,2,60,60,210,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for i, chunk in enumerate(chunks):
        t0 = fmt_ass_time(i * sec_per_chunk)
        t1 = fmt_ass_time((i + 1) * sec_per_chunk)
        lines.append(f"Dialogue: 0,{t0},{t1},Cap,,0,0,0,,{{\\fad(60,60)}}{chunk.upper()}\n")
    with open(out_ass, "w", encoding="utf-8") as f:
        f.writelines(lines)


def main():
    payload = json.loads(os.environ["PAYLOAD_JSON"])
    title = payload.get("title", "UPSC & Punjab PCS Prelims")
    hook = payload.get("hook", "High-Yield Prelims Trap!")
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

    generate_voiceover(narration, title, "voice.wav")
    dur = max(14.0, get_duration("voice.wav"))
    n = len(slides)
    fade = 0.40
    clip_dur = (dur + fade * (n - 1)) / n

    used_urls = set()
    clip_paths = []
    motions = [
        f"scale=1280:-1,zoompan=z='min(zoom+0.0014,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={{frames}}:s={W}x{H}:fps={FPS}",
        f"scale=1280:-1,zoompan=z='1.12':x='min(iw-iw/zoom,on*1.2)':y='ih/2-(ih/zoom/2)':d={{frames}}:s={W}x{H}:fps={FPS}",
        f"scale=1280:-1,zoompan=z='max(1.0,1.15-0.0014*on)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={{frames}}:s={W}x{H}:fps={FPS}",
        f"scale=1280:-1,zoompan=z='1.12':x='max(0,iw-iw/zoom-on*1.2)':y='ih/2-(ih/zoom/2)':d={{frames}}:s={W}x{H}:fps={FPS}",
    ]

    for i, s in enumerate(slides):
        media_type, media_path, layout = prepare_scene_media(i, title, s, theme_cfg, used_urls)
        ov = f"ov_{i}.png"
        clip = f"clip_{i}.mp4"
        build_overlay_png(i, n, title, hook, s, theme_cfg, layout, ov)
        frames = int(clip_dur * FPS) + 2

        if media_type == "video":
            bg_filter = (
                f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},eq=brightness=-0.12:contrast=1.10,fps={FPS}[bg]"
            )
            bg_inputs = ["-stream_loop", "-1", "-i", media_path]
        else:
            bg_filter = f"[0:v]{motions[i % len(motions)].format(frames=frames)}[bg]"
            bg_inputs = ["-loop", "1", "-i", media_path]

        subprocess.run([
            "ffmpeg", "-y", *bg_inputs, "-loop", "1", "-i", ov,
            "-filter_complex",
            f"{bg_filter};[1:v]scale={W}:{H}[ov];[bg][ov]overlay=0:0:shortest=1,format=yuv420p[v]",
            "-map", "[v]", "-t", f"{clip_dur:.2f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", clip
        ], check=True)
        clip_paths.append(clip)

    transitions = ["fade", "slideleft", "smoothleft", "wipeleft"]
    inputs = []
    for c in clip_paths:
        inputs.extend(["-i", c])

    filter_parts = []
    last_label = "[0:v]"
    offset = clip_dur - fade
    for i in range(1, n):
        out_label = f"[v{i}]" if i < n - 1 else "[vcat]"
        tr = transitions[(i - 1) % len(transitions)]
        filter_parts.append(f"{last_label}[{i}:v]xfade=transition={tr}:duration={fade}:offset={offset:.2f}{out_label}")
        last_label = out_label
        offset += clip_dur - fade

    # Animated top progress bar + karaoke captions
    build_karaoke_ass(narration, dur, "captions.ass")
    pcolor = theme_cfg["secondary"]
    filter_parts.append(
        f"{last_label}drawbox=x=0:y=0:w='iw*t/{dur:.2f}':h=10:color={pcolor}:t=fill[vprog];"
        f"[vprog]ass=captions.ass[vfinal]"
    )

    bgm_file = "bgm.mp3" if os.path.exists("bgm.mp3") else "bgm_auto.wav"
    if bgm_file == "bgm_auto.wav":
        synthesize_ambient_bgm(dur, bgm_file)
    audio_inputs = ["-i", "voice.wav", "-stream_loop", "-1", "-i", bgm_file]
    audio_filter = f"[{n}:a]loudnorm[vo];[{n+1}:a]volume=0.10[bgm];[vo][bgm]amix=inputs=2:duration=first[afinal]"

    subprocess.run([
        "ffmpeg", "-y", *inputs, *audio_inputs,
        "-filter_complex",
        ";".join(filter_parts) + ";" + audio_filter,
        "-map", "[vfinal]", "-map", "[afinal]",
        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "daily_short.mp4"
    ], check=True)
    print(f"Cinematic V3 daily_short.mp4 rendered ({dur:.1f}s, theme={theme_key})")


if __name__ == "__main__":
    main()
