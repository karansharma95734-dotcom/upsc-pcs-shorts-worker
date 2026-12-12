import html
import json
import os
import re
import shutil
import subprocess
import urllib.parse
import requests
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920
FPS = 30


def find_chrome():
    for c in ("google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(c)
        if p:
            return p
    return None


def fetch_scene_bg(idx, title, slide, out_bg):
    heading = slide.get("heading", "")
    badge = slide.get("badge", "")
    prompt = (
        f"dramatic editorial photography, {title}, {heading}, {badge}, "
        "dark moody studio lighting, golden rim light, architectural depth, "
        "minimalist cinematic background, no text, no watermark, 8k"
    )
    url = (
        f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}"
        f"?width=720&height=1280&nologo=true&seed={100 + idx * 37}"
    )
    try:
        r = requests.get(url, timeout=25)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/") and len(r.content) > 15000:
            with open(out_bg, "wb") as f:
                f.write(r.content)
            img = Image.open(out_bg).convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
            # Dark cinematic gradient vignette so overlay text pops
            overlay = Image.new("RGBA", (W, H), (8, 12, 24, 145))
            img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
            img.save(out_bg)
            print(f"Fetched AI cinematic BG for slide {idx+1}")
            return
    except Exception as e:
        print(f"AI BG fetch fallback for slide {idx+1}: {e}")

    # Rich fallback gradient
    img = Image.new("RGB", (W, H), "#090D16")
    draw = ImageDraw.Draw(img)
    accent = slide.get("accent", "#F59E0B")
    draw.ellipse((-200, 100, 900, 1200), fill="#132238")
    draw.ellipse((250, 800, 1300, 1850), fill="#162A2C")
    img = img.filter(ImageFilter.GaussianBlur(80))
    img.save(out_bg)


def build_overlay_png(idx, total, title, hook, slide, out_png):
    chrome = find_chrome()
    accent = slide.get("accent", "#F59E0B")
    badge = html.escape(slide.get("badge", f"POINT {idx+1}").upper())
    heading = html.escape(slide.get("heading", ""))
    body = html.escape(slide.get("body", ""))
    title_clean = html.escape(title.replace("#Shorts", "").strip())
    hook_clean = html.escape(hook)

    dots = "".join(
        f'<span class="dot {"active" if d == idx else ""}" style="{"background:"+accent+";box-shadow:0 0 14px "+accent if d==idx else ""}"></span>'
        for d in range(total)
    )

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
    color: #fff;
    overflow: hidden;
  }}
  .wrap {{
    width: 100%; height: 100%;
    padding: 85px 60px 140px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .top-pill {{
    display: inline-block; align-self: center;
    background: rgba(16, 185, 129, 0.2);
    border: 2px solid #34D399;
    color: #6EE7B7; font-family: 'Montserrat', sans-serif;
    font-weight: 800; font-size: 24px; letter-spacing: 3px;
    padding: 12px 30px; border-radius: 999px;
    text-transform: uppercase;
    box-shadow: 0 8px 24px rgba(0,0,0,0.45);
  }}
  .title {{
    margin-top: 22px; text-align: center;
    font-family: 'Montserrat', sans-serif; font-weight: 900; font-size: 52px;
    line-height: 1.15; color: #FBBF24;
    text-shadow: 0 6px 24px rgba(0,0,0,0.8);
  }}
  .hook {{
    margin: 18px auto 0; max-width: 920px; text-align: center;
    background: rgba(15, 23, 42, 0.72);
    border: 1.5px solid rgba(255,255,255,0.18);
    backdrop-filter: blur(12px);
    padding: 16px 28px; border-radius: 18px;
    font-size: 32px; font-weight: 600; color: #E2E8F0;
  }}
  .card {{
    background: rgba(15, 23, 42, 0.78);
    border: 3px solid {accent};
    border-radius: 36px;
    padding: 50px 46px;
    box-shadow: 0 24px 60px rgba(0,0,0,0.65), 0 0 36px {accent}33;
  }}
  .card-top {{
    display: flex; justify-content: space-between; align-items: center;
    margin-bottom: 30px;
  }}
  .badge {{
    background: {accent}; color: #0F172A;
    font-family: 'Montserrat', sans-serif; font-weight: 900;
    font-size: 28px; letter-spacing: 1.5px;
    padding: 12px 28px; border-radius: 14px;
  }}
  .counter {{
    font-family: 'Montserrat', sans-serif; font-weight: 800;
    font-size: 30px; color: #94A3B8;
  }}
  .heading {{
    font-family: 'Montserrat', sans-serif; font-weight: 800;
    font-size: 56px; line-height: 1.18; color: #FFFFFF;
    margin-bottom: 26px;
  }}
  .bar {{
    width: 140px; height: 8px; border-radius: 99px;
    background: {accent}; margin-bottom: 30px;
  }}
  .body {{
    font-size: 42px; line-height: 1.4; font-weight: 600; color: #E2E8F0;
  }}
  .dots {{
    display: flex; justify-content: center; gap: 18px; margin-top: 24px;
  }}
  .dot {{
    width: 16px; height: 16px; border-radius: 50%; background: rgba(255,255,255,0.28);
  }}
  .dot.active {{ width: 44px; border-radius: 99px; }}
  .footer {{
    text-align: center;
    font-family: 'Montserrat', sans-serif; font-weight: 700;
    font-size: 26px; letter-spacing: 1.5px; color: #A7F3D0;
    background: rgba(6, 78, 59, 0.72);
    border: 1.5px solid #10B981;
    padding: 14px 28px; border-radius: 999px;
    align-self: center;
  }}
</style>
</head>
<body>
  <div class="wrap">
    <div>
      <div style="text-align:center;"><span class="top-pill">UPSC &amp; PUNJAB PCS PRELIMS</span></div>
      <div class="title">{title_clean}</div>
      <div class="hook">{hook_clean}</div>
    </div>
    <div>
      <div class="card">
        <div class="card-top">
          <span class="badge">{badge}</span>
          <span class="counter">{idx+1} / {total}</span>
        </div>
        <div class="heading">{heading}</div>
        <div class="bar"></div>
        <div class="body">{body}</div>
      </div>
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


def generate_voiceover(text, out_wav):
    # Primary: Piper offline neural TTS (fast, human-sounding, zero IP blocking)
    try:
        model_url = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx"
        cfg_url = model_url + ".json"
        if not os.path.exists("voice_model.onnx"):
            with open("voice_model.onnx", "wb") as f:
                f.write(requests.get(model_url, timeout=30).content)
            with open("voice_model.onnx.json", "wb") as f:
                f.write(requests.get(cfg_url, timeout=15).content)
        subprocess.run(
            ["piper", "--model", "voice_model.onnx", "--output_file", out_wav],
            input=text.encode("utf-8"), check=True
        )
        if os.path.exists(out_wav) and os.path.getsize(out_wav) > 5000:
            print("Voiceover generated with Piper Neural TTS")
            return
    except Exception as e:
        print(f"Piper fallback to gTTS: {e}")

    from gtts import gTTS
    gTTS(text=text, lang="en", tld="co.in", slow=False).save("voice_tmp.mp3")
    subprocess.run(["ffmpeg", "-y", "-i", "voice_tmp.mp3", out_wav], check=True)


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
    chunks = [" ".join(words[i:i+4]) for i in range(0, len(words), 4)]
    if not chunks:
        chunks = ["UPSC & Punjab PCS Prelims"]
    sec_per_chunk = total_dur / len(chunks)

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Liberation Sans,64,&H00FFFFFF,&H0000D4FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,2,60,60,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for i, chunk in enumerate(chunks):
        t0 = fmt_ass_time(i * sec_per_chunk)
        t1 = fmt_ass_time((i + 1) * sec_per_chunk)
        lines.append(f"Dialogue: 0,{t0},{t1},Cap,,0,0,0,,{{\\fad(80,80)}}{chunk.upper()}\n")
    with open(out_ass, "w", encoding="utf-8") as f:
        f.writelines(lines)


def main():
    payload = json.loads(os.environ["PAYLOAD_JSON"])
    title = payload.get("title", "UPSC & Punjab PCS Prelims")
    hook = payload.get("hook", "High-Yield Prelims Trap!")
    slides = payload.get("slides", [])[:5]
    narration = payload.get("narration", "Subscribe for daily UPSC and Punjab PCS Prelims tricks.")

    generate_voiceover(narration, "voice.wav")
    dur = max(14.0, get_duration("voice.wav"))
    n = len(slides)
    fade = 0.45
    clip_dur = (dur + fade * (n - 1)) / n

    clip_paths = []
    for i, s in enumerate(slides):
        bg = f"bg_{i}.png"
        ov = f"ov_{i}.png"
        clip = f"clip_{i}.mp4"
        fetch_scene_bg(i, title, s, bg)
        build_overlay_png(i, n, title, hook, s, ov)
        frames = int(clip_dur * FPS) + 2
        # Smooth Ken Burns zoom on AI background + crisp static HTML glassmorphic overlay
        subprocess.run([
            "ffmpeg", "-y", "-loop", "1", "-i", bg, "-loop", "1", "-i", ov,
            "-filter_complex",
            f"[0:v]scale=1200:-1,zoompan=z='min(zoom+0.0008,1.08)':d={frames}:s={W}x{H}:fps={FPS}[bg];"
            f"[1:v]scale={W}:{H}[ov];[bg][ov]overlay=0:0:shortest=1,format=yuv420p[v]",
            "-map", "[v]", "-t", f"{clip_dur:.2f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", clip
        ], check=True)
        clip_paths.append(clip)

    # Concatenate with smooth slide/fade transitions
    inputs = []
    for c in clip_paths:
        inputs.extend(["-i", c])

    filter_parts = []
    last_label = "[0:v]"
    offset = clip_dur - fade
    for i in range(1, n):
        out_label = f"[v{i}]" if i < n - 1 else "[vcat]"
        filter_parts.append(f"{last_label}[{i}:v]xfade=transition=slideleft:duration={fade}:offset={offset:.2f}{out_label}")
        last_label = out_label
        offset += clip_dur - fade

    build_karaoke_ass(narration, dur, "captions.ass")
    filter_parts.append(f"{last_label}ass=captions.ass[vfinal]")

    # Clean broadcast-normalized voiceover (auto-mixes bgm.mp3 at 12% if added to repo)
    if os.path.exists("bgm.mp3"):
        audio_inputs = ["-i", "voice.wav", "-stream_loop", "-1", "-i", "bgm.mp3"]
        audio_filter = f"[{n}:a]loudnorm[vo];[{n+1}:a]volume=0.12[bgm];[vo][bgm]amix=inputs=2:duration=first[afinal]"
    else:
        audio_inputs = ["-i", "voice.wav"]
        audio_filter = f"[{n}:a]loudnorm[afinal]"

    subprocess.run([
        "ffmpeg", "-y", *inputs, *audio_inputs,
        "-filter_complex",
        ";".join(filter_parts) + ";" + audio_filter,
        "-map", "[vfinal]", "-map", "[afinal]",
        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "daily_short.mp4"
    ], check=True)
    print(f"Pro Studio daily_short.mp4 rendered ({dur:.1f}s)")


if __name__ == "__main__":
    main()
