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
    img = ImageEnhance.Color(img).enhance(1.15)
    return img


def apply_widescreen_vignette(img):
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(grad)
    # Darken left side & bottom slightly for crisp readable widescreen typography, keep right side bright
    for x in range(W):
        a = int(175 - 105 * (x / W) ** 0.9)
        draw.line([(x, 0), (x, H)], fill=(6, 10, 20, max(55, min(195, a))))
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
                    "gsrsearch": f"{q} filetype:bitmap", "gsrlimit": 10,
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


def prepare_chapter_bg(idx, title, ch, theme_cfg, used_urls):
    query = ch.get("visual_query") or f"{ch.get('heading', '')} {title}".strip()
    out_bg = f"long_bg_{idx}.png"
    ai_prompt = (
        f"Ultra-detailed 16:9 widescreen documentary photography/illustration of {query}, "
        f"context: {title}, dramatic cinematic lighting, editorial style, strictly no text, no watermark"
    )
    img = fetch_gemini_art_16_9(ai_prompt)
    if not img:
        img = fetch_wikimedia_photo(query, used_urls)
    if not img:
        img = build_procedural_bg_16_9(theme_cfg, idx)
    img = apply_widescreen_vignette(smart_crop_16_9(img))
    img.save(out_bg)
    return out_bg


def build_chapter_overlay(idx, total, title, ch, theme_cfg, out_png):
    chrome = find_chrome()
    accent = ch.get("accent") or theme_cfg["primary"]
    sec = theme_cfg["secondary"]
    badge = html.escape(ch.get("badge", f"CHAPTER {idx+1}").upper())
    heading = html.escape(ch.get("heading", ""))
    points = ch.get("points") or [ch.get("body", "")]
    pts_html = "".join(f'<li>{html.escape(str(p))}</li>' for p in points[:4])
    title_clean = html.escape(title)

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
    width: 100%; height: 100%; padding: 64px 86px 110px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .top {{ display: flex; justify-content: space-between; align-items: center; }}
  .brand {{
    background: rgba(15, 23, 42, 0.84); border: 1.5px solid {sec}; color: {sec};
    font-family: 'Montserrat', sans-serif; font-weight: 800; font-size: 20px;
    letter-spacing: 2px; padding: 10px 24px; border-radius: 999px;
  }}
  .chap-num {{
    font-family: 'Montserrat', sans-serif; font-weight: 800; font-size: 24px; color: #CBD5E1;
    background: rgba(15,23,42,0.75); padding: 10px 22px; border-radius: 999px;
  }}
  .panel {{
    max-width: 1120px; background: rgba(10, 15, 28, 0.84);
    border-left: 10px solid {accent}; border-radius: 24px;
    padding: 44px 52px; box-shadow: 0 24px 60px rgba(0,0,0,0.72);
  }}
  .badge {{
    display: inline-block; background: {accent}; color: #090D16;
    font-family: 'Montserrat', sans-serif; font-weight: 900; font-size: 22px;
    letter-spacing: 1.5px; padding: 8px 22px; border-radius: 10px; margin-bottom: 18px;
  }}
  .heading {{
    font-family: 'Montserrat', sans-serif; font-weight: 900; font-size: 52px;
    line-height: 1.15; color: #FFFFFF; margin-bottom: 24px;
  }}
  ul {{ list-style: none; display: flex; flex-direction: column; gap: 16px; }}
  li {{
    font-size: 32px; line-height: 1.35; font-weight: 600; color: #E2E8F0;
    padding-left: 34px; position: relative;
  }}
  li::before {{
    content: "▸"; position: absolute; left: 0; color: {sec}; font-size: 32px;
  }}
  .footer {{
    display: flex; justify-content: space-between; align-items: center;
    font-family: 'Montserrat', sans-serif; font-weight: 700; font-size: 22px; color: #CBD5E1;
  }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <span class="brand">UPSC &amp; STATE PCS DEEP DIVE</span>
      <span class="chap-num">CHAPTER {idx+1} OF {total}</span>
    </div>
    <div class="panel">
      <div class="badge">{badge}</div>
      <div class="heading">{heading}</div>
      <ul>{pts_html}</ul>
    </div>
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
    background: linear-gradient(90deg, rgba(6,10,20,0.94) 0%, rgba(6,10,20,0.72) 58%, rgba(6,10,20,0.28) 100%), url('file://{os.path.abspath("thumb_bg.png")}') center/cover no-repeat;
    font-family: 'Montserrat', sans-serif; color: #fff;
    padding: 58px 64px; display: flex; flex-direction: column; justify-content: space-between;
  }}
  .pill {{
    display: inline-block; background: {prim}; color: #fff; font-weight: 900;
    font-size: 26px; letter-spacing: 2px; padding: 12px 28px; border-radius: 12px;
  }}
  .main {{ max-width: 820px; }}
  .title {{ font-size: 66px; font-weight: 900; line-height: 1.08; color: #FFFFFF; text-shadow: 0 8px 28px rgba(0,0,0,0.9); margin-bottom: 22px; }}
  .hook {{ font-size: 34px; font-weight: 800; color: {sec}; background: rgba(15,23,42,0.85); display: inline-block; padding: 14px 26px; border-radius: 14px; border-left: 8px solid {sec}; }}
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


def get_duration(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ]).decode().strip())


def fmt_ts(sec):
    m = int(sec // 60)
    s = int(sec % 60)
    return f"{m:02d}:{s:02d}"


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
    for i, ch in enumerate(chapters):
        clip_dur = seg_durations[i] + (fade if i < len(chapters) - 1 else 0.0)
        bg = prepare_chapter_bg(i, title, ch, theme_cfg, used_urls)
        if i == 0:
            first_bg = bg
        ov = f"long_ov_{i}.png"
        clip = f"long_clip_{i}.mp4"
        build_chapter_overlay(i, len(chapters), title, ch, theme_cfg, ov)
        frames = int(clip_dur * FPS) + 2
        subprocess.run([
            "ffmpeg", "-y", "-loop", "1", "-i", bg, "-loop", "1", "-i", ov,
            "-filter_complex",
            f"[0:v]scale=2160:-1,zoompan=z='min(zoom+0.0005,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}[bg];"
            f"[1:v]scale={W}:{H},format=rgba,fade=t=in:st=0:d=0.45:alpha=1[ov];"
            f"[bg][ov]overlay=0:'max(0,60*(1-min(t/0.50,1)))':shortest=1,format=yuv420p[v]",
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
    last_label = "[0:v]"
    offset = seg_durations[0]
    for i in range(1, len(chapters)):
        out_label = f"[v{i}]" if i < len(chapters) - 1 else "[vcat]"
        filter_parts.append(f"{last_label}[{i}:v]xfade=transition=fade:duration={fade}:offset={offset:.2f}{out_label}")
        last_label = out_label
        offset += seg_durations[i]

    n = len(chapters)
    pcolor = theme_cfg["secondary"]
    filter_parts.append(f"{last_label}drawbox=x=0:y=0:w='iw*t/{dur:.2f}':h=8:color={pcolor}:t=fill[vfinal]")

    if os.path.exists("bgm.mp3"):
        audio_inputs = ["-i", "long_voice.wav", "-stream_loop", "-1", "-i", "bgm.mp3"]
        audio_filter = f"[{n}:a]loudnorm[vo];[{n+1}:a]volume=0.08[bgm];[vo][bgm]amix=inputs=2:duration=first[afinal]"
    else:
        audio_inputs = ["-i", "long_voice.wav"]
        audio_filter = f"[{n}:a]loudnorm[afinal]"

    subprocess.run([
        "ffmpeg", "-y", *inputs, *audio_inputs,
        "-filter_complex", ";".join(filter_parts) + ";" + audio_filter,
        "-map", "[vfinal]", "-map", "[afinal]",
        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "21",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "daily_long.mp4"
    ], check=True)
    print(f"Rendered 16:9 daily_long.mp4 ({dur:.1f}s)")


if __name__ == "__main__":
    main()
