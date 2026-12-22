"""render_fusion.py — 108-Style Rotating Cinematic Video Renderer.

Reads out/beats.json (including dynamic `style` object) and renders:
  1. Per-beat edge-tts Hindi narration (auto-synced durations)
  2. 3-tier image chain: Gemini native image gen -> free Pollinations.ai -> dynamic procedural Canvas scene
  3. Motivated micro-SFX stereo audio bed
  4. H.264/AAC MP4 outputs: out/explainer_9x16.mp4 and/or out/explainer_16x9.mp4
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
    for model in ("gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={API_KEY}"
        payload = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for p in data["candidates"][0]["content"]["parts"]:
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
    url = f"https://image.pollinations.ai/prompt/{enc}?width={width}&height={height}&nologo=true&enhance=false&seed={seed}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"})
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
    print(f"[img] Using dynamic procedural Canvas scene for seed={seed}")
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
            for m in range(max(2, int(dur_b / 0.55))):
                t0 = st_s + 0.35 + m * 0.52
                for off, mul in ((0.0, 0.14), (0.18, 0.09)):
                    st = int((t0 + off) * sr)
                    ln = int(0.26 * sr)
                    for j in range(ln):
                        k = st + j
                        if k >= n:
                            break
                        dt = j / sr
                        s = math.sin(2 * math.pi * (95 * math.exp(-dt * 12) + 46) * dt) * math.exp(-dt * 11) * mul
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
                left[k] += boom + pn * math.exp(-dt * 4.0) * 0.26
                right[k] += boom + pn * math.exp(-dt * 4.0) * 0.26

        if idx == len(beats) - 1:
            st = int((st_s + 0.15) * sr)
            ln = int(min(5.5, dur_b) * sr)
            for j in range(ln):
                k = st + j
                if k >= n:
                    break
                dt = j / sr
                env = min(1.0, dt / 0.01) * math.exp(-dt * 0.8)
                s = (math.sin(2 * math.pi * 146.83 * dt) * 0.55 + math.sin(2 * math.pi * 293.66 * dt) * 0.25 * math.exp(-dt * 1.5)) * env * 0.28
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
            buf += struct.pack("<hh", int(max(-32767, min(32767, lv * gain * 32767))), int(max(-32767, min(32767, rv * gain * 32767))))
        wf.writeframes(bytes(buf))


async def render_format(tag: str, width: int, height: int, plan: dict, beats: list, img_urls: list, total_dur: float, mixed_wav: str):
    out_mp4 = os.path.join(OUT_DIR, f"explainer_{tag}.mp4")
    with open(TEMPLATE_HTML, "r", encoding="utf-8") as f:
        html = f.read()
    cfg = {
        "width": width,
        "height": height,
        "totalDur": total_dur,
        "runNumber": int(plan.get("run_number", 1)),
        "sealTop": plan.get("seal_top", "UPSC"),
        "sealBottom": plan.get("seal_bottom", "PCS"),
        "style": plan.get("style", {}),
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
        loaded_cnt = await page.evaluate("window.__IMGS_LOADED__ || 0")
        print(f"[browser] {tag}: loaded {loaded_cnt}/{len(img_urls)} inline plate images")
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
            data_url = await page.evaluate(f"window.renderFrame({ts:.4f}); document.getElementById('c').toDataURL('image/jpeg', 0.90);")
            ff.stdin.write(base64.b64decode(data_url.split(",", 1)[1]))
        ff.stdin.close()
        ff.wait()
        await browser.close()
    print(f"RENDERED {tag}: {out_mp4} ({os.path.getsize(out_mp4)} bytes)")



def _split_tts_chunks(text: str, max_len: int = 160):
    """Split Hindi/English narration into short URL-safe chunks for fallback TTS."""
    import re
    parts = [p.strip() for p in re.split(r"(?<=[।.!?])\s+|\n+", text.strip()) if p.strip()]
    chunks = []
    for p in parts:
        while len(p) > max_len:
            cut = p.rfind(" ", 0, max_len)
            if cut <= 0:
                cut = max_len
            chunks.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            chunks.append(p)
    return chunks or [text.strip()[:max_len]]


def _google_translate_tts_fallback(text: str, out_mp3: str) -> bool:
    """Zero-key HTTP fallback using Google Translate Hindi TTS."""
    import urllib.parse
    chunks = _split_tts_chunks(text, 160)
    tmp_parts = []
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
    try:
        for idx, ch in enumerate(chunks):
            url = (
                "https://translate.google.com/translate_tts"
                f"?ie=UTF-8&tl=hi&client=tw-ob&q={urllib.parse.quote(ch)}"
            )
            r = requests.get(url, headers=headers, timeout=20)
            if r.status_code != 200 or len(r.content) < 500:
                print(f"[tts-fallback] Google TTS chunk {idx} failed: HTTP {r.status_code}")
                return False
            p_path = f"{out_mp3}.part{idx}.mp3"
            with open(p_path, "wb") as pf:
                pf.write(r.content)
            tmp_parts.append(p_path)
        if len(tmp_parts) == 1:
            os.replace(tmp_parts[0], out_mp3)
        else:
            list_p = f"{out_mp3}.list.txt"
            with open(list_p, "w", encoding="utf-8") as lf:
                for p in tmp_parts:
                    lf.write(f"file '{os.path.abspath(p)}'\n")
            subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_p, "-c", "copy", out_mp3],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            os.remove(list_p)
            for p in tmp_parts:
                if os.path.exists(p):
                    os.remove(p)
        return os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000
    except Exception as e:
        print(f"[tts-fallback] Google TTS exception: {e}")
        return False


async def synthesize_beat_tts(text: str, out_mp3: str, beat_num):
    """3-tier resilient Hindi TTS: edge-tts retry/voice-rotate -> Google TTS -> timed silence."""
    alt_voice = "hi-IN-SwaraNeural" if "Madhur" in VOICE else "hi-IN-MadhurNeural"
    voices = [VOICE, alt_voice, VOICE, alt_voice]
    backoffs = [1.5, 3.0, 5.0, 0.0]

    for attempt, (v_name, delay) in enumerate(zip(voices, backoffs), 1):
        try:
            if os.path.exists(out_mp3):
                os.remove(out_mp3)
            await edge_tts.Communicate(text, v_name).save(out_mp3)
            if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
                if attempt > 1:
                    print(f"[tts] Beat {beat_num} succeeded on attempt {attempt} ({v_name})")
                return
        except Exception as e:
            print(f"[tts] Beat {beat_num} edge-tts attempt {attempt}/4 ({v_name}) failed: {e}")
            if delay:
                await asyncio.sleep(delay)

    print(f"[tts] Beat {beat_num} switching to Google Translate Hindi TTS fallback...")
    if _google_translate_tts_fallback(text, out_mp3):
        print(f"[tts] Beat {beat_num} synthesized via Google TTS fallback.")
        return

    est_dur = max(4.5, min(9.5, len(text.split()) * 0.42))
    print(f"[tts] Beat {beat_num} falling back to {est_dur:.1f}s silent audio bed.")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{est_dur:.2f}", "-q:a", "4", out_mp3],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


async def main():
    with open(BEATS_JSON, "r", encoding="utf-8") as f:
        plan = json.load(f)

    beats = plan["beats"]
    run_seed = int(plan.get("run_number", 1)) * 97
    seg_wavs = []
    cursor = 0.0
    for i, b in enumerate(beats):
        mp3 = os.path.join(TMP_DIR, f"vo_{i}.mp3")
        wav = os.path.join(TMP_DIR, f"vo_{i}.wav")
        await synthesize_beat_tts(b["hi_narration"], mp3, b["num"])
        if i < len(beats) - 1:
            await asyncio.sleep(0.5)
        sd = probe_dur(mp3)
        tail = 1.2 if i == len(beats) - 1 else 0.55
        slot = round(max(4.5, sd + tail), 2)
        subprocess.run(["ffmpeg", "-y", "-i", mp3, "-af", f"apad=whole_dur={slot:.3f}", "-ar", "44100", "-ac", "2", wav], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", vo_wav], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    sfx_wav = os.path.join(TMP_DIR, "sfx_bed.wav")
    build_sfx_bed(sfx_wav, beats, total_dur, SR)
    mixed_wav = os.path.join(TMP_DIR, "mixed.wav")
    subprocess.run([
        "ffmpeg", "-y", "-i", vo_wav, "-i", sfx_wav,
        "-filter_complex", f"[0:a]volume=1.35[vo];[1:a]volume=0.34,afade=t=out:st={max(0.0, total_dur-2.0):.2f}:d=2.0[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2[out]",
        "-map", "[out]", "-ac", "2", mixed_wav,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    w_img, h_img = (720, 1280) if OUTPUT_FORMAT == "9x16" else (1280, 720)
    img_urls = []
    for i, b in enumerate(beats):
        img_p = os.path.join(TMP_DIR, f"plate_{i}.png")
        ok = generate_plate_image(b["image_prompt"], img_p, w_img, h_img, seed=run_seed + i * 31)
        if ok and os.path.exists(img_p):
            with open(img_p, "rb") as imf:
                raw_im = imf.read()
            mime = "image/jpeg" if raw_im[:2] == b"\xff\xd8" else "image/png"
            img_urls.append(f"data:{mime};base64,{base64.b64encode(raw_im).decode('ascii')}")
        else:
            img_urls.append("")

    if OUTPUT_FORMAT in ("16x9", "both"):
        await render_format("16x9", 1280, 720, plan, beats, img_urls, total_dur, mixed_wav)
    if OUTPUT_FORMAT in ("9x16", "both"):
        await render_format("9x16", 1080, 1920, plan, beats, img_urls, total_dur, mixed_wav)


if __name__ == "__main__":
    asyncio.run(main())
