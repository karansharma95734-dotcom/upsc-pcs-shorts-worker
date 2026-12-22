"""₹0 Free Animated Motion-Graphics Renderer (Map + Timeline + Chart + Flow + Gauge + Kinetic Type).

No external image API required. Runs 100% locally on GitHub Actions CPU.
Produces out/explainer_9x16.mp4 and/or out/explainer_16x9.mp4 compatible with upload_youtube.py.
"""

import asyncio
import base64
import json
import math
import os
import random
import re
import struct
import subprocess
import urllib.parse
import wave

import edge_tts
import requests
from playwright.async_api import async_playwright

BEATS_JSON = os.environ.get("BEATS_JSON", "out/beats.json")
TEMPLATE_FILES = [
    "templates/t1_vox_dark_studio.html",
    "templates/t2_newsprint_broadsheet.html",
    "templates/t3_swiss_poster_split.html",
    "templates/t4_cyber_blueprint_hud.html",
    "templates/t5_cinema_obsidian.html",
]
TEMPLATE_HTML = "motion_graphics_template.html"
OUT_DIR = "out"
TMP_DIR = "tmp_motion"
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(TMP_DIR, exist_ok=True)

OUTPUT_FORMAT = os.environ.get("OUTPUT_FORMAT", "9x16").strip().lower()
VOICE = os.environ.get("TTS_VOICE", "hi-IN-MadhurNeural").strip()
FPS = 30
SR = 44100


def probe_dur(path: str) -> float:
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ]).decode().strip())


def _split_tts_chunks(text: str, max_len: int = 160):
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
        print(f"[tts] Google TTS fallback error: {e}")
        return False


async def synthesize_beat_tts(text: str, out_mp3: str, beat_num):
    alt_voice = "hi-IN-SwaraNeural" if "Madhur" in VOICE else "hi-IN-MadhurNeural"
    for attempt, (v_name, delay) in enumerate(zip([VOICE, alt_voice, VOICE, alt_voice], [1.5, 3.0, 5.0, 0.0]), 1):
        try:
            if os.path.exists(out_mp3):
                os.remove(out_mp3)
            await edge_tts.Communicate(text, v_name).save(out_mp3)
            if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
                return
        except Exception as e:
            print(f"[tts] Beat {beat_num} edge-tts {attempt}/4 failed: {e}")
            if delay:
                await asyncio.sleep(delay)

    if _google_translate_tts_fallback(text, out_mp3):
        print(f"[tts] Beat {beat_num} used Google TTS fallback.")
        return

    est = max(4.5, min(9.0, len(text.split()) * 0.42))
    print(f"[tts] Beat {beat_num} fallback silence ({est:.1f}s).")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{est:.2f}", "-q:a", "4", out_mp3],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def build_sfx_bed(path: str, beats: list, total_dur: float, seed: int):
    """Subtle stereo synth pulse + soft whoosh/pop on beat transitions."""
    n = int(total_dur * SR)
    left = [0.0] * n
    right = [0.0] * n
    rng = random.Random(seed)
    root = rng.choice([73.42, 82.41, 65.41, 98.0])
    fifth = root * 1.5

    for i in range(n):
        t = i / SR
        env = min(1.0, t / 1.4, max(0.0, (total_dur - t) / 1.8))
        pulse = 0.78 + 0.22 * math.sin(2 * math.pi * 0.25 * t)
        s = (math.sin(2 * math.pi * root * t) * 0.08 + math.sin(2 * math.pi * fifth * t) * 0.04) * env * pulse
        left[i] += s
        right[i] += s * 0.94

    # Soft transition click/chime at each beat start
    for idx, b in enumerate(beats):
        st = int(b["start"] * SR)
        ln = int(0.18 * SR)
        freq = 520.0 + (idx % 4) * 90.0
        for k in range(ln):
            pos = st + k
            if pos >= n:
                break
            kt = k / SR
            env = math.exp(-kt * 22.0) * 0.14
            v = math.sin(2 * math.pi * freq * kt) * env
            left[pos] += v
            right[pos] += v * 0.9

    with wave.open(path, "w") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        buf = bytearray()
        for lv, rv in zip(left, right):
            buf += struct.pack("<hh", int(max(-32767, min(32767, lv * 26000))), int(max(-32767, min(32767, rv * 26000))))
        wf.writeframes(bytes(buf))


async def render_format(tag: str, width: int, height: int, plan: dict, beats: list, total_dur: float, mixed_wav: str):
    out_mp4 = os.path.join(OUT_DIR, f"explainer_{tag}.mp4")
    run_num = int(plan.get("run_number", 1))
    picked = TEMPLATE_FILES[run_num % len(TEMPLATE_FILES)]
    if not os.path.exists(picked):
        picked = TEMPLATE_HTML
    print(f"[template] Run #{run_num} using standalone template -> {picked}")
    with open(picked, "r", encoding="utf-8") as f:
        html = f.read()
    cfg = {
        "width": width,
        "height": height,
        "totalDur": total_dur,
        "runNumber": int(plan.get("run_number", 1)),
        "sealTop": plan.get("seal_top", "UPSC"),
        "sealBottom": plan.get("seal_bottom", "PCS"),
        "title": plan.get("yt_title", ""),
        "beats": beats,
    }
    run_html = os.path.join(TMP_DIR, f"run_{tag}.html")
    inject = f"<script>window.__FUSION_CFG__={json.dumps(cfg, ensure_ascii=False)};</script>\n"
    with open(run_html, "w", encoding="utf-8") as f:
        f.write(html.replace("<script>", inject + "<script>", 1))

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = await browser.new_page(viewport={"width": width, "height": height})
        await page.goto(f"file://{os.path.abspath(run_html)}")
        await page.wait_for_function("window.__READY__ === true", timeout=20000)
        await page.evaluate("document.fonts.ready")
        await page.wait_for_timeout(150)

        total_frames = int(round(FPS * total_dur))
        ff = subprocess.Popen([
            "ffmpeg", "-y", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(FPS), "-i", "-",
            "-i", mixed_wav, "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out_mp4,
        ], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        for i in range(total_frames):
            ts = i / FPS
            data_url = await page.evaluate(f"window.renderFrame({ts:.4f}); document.getElementById('c').toDataURL('image/jpeg', 0.90);")
            ff.stdin.write(base64.b64decode(data_url.split(",", 1)[1]))
        ff.stdin.close()
        ff.wait()
        await browser.close()
    print(f"RENDERED MOTION {tag}: {out_mp4} ({os.path.getsize(out_mp4)/1024/1024:.2f} MB)")


async def main():
    with open(BEATS_JSON, "r", encoding="utf-8") as f:
        plan = json.load(f)

    beats = plan["beats"]
    run_num = int(plan.get("run_number", 1))
    seg_wavs = []
    cursor = 0.0
    for i, b in enumerate(beats):
        mp3 = os.path.join(TMP_DIR, f"vo_{i}.mp3")
        wav = os.path.join(TMP_DIR, f"vo_{i}.wav")
        await synthesize_beat_tts(b["hi_narration"], mp3, b["num"])
        sd = probe_dur(mp3)
        tail = 1.0 if i == len(beats) - 1 else 0.45
        slot = round(max(4.5, sd + tail), 2)
        subprocess.run([
            "ffmpeg", "-y", "-i", mp3, "-af", f"apad=whole_dur={slot:.3f}",
            "-ar", str(SR), "-ac", "2", wav,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        b["start"] = round(cursor, 3)
        b["end"] = round(cursor + slot, 3)
        cursor += slot
        seg_wavs.append(wav)
        if i < len(beats) - 1:
            await asyncio.sleep(0.45)

    total_dur = round(cursor, 2)
    concat_txt = os.path.join(TMP_DIR, "concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        for w in seg_wavs:
            f.write(f"file '{os.path.abspath(w)}'\n")
    vo_wav = os.path.join(TMP_DIR, "vo_all.wav")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", vo_wav], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    sfx_wav = os.path.join(TMP_DIR, "sfx_bed.wav")
    build_sfx_bed(sfx_wav, beats, total_dur, seed=run_num * 53)
    mixed_wav = os.path.join(TMP_DIR, "mixed.wav")
    subprocess.run([
        "ffmpeg", "-y", "-i", vo_wav, "-i", sfx_wav,
        "-filter_complex", f"[0:a]volume=1.35[vo];[1:a]volume=0.35,afade=t=out:st={max(0.0, total_dur-1.8):.2f}:d=1.8[bg];[vo][bg]amix=inputs=2:duration=first[out]",
        "-map", "[out]", "-ac", "2", mixed_wav,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if OUTPUT_FORMAT in ("16x9", "both"):
        await render_format("16x9", 1280, 720, plan, beats, total_dur, mixed_wav)
    if OUTPUT_FORMAT in ("9x16", "both"):
        await render_format("9x16", 1080, 1920, plan, beats, total_dur, mixed_wav)


if __name__ == "__main__":
    asyncio.run(main())
