"""render_fusion.py — Cinematic 5-Skill Fusion video renderer for GitHub Actions.

3-Tier Image Generation Chain (NEVER renders a blank screen):
  1. Gemini native image generation (gemini-2.5-flash-image / gemini-2.0-flash-exp-image-generation)
  2. Free zero-key Pollinations.ai ink-wash comic artwork (works on GH Actions runners)
  3. Built-in procedural sumi-e Canvas illustration scenes (sun/moon, Ensō rings,
     layered ink mountains, temple/fort domes, drifting mist, rain/embers/ash)

Also generates edge-tts Hindi narration, motivated micro-SFX bed, and renders
out/explainer_9x16.mp4 (1080x1920) and/or out/explainer_16x9.mp4 (1280x720).
"""
import asyncio
import base64
import json
import math
import os
import random
import struct
import subprocess
import urllib.parse
import urllib.request
import wave

import edge_tts
from playwright.async_api import async_playwright

OUT_DIR = "out"
TMP_DIR = os.path.join(OUT_DIR, "tmp_fusion")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(TMP_DIR, exist_ok=True)

BEATS_JSON = os.path.join(OUT_DIR, "beats.json")
TEMPLATE_HTML = "fusion_template.html"
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
OUTPUT_FORMAT = os.environ.get("OUTPUT_FORMAT", "9x16").strip().lower()
VOICE = os.environ.get("TTS_VOICE", "hi-IN-MadhurNeural")
FPS = 24
SR = 44100


def probe_dur(path: str) -> float:
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ]).decode().strip())


def try_gemini_image(prompt: str, out_path: str) -> bool:
    if not API_KEY:
        return False
    models = ["gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"]
    for model in models:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={API_KEY}"
        )
        payload = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
        }).encode("utf-8")
        req = urllib.request.Request(
            url, data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = data["candidates"][0]["content"]["parts"]
            for p in parts:
                inline = p.get("inlineData") or p.get("inline_data")
                if inline and inline.get("data"):
                    raw = base64.b64decode(inline["data"])
                    if len(raw) > 8000:
                        with open(out_path, "wb") as f:
                            f.write(raw)
                        print(f"[img] OK via {model} ({len(raw)} bytes)")
                        return True
        except Exception as e:
            print(f"[img] {model} skipped: {e}")
    return False


def try_pollinations_image(prompt: str, out_path: str, width: int, height: int, seed: int) -> bool:
    enc = urllib.parse.quote(prompt[:420], safe="")
    url = (
        f"https://image.pollinations.ai/prompt/{enc}"
        f"?width={width}&height={height}&nologo=true&enhance=false&seed={seed}"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
    )
    try:
        with urllib.request.urlopen(req, timeout=55) as resp:
            raw = resp.read()
        if len(raw) > 10000:
            with open(out_path, "wb") as f:
                f.write(raw)
            print(f"[img] OK via pollinations.ai ({len(raw)} bytes)")
            return True
    except Exception as e:
        print(f"[img] pollinations skipped: {e}")
    return False


def generate_plate_image(prompt: str, out_path: str, width: int, height: int, seed: int) -> bool:
    if try_gemini_image(prompt, out_path):
        return True
    if try_pollinations_image(prompt, out_path, width, height, seed):
        return True
    print(f"[img] Using built-in procedural sumi-e Canvas illustration for seed={seed}")
    return False


def build_sfx_bed(path: str, beats: list, total_dur: float, sr: int = SR):
    n = int(total_dur * sr)
    left = [0.0] * n
    right = [0.0] * n
    rng = random.Random(18575)

    for i in range(n):
        t = i / sr
        env = min(1.0, t / 1.8, max(0.0, (total_dur - t) / 2.2))
        b = 0.8 + 0.2 * math.sin(2 * math.pi * 0.14 * t)
        s = (math.sin(2 * math.pi * 73.42 * t) * 0.09 + math.sin(2 * math.pi * 110.0 * t) * 0.05) * env * b
        left[i] += s
        right[i] += s * 0.96

    for idx, b in enumerate(beats):
        st_s = b["start"]
        dur_b = b["end"] - b["start"]
        mood = b.get("mood", "calm")

        if idx > 0:
            st = int(st_s * sr)
            ln = int(0.42 * sr)
            prev = 0.0
            for j in range(ln):
                k = st + j
                if k >= n:
                    break
                env = math.sin(math.pi * j / ln) ** 1.5
                prev = prev * 0.86 + rng.uniform(-1.0, 1.0) * 0.14
                s = prev * env * 0.18
                left[k] += s * (0.7 if idx % 2 else 1.0)
                right[k] += s * (1.0 if idx % 2 else 0.7)

        if mood == "march":
            steps = max(2, int(dur_b / 0.55))
            for m in range(steps):
                t0 = st_s + 0.35 + m * 0.52
                for off, mul in ((0.0, 0.14), (0.18, 0.09)):
                    st = int((t0 + off) * sr)
                    ln = int(0.26 * sr)
                    for j in range(ln):
                        k = st + j
                        if k >= n:
                            break
                        dt = j / sr
                        f = 95 * math.exp(-dt * 12) + 46
                        s = math.sin(2 * math.pi * f * dt) * math.exp(-dt * 11) * mul
                        left[k] += s
                        right[k] += s

        if mood == "barrage":
            st = int((st_s + dur_b * 0.32) * sr)
            ln = int(1.6 * sr)
            pn = 0.0
            for j in range(ln):
                k = st + j
                if k >= n:
                    break
                dt = j / sr
                boom = math.sin(2 * math.pi * (80 * math.exp(-dt * 5) + 32) * dt) * math.exp(-dt * 2.8) * 0.48
                pn = pn * 0.74 + rng.uniform(-1.0, 1.0) * 0.26
                crack = pn * math.exp(-dt * 4.0) * 0.26
                left[k] += boom + crack
                right[k] += boom + crack

        if idx == len(beats) - 1:
            st = int((st_s + 0.15) * sr)
            ln = int(min(5.5, dur_b) * sr)
            for j in range(ln):
                k = st + j
                if k >= n:
                    break
                dt = j / sr
                env = min(1.0, dt / 0.01) * math.exp(-dt * 0.8)
                s = (
                    math.sin(2 * math.pi * 146.83 * dt) * 0.55
                    + math.sin(2 * math.pi * 293.66 * dt) * 0.25 * math.exp(-dt * 1.5)
                    + math.sin(2 * math.pi * 412.0 * dt) * 0.12 * math.exp(-dt * 2.4)
                ) * env * 0.28
                left[k] += s
                right[k] += s * 0.96

    peak = max(max(abs(x) for x in left), max(abs(x) for x in right), 1e-6)
    gain = 0.86 / peak
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        buf = bytearray()
        for lv, rv in zip(left, right):
            buf += struct.pack(
                "<hh",
                int(max(-32767, min(32767, lv * gain * 32767))),
                int(max(-32767, min(32767, rv * gain * 32767))),
            )
        wf.writeframes(bytes(buf))


async def render_format(tag: str, width: int, height: int, plan: dict, beats: list, img_urls: list, total_dur: float, mixed_wav: str):
    out_mp4 = os.path.join(OUT_DIR, f"explainer_{tag}.mp4")
    with open(TEMPLATE_HTML, "r", encoding="utf-8") as f:
        html = f.read()
    cfg = {
        "width": width,
        "height": height,
        "totalDur": total_dur,
        "sealTop": plan.get("seal_top", "UPSC"),
        "sealBottom": plan.get("seal_bottom", "PCS"),
        "beats": beats,
        "imgUrls": img_urls,
    }
    run_html = os.path.join(TMP_DIR, f"run_{tag}.html")
    inject = f"<script>window.__FUSION_CFG__={json.dumps(cfg, ensure_ascii=False)};</script>\n"
    with open(run_html, "w", encoding="utf-8") as f:
        f.write(html.replace("<script>", inject + "<script>", 1))

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--allow-file-access-from-files"])
        page = await browser.new_page(viewport={"width": width, "height": height})
        await page.goto(f"file://{os.path.abspath(run_html)}")
        await page.wait_for_function("window.__IMAGES_READY__ === true", timeout=30000)
        await page.evaluate("document.fonts.ready")
        await page.wait_for_timeout(200)

        total_frames = int(round(FPS * total_dur))
        ff = subprocess.Popen([
            "ffmpeg", "-y", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(FPS), "-i", "-",
            "-i", mixed_wav, "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out_mp4,
        ], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        for i in range(total_frames):
            ts = i / FPS
            data_url = await page.evaluate(
                f"window.renderFrame({ts:.4f}); document.getElementById('c').toDataURL('image/jpeg', 0.90);"
            )
            ff.stdin.write(base64.b64decode(data_url.split(",", 1)[1]))
        ff.stdin.close()
        ff.wait()
        await browser.close()
    print(f"RENDERED {tag}: {out_mp4} ({os.path.getsize(out_mp4)} bytes)")


async def main():
    with open(BEATS_JSON, "r", encoding="utf-8") as f:
        plan = json.load(f)

    beats = plan["beats"]
    seg_wavs = []
    cursor = 0.0
    for i, b in enumerate(beats):
        mp3 = os.path.join(TMP_DIR, f"vo_{i}.mp3")
        wav = os.path.join(TMP_DIR, f"vo_{i}.wav")
        await edge_tts.Communicate(b["hi_narration"], VOICE).save(mp3)
        sd = probe_dur(mp3)
        tail = 1.2 if i == len(beats) - 1 else 0.55
        slot = round(max(4.5, sd + tail), 2)
        subprocess.run([
            "ffmpeg", "-y", "-i", mp3,
            "-af", f"apad=whole_dur={slot:.3f}",
            "-ar", "44100", "-ac", "2", wav,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        b["start"] = round(cursor, 3)
        b["end"] = round(cursor + slot, 3)
        cursor += slot
        seg_wavs.append(wav)
        print(f"Beat {b['num']}: spoken={sd:.2f}s -> slot={slot:.2f}s")

    total_dur = round(cursor, 2)
    concat_txt = os.path.join(TMP_DIR, "concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        for w in seg_wavs:
            f.write(f"file '{os.path.abspath(w)}'\n")
    vo_wav = os.path.join(TMP_DIR, "vo_all.wav")
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", vo_wav,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    sfx_wav = os.path.join(TMP_DIR, "sfx_bed.wav")
    build_sfx_bed(sfx_wav, beats, total_dur, SR)
    mixed_wav = os.path.join(TMP_DIR, "mixed.wav")
    subprocess.run([
        "ffmpeg", "-y", "-i", vo_wav, "-i", sfx_wav,
        "-filter_complex",
        f"[0:a]volume=1.35[vo];[1:a]volume=0.34,afade=t=out:st={max(0.0, total_dur-2.0):.2f}:d=2.0[bg];"
        "[vo][bg]amix=inputs=2:duration=first:dropout_transition=2[out]",
        "-map", "[out]", "-ac", "2", mixed_wav,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 3-tier plate generation
    w_img, h_img = (720, 1280) if OUTPUT_FORMAT == "9x16" else (1280, 720)
    img_urls = []
    for i, b in enumerate(beats):
        img_p = os.path.join(TMP_DIR, f"plate_{i}.png")
        ok = generate_plate_image(b["image_prompt"], img_p, w_img, h_img, seed=1857 + i * 31)
        img_urls.append(f"file://{os.path.abspath(img_p)}" if ok else "")

    if OUTPUT_FORMAT in ("16x9", "both"):
        await render_format("16x9", 1280, 720, plan, beats, img_urls, total_dur, mixed_wav)
    if OUTPUT_FORMAT in ("9x16", "both"):
        await render_format("9x16", 1080, 1920, plan, beats, img_urls, total_dur, mixed_wav)


if __name__ == "__main__":
    asyncio.run(main())
