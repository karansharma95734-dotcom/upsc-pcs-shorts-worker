import base64
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import wave
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

W, H = 1920, 1080
FPS = 30

THEMES = {
    "polity":    {"primary": "#EF4444", "secondary": "#F59E0B", "bg1": "#1E0B14", "bg2": "#0F172A"},
    "economy":   {"primary": "#10B981", "secondary": "#FBBF24", "bg1": "#06201A", "bg2": "#0F172A"},
    "history":   {"primary": "#F97316", "secondary": "#FACC15", "bg1": "#231208", "bg2": "#111827"},
    "geography": {"primary": "#06B6D4", "secondary": "#34D399", "bg1": "#082026", "bg2": "#0F172A"},
    "ca":        {"primary": "#3B82F6", "secondary": "#FACC15", "bg1": "#0B192E", "bg2": "#090D16"},
}


def find_chrome():
    for c in ("google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(c)
        if p:
            return p
    return None


def smart_crop_16_9(img, tw=W, th=H):
    iw, ih = img.size
    target_ratio = tw / th
    cur_ratio = iw / ih
    if cur_ratio > target_ratio:
        new_w = int(ih * target_ratio)
        left = (iw - new_w) // 2
        img = img.crop((left, 0, left + new_w, ih))
    else:
        new_h = int(iw / target_ratio)
        top = max(0, (ih - new_h) // 3)
        img = img.crop((0, top, iw, min(ih, top + new_h)))
    img = img.resize((tw, th), Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.16)
    return img


def apply_layout_vignette(img, layout):
    """Directional vignette: keep the open visual showcase bright and clear."""
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(grad)
    if layout == "intro":
        for y in range(H):
            a = int(45 + 165 * (y / H) ** 1.5)
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, min(215, a)))
    elif layout == "split_left":
        for x in range(W):
            a = int(195 - 155 * (x / W) ** 0.85)
            draw.line([(x, 0), (x, H)], fill=(6, 10, 20, max(30, min(205, a))))
    elif layout == "split_right":
        for x in range(W):
            a = int(40 + 160 * (x / W) ** 1.1)
            draw.line([(x, 0), (x, H)], fill=(6, 10, 20, max(30, min(205, a))))
    else:
        for y in range(H):
            a = int(120 + 95 * abs(y - H * 0.5) / (H * 0.5))
            draw.line([(0, y), (W, y)], fill=(6, 10, 20, min(215, a)))
    return Image.alpha_composite(img.convert("RGBA"), grad).convert("RGB")


def fetch_gemini_art_16_9(prompt):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent?key={api_key}"
        r = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": f"Generate a widescreen 16:9 landscape documentary image: {prompt}"}]}],
                "generationConfig": {"responseModalities": ["IMAGE"]},
            },
            timeout=40,
        )
        if r.status_code == 200:
            for cand in r.json().get("candidates", []):
                for part in cand.get("content", {}).get("parts", []):
                    b64 = (part.get("inlineData") or {}).get("data")
                    if b64:
                        return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    except Exception as e:
        print(f"Gemini 16:9 image skip: {e}")
    return None


def fetch_wikimedia_photo(query, used_urls):
    if not query:
        return None
    headers = {"User-Agent": "UPSCPCSLongBot/1.0 (educational-automation)"}
    for q in [query, query.split(" ")[0] + " India"]:
        try:
            r = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                headers=headers,
                params={
                    "action": "query", "generator": "search", "gsrnamespace": 6,
                    "gsrsearch": f"{q} filetype:bitmap", "gsrlimit": 12,
                    "prop": "imageinfo", "iiprop": "url|mime|dimensions", "iiurlwidth": 1600, "format": "json",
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
                if mime not in ("image/jpeg", "image/png", "image/webp") or w < 800 or h < 450:
                    continue
                ir = requests.get(img_url, headers=headers, timeout=20)
                if ir.status_code == 200 and len(ir.content) > 25000:
                    used_urls.add(img_url)
                    return Image.open(io.BytesIO(ir.content)).convert("RGB")
        except Exception as e:
            print(f"Wikimedia warn ({q}): {e}")
    return None


def build_procedural_bg_16_9(theme_cfg, idx):
    img = Image.new("RGB", (W, H), theme_cfg["bg2"])
    draw = ImageDraw.Draw(img)
    ox = ((idx * 340) % 900) - 100
    oy = ((idx * 230) % 500)
    draw.ellipse((ox, oy, ox + 1000, oy + 1000), fill=theme_cfg["bg1"])
    draw.ellipse((W - ox - 800, H - oy - 400, W - ox + 200, H - oy + 600), fill=theme_cfg["primary"])
    img = img.filter(ImageFilter.GaussianBlur(140))
    return img


def fetch_dual_chapter_bgs(idx, title, ch, theme_cfg, layout, used_urls):
    """Fetch 2 distinct visuals per chapter so the screen changes dynamically mid-chapter."""
    q1 = ch.get("visual_query") or f"{ch.get('heading', '')} {title}".strip()
    q2 = f"{ch.get('heading', '')} India documentary"
    bgs = []
    for sub_idx, q in enumerate([q1, q2]):
        out_bg = f"long_bg_{idx}_{sub_idx}.png"
        ai_prompt = (
            f"Ultra-detailed 16:9 widescreen documentary photography/illustration of {q}, "
            f"context: {title}, dramatic cinematic lighting, editorial style, strictly no text, no watermark"
        )
        img = fetch_gemini_art_16_9(ai_prompt) if sub_idx == 0 else None
        if not img:
            img = fetch_wikimedia_photo(q, used_urls)
        if not img and sub_idx == 1:
            img = fetch_gemini_art_16_9(ai_prompt)
        if not img:
            img = build_procedural_bg_16_9(theme_cfg, idx * 2 + sub_idx)
        img = apply_layout_vignette(smart_crop_16_9(img), layout)
        img.save(out_bg)
        bgs.append(out_bg)
    return bgs


def build_chapter_overlay(idx, total, title, ch, theme_cfg, layout, out_png):
    chrome = find_chrome()
    accent = ch.get("accent") or theme_cfg["primary"]
    sec = theme_cfg["secondary"]
    badge = html.escape(ch.get("badge", f"CHAPTER {idx+1}").upper())
    heading = html.escape(ch.get("heading", ""))
    points = ch.get("points") or [ch.get("body", "")]
    pts_html = "".join(f'<li>{html.escape(str(p))}</li>' for p in points[:4])
    title_clean = html.escape(title)

    if layout == "intro":
        body_html = f"""
        <div class="intro-stage">
          <div class="badge" style="background:{accent};">{badge}</div>
          <div class="intro-title">{heading}</div>
          <div class="intro-sub">{html.escape(str(points[0]) if points else title)}</div>
        </div>"""
    elif layout == "split_left":
        body_html = f"""
        <div class="split-panel left-panel" style="border-left:10px solid {accent};">
          <div class="badge" style="background:{accent};">{badge}</div>
          <div class="heading">{heading}</div>
          <ul>{pts_html}</ul>
        </div>"""
    elif layout == "split_right":
        body_html = f"""
        <div class="split-panel right-panel" style="border-right:10px solid {sec};">
          <div class="badge" style="background:{sec};">{badge}</div>
          <div class="heading">{heading}</div>
          <ul>{pts_html}</ul>
        </div>"""
    else:
        body_html = f"""
        <div class="recap-panel" style="border:3px solid {sec};box-shadow:0 0 50px {sec}44;">
          <div class="badge" style="background:{sec};">★ {badge}</div>
          <div class="heading">{heading}</div>
          <ul>{pts_html}</ul>
        </div>"""

    page_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@700;800;900&family=Inter:wght@500;600;700&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {W}px; height: {H}px; background: transparent !important;
    font-family: 'Inter', 'Liberation Sans', sans-serif; color: #fff; overflow: hidden;
  }}
  .wrap {{
    width: 100%; height: 100%; padding: 54px 78px 104px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .top {{ display: flex; justify-content: space-between; align-items: center; }}
  .brand {{
    background: rgba(15, 23, 42, 0.84); border: 1.5px solid {sec}; color: {sec};
    font-family: 'Montserrat', sans-serif; font-weight: 800; font-size: 20px;
    letter-spacing: 2px; padding: 10px 24px; border-radius: 999px;
  }}
  .chap-num {{
    font-family: 'Montserrat', sans-serif; font-weight: 800; font-size: 22px; color: #CBD5E1;
    background: rgba(15,23,42,0.78); padding: 10px 22px; border-radius: 999px;
  }}
  .intro-stage {{ margin-top: auto; margin-bottom: 40px; max-width: 1320px; }}
  .intro-title {{
    font-family: 'Montserrat', sans-serif; font-weight: 900; font-size: 72px;
    line-height: 1.08; color: #FFFFFF; text-shadow: 0 8px 30px rgba(0,0,0,0.95); margin-bottom: 22px;
  }}
  .intro-sub {{
    font-size: 34px; font-weight: 600; color: #E2E8F0;
    background: rgba(10, 15, 28, 0.80); padding: 20px 30px; border-radius: 16px;
    border-left: 8px solid {sec}; display: inline-block;
  }}
  .split-panel {{
    width: 960px; background: rgba(10, 15, 28, 0.88);
    border-radius: 24px; padding: 40px 48px; box-shadow: 0 24px 60px rgba(0,0,0,0.75);
  }}
  .left-panel {{ align-self: flex-start; }}
  .right-panel {{ align-self: flex-end; }}
  .recap-panel {{
    width: 1280px; align-self: center; background: rgba(10, 18, 28, 0.90);
    border-radius: 28px; padding: 42px 52px;
  }}
  .badge {{
    display: inline-block; color: #090D16; font-family: 'Montserrat', sans-serif;
    font-weight: 900; font-size: 22px; letter-spacing: 1.5px;
    padding: 8px 22px; border-radius: 10px; margin-bottom: 18px;
  }}
  .heading {{
    font-family: 'Montserrat', sans-serif; font-weight: 900; font-size: 46px;
    line-height: 1.15; color: #FFFFFF; margin-bottom: 22px;
  }}
  ul {{ list-style: none; display: flex; flex-direction: column; gap: 16px; }}
  li {{
    font-size: 30px; line-height: 1.35; font-weight: 600; color: #E2E8F0;
    padding-left: 32px; position: relative;
  }}
  li::before {{ content: "▸"; position: absolute; left: 0; color: {sec}; font-size: 30px; }}
  .footer {{
    display: flex; justify-content: space-between; align-items: center;
    font-family: 'Montserrat', sans-serif; font-weight: 700; font-size: 20px; color: #CBD5E1;
  }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <span class="brand">UPSC &amp; STATE PCS DEEP DIVE</span>
      <span class="chap-num">CHAPTER {idx+1} OF {total}</span>
    </div>
    {body_html}
    <div class="footer">
      <span>{title_clean}</span>
      <span>📲 Free PDFs: t.me/UPSC_PCS_Auto</span>
    </div>
  </div>
</body>
</html>"""
    html_path = f"long_ov_{idx}.html"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(page_html)
    subprocess.run([
        chrome, "--headless", "--no-sandbox", "--disable-gpu",
        "--default-background-color=00000000", "--virtual-time-budget=2000",
        f"--window-size={W},{H}", f"--screenshot={out_png}",
        f"file://{os.path.abspath(html_path)}"
    ], check=True)


def build_thumbnail(title, hook, theme_cfg, bg_path, out_jpg="thumbnail.jpg"):
    chrome = find_chrome()
    bg = smart_crop_16_9(Image.open(bg_path).convert("RGB"), 1280, 720)
    bg.save("thumb_bg.png")
    sec = theme_cfg["secondary"]
    prim = theme_cfg["primary"]
    t_html = html.escape(title[:58])
    h_html = html.escape(hook[:64])
    page_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1280px; height: 720px; overflow: hidden;
    background: linear-gradient(90deg, rgba(6,10,20,0.95) 0%, rgba(6,10,20,0.74) 56%, rgba(6,10,20,0.22) 100%), url('file://{os.path.abspath("thumb_bg.png")}') center/cover no-repeat;
    font-family: 'Montserrat', sans-serif; color: #fff;
    padding: 58px 64px; display: flex; flex-direction: column; justify-content: space-between;
  }}
  .pill {{
    display: inline-block; background: {prim}; color: #fff; font-weight: 900;
    font-size: 26px; letter-spacing: 2px; padding: 12px 28px; border-radius: 12px;
  }}
  .main {{ max-width: 820px; }}
  .title {{ font-size: 66px; font-weight: 900; line-height: 1.08; color: #FFFFFF; text-shadow: 0 8px 28px rgba(0,0,0,0.9); margin-bottom: 22px; }}
  .hook {{ font-size: 34px; font-weight: 800; color: {sec}; background: rgba(15,23,42,0.86); display: inline-block; padding: 14px 26px; border-radius: 14px; border-left: 8px solid {sec}; }}
  .foot {{ font-size: 24px; font-weight: 800; color: #CBD5E1; }}
</style>
</head>
<body>
  <div><span class="pill">UPSC &amp; STATE PCS PRELIMS</span></div>
  <div class="main">
    <div class="title">{t_html}</div>
    <div class="hook">{h_html}</div>
  </div>
  <div class="foot">@UPSC_PCS_Auto &bull; Full Concept + PYQs</div>
</body>
</html>"""
    with open("thumb.html", "w", encoding="utf-8") as f:
        f.write(page_html)
    subprocess.run([
        chrome, "--headless", "--no-sandbox", "--disable-gpu",
        "--virtual-time-budget=2000", "--window-size=1280,720",
        "--screenshot=thumb_raw.png", f"file://{os.path.abspath('thumb.html')}"
    ], check=True)
    Image.open("thumb_raw.png").convert("RGB").save(out_jpg, quality=92)
    print("Generated 1280x720 thumbnail.jpg")


def _gemini_tts_chunk(text, voice_name, api_key, out_wav):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent?key={api_key}"
    directed_prompt = (
        "Read aloud as a warm, calm, articulate human UPSC & PCS educator speaking at a natural, "
        "unhurried documentary pace with clear pauses between points:\n\n" + text
    )
    r = requests.post(
        url,
        json={
            "contents": [{"parts": [{"text": directed_prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "temperature": 0.7,
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
            },
        },
        timeout=55,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Gemini TTS {r.status_code}: {r.text[:200]}")
    for cand in r.json().get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            b64 = (part.get("inlineData") or {}).get("data")
            if b64:
                with wave.open(out_wav, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(24000)
                    wf.writeframes(base64.b64decode(b64))
                return True
    raise RuntimeError("Gemini TTS returned no audio")


def generate_chapter_voice(text, title, idx, out_wav):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            h = int(hashlib.md5(title.encode()).hexdigest()[:2], 16)
            voice_name = "Charon" if h % 2 == 0 else "Aoede"
            _gemini_tts_chunk(text, voice_name, api_key, out_wav)
            if os.path.exists(out_wav) and os.path.getsize(out_wav) > 5000:
                print(f"Chapter {idx+1}: Gemini TTS ({voice_name})")
                return
        except Exception as e:
            print(f"Chapter {idx+1} Gemini TTS fallback: {e}")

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
        samples, sr = kokoro.create(text, voice="bm_george", speed=0.90, lang="en-gb")
        sf.write(out_wav, samples, sr)
        return
    except Exception as e:
        print(f"Kokoro fallback to gTTS: {e}")

    from gtts import gTTS
    gTTS(text=text, lang="en", tld="co.in", slow=False).save(f"long_v_{idx}.mp3")
    subprocess.run(["ffmpeg", "-y", "-i", f"long_v_{idx}.mp3", out_wav], check=True)


def synthesize_long_sfx(duration_sec, transition_times):
    sr = 24000
    n_samples = int((duration_sec + 1.0) * sr)
    sfx = np.zeros(n_samples, dtype=np.float32)
    rng = np.random.default_rng(7)
    whoosh_len = int(0.36 * sr)
    wt = np.linspace(0, 1, whoosh_len, dtype=np.float32)
    whoosh_env = np.sin(np.pi * wt) ** 2
    kernel = np.ones(20, dtype=np.float32) / 20.0
    whoosh = np.convolve(rng.normal(0, 1, whoosh_len).astype(np.float32), kernel, mode="same") * whoosh_env * 0.34

    ding_len = int(0.7 * sr)
    dt = np.linspace(0, 0.7, ding_len, dtype=np.float32)
    ding = (np.sin(2 * np.pi * 660 * dt) + 0.4 * np.sin(2 * np.pi * 990 * dt)) * np.exp(-5.5 * dt) * 0.14

    for ts in transition_times:
        idx = int(max(0, ts - 0.15) * sr)
        end = min(n_samples, idx + whoosh_len)
        sfx[idx:end] += whoosh[:end - idx]
        d_end = min(n_samples, idx + ding_len)
        sfx[idx:d_end] += ding[:d_end - idx]

    pcm = np.clip(sfx * 32767, -32767, 32767).astype(np.int16)
    with wave.open("long_sfx.wav", "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def get_duration(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ]).decode().strip())


def fmt_ts(sec):
    return f"{int(sec // 60):02d}:{int(sec % 60):02d}"


def fmt_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_long_subtitles_ass(chapters, seg_durations, out_ass):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Montserrat,40,&H00FFFFFF,&H0000D7FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,3,2,2,120,120,46,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    cur_t = 0.0
    for ch, sd in zip(chapters, seg_durations):
        words = re.findall(r"\S+", ch.get("narration", ""))
        if not words:
            cur_t += sd
            continue
        spoken = max(1.0, sd - 0.45)
        chunks = [" ".join(words[i:i+9]) for i in range(0, len(words), 9)]
        sec_per_word = spoken / len(words)
        t_pos = cur_t
        for chunk in chunks:
            cdur = len(chunk.split()) * sec_per_word
            lines.append(f"Dialogue: 0,{fmt_ass_time(t_pos)},{fmt_ass_time(t_pos + cdur)},Sub,,0,0,0,,{chunk}\n")
            t_pos += cdur
        cur_t += sd
    with open(out_ass, "w", encoding="utf-8") as f:
        f.writelines(lines)


def main():
    payload = json.loads(os.environ["PAYLOAD_JSON"])
    title = payload.get("title", "UPSC & State PCS Deep Dive")
    hook = payload.get("hook", "Complete Prelims Breakdown")
    theme_key = str(payload.get("theme", "polity")).lower()
    if theme_key not in THEMES:
        theme_key = "polity"
    theme_cfg = THEMES[theme_key]
    chapters = payload.get("chapters", [])[:8]
    if not chapters:
        raise RuntimeError("No chapters provided in PAYLOAD_JSON")

    seg_durations = []
    padded_wavs = []
    chapter_timestamps = []
    cur_t = 0.0
    for i, ch in enumerate(chapters):
        chapter_timestamps.append(f"{fmt_ts(cur_t)} {ch.get('heading', f'Chapter {i+1}')}")
        raw_wav = f"long_raw_{i}.wav"
        pad_wav = f"long_pad_{i}.wav"
        generate_chapter_voice(ch.get("narration", ch.get("heading", "")), title, i, raw_wav)
        pad_sec = 0.8 if i == len(chapters) - 1 else 0.45
        subprocess.run([
            "ffmpeg", "-y", "-i", raw_wav,
            "-af", f"aresample=24000,apad=pad_dur={pad_sec}",
            "-ar", "24000", "-ac", "1", pad_wav
        ], check=True)
        d = max(5.0, get_duration(pad_wav))
        seg_durations.append(d)
        padded_wavs.append(pad_wav)
        cur_t += d

    with open("long_voice_concat.txt", "w", encoding="utf-8") as f:
        for pw in padded_wavs:
            f.write(f"file '{os.path.abspath(pw)}'\n")
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "long_voice_concat.txt",
        "-c:a", "pcm_s16le", "long_voice.wav"
    ], check=True)
    dur = get_duration("long_voice.wav")

    fade = 0.50
    used_urls = set()
    clip_paths = []
    first_bg = None
    n = len(chapters)

    for i, ch in enumerate(chapters):
        layout = "intro" if i == 0 else ("recap" if i == n - 1 else ("split_left" if i % 2 == 1 else "split_right"))
        clip_dur = seg_durations[i] + (fade if i < n - 1 else 0.0)
        half = clip_dur / 2.0
        bgs = fetch_dual_chapter_bgs(i, title, ch, theme_cfg, layout, used_urls)
        if i == 0:
            first_bg = bgs[0]
        ov = f"long_ov_{i}.png"
        clip = f"long_clip_{i}.mp4"
        build_chapter_overlay(i, n, title, ch, theme_cfg, layout, ov)

        f1 = int((half + 0.5) * FPS) + 2
        f2 = int((half + 0.5) * FPS) + 2
        # 2 alternating sub-scenes per chapter cross-faded mid-chapter + animated editorial panel slide-in
        subprocess.run([
            "ffmpeg", "-y", "-loop", "1", "-i", bgs[0], "-loop", "1", "-i", bgs[1], "-loop", "1", "-i", ov,
            "-filter_complex",
            f"[0:v]scale=2160:-1,zoompan=z='min(zoom+0.0005,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={f1}:s={W}x{H}:fps={FPS}[b1];"
            f"[1:v]scale=2160:-1,zoompan=z='1.06':x='min(iw-iw/zoom,on*0.6)':y='ih/2-(ih/zoom/2)':d={f2}:s={W}x{H}:fps={FPS}[b2];"
            f"[b1][b2]xfade=transition=fade:duration=0.8:offset={max(1.0, half-0.4):.2f}[bg];"
            f"[2:v]scale={W}:{H},format=rgba,fade=t=in:st=0:d=0.45:alpha=1[ov];"
            f"[bg][ov]overlay=0:'max(0,55*(1-min(t/0.50,1)))':shortest=1,format=yuv420p[v]",
            "-map", "[v]", "-t", f"{clip_dur:.2f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", clip
        ], check=True)
        clip_paths.append(clip)

    build_thumbnail(title, hook, theme_cfg, first_bg, "thumbnail.jpg")
    with open("chapters_meta.json", "w", encoding="utf-8") as f:
        json.dump({"chapters_text": "\n".join(chapter_timestamps)}, f)

    inputs = []
    for c in clip_paths:
        inputs.extend(["-i", c])

    filter_parts = []
    transition_times = []
    last_label = "[0:v]"
    offset = seg_durations[0]
    transitions = ["fade", "smoothleft", "wipeleft", "fade"]
    for i in range(1, n):
        transition_times.append(offset)
        out_label = f"[v{i}]" if i < n - 1 else "[vcat]"
        tr = transitions[(i - 1) % len(transitions)]
        filter_parts.append(f"{last_label}[{i}:v]xfade=transition={tr}:duration={fade}:offset={offset:.2f}{out_label}")
        last_label = out_label
        offset += seg_durations[i]

    build_long_subtitles_ass(chapters, seg_durations, "long_subs.ass")
    pcolor = theme_cfg["secondary"]
    filter_parts.append(
        f"{last_label}drawbox=x=0:y=0:w='iw*t/{dur:.2f}':h=8:color={pcolor}:t=fill[vprog];"
        f"[vprog]ass=long_subs.ass[vfinal]"
    )

    synthesize_long_sfx(dur, transition_times)
    if os.path.exists("bgm.mp3"):
        audio_inputs = ["-i", "long_voice.wav", "-stream_loop", "-1", "-i", "bgm.mp3", "-i", "long_sfx.wav"]
        audio_filter = f"[{n}:a]loudnorm[vo];[{n+1}:a]volume=0.08[bgm];[{n+2}:a]volume=0.50[sfx];[vo][bgm][sfx]amix=inputs=3:duration=first[afinal]"
    else:
        audio_inputs = ["-i", "long_voice.wav", "-i", "long_sfx.wav"]
        audio_filter = f"[{n}:a]loudnorm[vo];[{n+1}:a]volume=0.50[sfx];[vo][sfx]amix=inputs=2:duration=first[afinal]"

    subprocess.run([
        "ffmpeg", "-y", *inputs, *audio_inputs,
        "-filter_complex", ";".join(filter_parts) + ";" + audio_filter,
        "-map", "[vfinal]", "-map", "[afinal]",
        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "21",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "daily_long.mp4"
    ], check=True)
    print(f"Pro Documentary 16:9 daily_long.mp4 rendered ({dur:.1f}s)")


if __name__ == "__main__":
    main()
