"""
render_lemo.py — Drop-in multi-style animated renderer for upsc-pcs-shorts-worker.
Cycles across ALL 95 Lemo-Opuscar styles in lemo_style_registry.py at Rs. 0 extra cost.
Reads:  build/scene_plan.json
Writes: out/explainer_9x16.mp4 and/or out/explainer_16x9.mp4 (matches opuscar_daily.yml)
        (also copies the primary render to build/final.mp4 for compatibility)
"""

import asyncio
import json
import math
import os
import shutil
import subprocess
import urllib.parse
import urllib.request
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from lemo_style_registry import ALL_STYLES, pick_style
from lemo_engines import render_styled_frame

SR = 24000
FPS = 24

def get_target_formats(plan):
    raw = (
        os.environ.get("OUTPUT_FORMAT")
        or os.environ.get("VIDEO_FORMAT")
        or plan.get("output_format")
        or plan.get("format")
        or plan.get("aspect_ratio")
        or "9x16"
    ).strip().lower()
    if raw == "both":
        return [("9x16", 1080, 1920), ("16x9", 1280, 720)]
    if "16x9" in raw or "16:9" in raw or "long" in raw or "land" in raw:
        return [("16x9", 1280, 720)]
    return [("9x16", 1080, 1920)]

def load_wav_mono(path):
    tmp = path + ".24k.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-i", path, "-ar", str(SR), "-ac", "1", tmp],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    _, data = wavfile.read(tmp)
    if data.dtype == np.int16:
        arr = data.astype(np.float32) / 32768.0
    else:
        arr = data.astype(np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    try:
        os.remove(tmp)
    except OSError:
        pass
    return arr

def gtts_http_fallback(text, out_mp3):
    """Tier-2 free Hindi TTS fallback via Google Translate endpoint (chunked)."""
    words = text.split()
    chunks, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 <= 150:
            cur = (cur + " " + w).strip()
        else:
            if cur:
                chunks.append(cur)
            cur = w
    if cur:
        chunks.append(cur)
    raw = bytearray()
    for ch in chunks:
        q = urllib.parse.quote(ch)
        url = f"https://translate.google.com/translate_tts?ie=UTF-8&tl=hi&client=tw-ob&q={q}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw.extend(resp.read())
    with open(out_mp3, "wb") as f:
        f.write(raw)

async def synth_tts(text, out_mp3):
    """3-tier resilient Hindi TTS: edge_tts -> Google Translate HTTP -> silent floor."""
    clean = (text or "").strip()
    if not clean:
        return False
    try:
        import edge_tts
        voices = ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"]
        for attempt in range(4):
            try:
                comm = edge_tts.Communicate(clean, voices[attempt % 2])
                await comm.save(out_mp3)
                if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 800:
                    return True
            except Exception as e:
                print(f"  [tts] edge_tts attempt {attempt + 1} failed: {e}", flush=True)
                await asyncio.sleep(1.0 + attempt)
    except ImportError:
        pass

    try:
        gtts_http_fallback(clean, out_mp3)
        if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 800:
            print("  [tts] used Google Translate Hindi fallback", flush=True)
            return True
    except Exception as e:
        print(f"  [tts] gtts fallback failed: {e}", flush=True)

    return False

def make_ambient_bed(total_samples, scene_starts):
    t = np.arange(total_samples, dtype=np.float32) / SR
    rng = np.random.default_rng(7)
    bed = (
        0.036 * np.sin(2 * np.pi * 73.42 * t) +
        0.024 * np.sin(2 * np.pi * 110.0 * t) +
        0.015 * np.sin(2 * np.pi * 146.83 * t)
    )
    sos = butter(3, 1000, btype="low", fs=SR, output="sos")
    bed = sosfilt(sos, bed).astype(np.float32)
    sos_p = butter(2, [900, 3600], btype="band", fs=SR, output="sos")
    for st in scene_starts:
        s0 = int(max(0.0, st) * SR)
        s1 = min(total_samples, s0 + int(0.85 * SR))
        n = s1 - s0
        if n > 0:
            pt = np.arange(n, dtype=np.float32) / SR
            nz = sosfilt(sos_p, rng.normal(0, 1, n).astype(np.float32))
            bed[s0:s1] += 0.018 * nz * np.sin(np.pi * pt / (n / SR))
    return bed

def extract_scenes(plan):
    raw = plan.get("beats") or plan.get("scenes") or plan.get("slides") or []
    scenes = []
    for i, item in enumerate(raw):
        title = (
            item.get("title")
            or item.get("heading")
            or item.get("headline")
            or item.get("kicker")
            or item.get("label")
            or plan.get("yt_title")
            or plan.get("title")
            or f"Scene {i + 1}"
        )
        nar = (
            item.get("hi_narration")
            or item.get("narration_hi")
            or item.get("narration")
            or item.get("voiceover")
            or item.get("vo")
            or item.get("hindi")
            or item.get("speech")
            or item.get("script")
            or item.get("text")
            or item.get("subtitle")
            or item.get("caption")
            or item.get("en_line")
            or ""
        )
        scenes.append({"title": str(title).strip(), "narration": str(nar).strip()})
    if not scenes:
        topic = plan.get("yt_title") or plan.get("title") or plan.get("topic") or "UPSC Prelims Explainer"
        fallback_nar = plan.get("script") or plan.get("hook") or plan.get("yt_description") or topic
        scenes = [{"title": str(topic).strip(), "narration": str(fallback_nar).strip()[:240]}]
    print(f"[scenes] loaded {len(scenes)} beats | keys={list(raw[0].keys()) if raw else []}", flush=True)
    return scenes

def render_video(style, scenes, total_dur, master_wav, out_mp4, W, H):
    os.makedirs(os.path.dirname(out_mp4), exist_ok=True)
    total_frames = int(math.ceil(total_dur * FPS))
    print(f"[render] {W}x{H} @ {FPS}fps, {total_frames} frames ({total_dur:.2f}s) -> {out_mp4}", flush=True)
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-i", master_wav,
        "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-shortest",
        "-movflags", "+faststart",
        out_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for fi in range(total_frames):
        t = fi / float(FPS)
        cur_idx = len(scenes) - 1
        for i, sc in enumerate(scenes):
            if sc["start"] <= t < sc["end"]:
                cur_idx = i
                break
        sc = scenes[cur_idx]
        rgb = render_styled_frame(style, sc, cur_idx, t, max(0.0, t - sc["start"]), fi, W=W, H=H)
        proc.stdin.write(rgb.tobytes())
        if fi % 120 == 0 or fi == total_frames - 1:
            print(f"  progress: {fi + 1}/{total_frames}", flush=True)
    proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", errors="ignore")
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed (rc={rc}): {err[-1000:]}")
    print(f"[done] {out_mp4} ({os.path.getsize(out_mp4) / (1024 * 1024):.2f} MB)", flush=True)

async def main():
    build_dir = os.environ.get("BUILD_DIR", "build")
    out_dir = os.environ.get("OUT_DIR", "out")
    plan_path = os.path.join(build_dir, "scene_plan.json")
    if not os.path.exists(plan_path):
        alt = os.path.join(build_dir, "beats.json")
        if os.path.exists(alt):
            plan_path = alt
    audio_dir = os.path.join(build_dir, "lemo_audio")
    os.makedirs(audio_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    with open(plan_path, "r", encoding="utf-8") as f:
        plan = json.load(f)

    run_num = int(os.environ.get("GITHUB_RUN_NUMBER") or os.environ.get("RUN_NUMBER") or 0)
    override_slug = os.environ.get("LEMO_STYLE") or plan.get("style_slug") or None
    style = pick_style(run_number=run_num, override_slug=override_slug)
    print(f"[lemo-style] Run #{run_num} / {len(ALL_STYLES)} styles -> {style['slug']} ({style['engine']}) — {style['name']}", flush=True)

    targets = get_target_formats(plan)
    scenes = extract_scenes(plan)
    gap = 0.45
    cur_t = 0.0
    clips = []
    for i, sc in enumerate(scenes):
        mp3_p = os.path.join(audio_dir, f"s_{i}.mp3")
        ok = await synth_tts(sc["narration"], mp3_p)
        if ok:
            arr = load_wav_mono(mp3_p)
            dur = len(arr) / SR
        else:
            dur = max(4.5, len(sc["narration"].split()) * 0.42)
            arr = np.zeros(int(dur * SR), dtype=np.float32)
        sc["start"] = round(cur_t, 3)
        sc["end"] = round(cur_t + dur + gap, 3)
        clips.append((int(cur_t * SR), arr))
        status = "TTS-OK" if ok else "SILENT-FALLBACK"
        print(f"  [scene {i + 1}] {status} {dur:.2f}s | {len(sc['narration'])} chars | {sc['title']}", flush=True)
        cur_t += dur + gap

    total_dur = max(3.0, cur_t + 1.0)
    for sc in scenes:
        sc["_total_dur"] = total_dur
        sc["_run_num"] = run_num
    total_samples = int(math.ceil(total_dur * SR))

    voice = np.zeros(total_samples, dtype=np.float32)
    for st_s, arr in clips:
        end_s = min(total_samples, st_s + len(arr))
        voice[st_s:end_s] += arr[:end_s - st_s]

    mix = voice * 0.92 + make_ambient_bed(total_samples, [s["start"] for s in scenes])
    pk = float(np.max(np.abs(mix))) if mix.size else 1.0
    if pk > 0.98:
        mix *= 0.95 / pk
    master_wav = os.path.join(audio_dir, "master.wav")
    wavfile.write(master_wav, SR, (mix * 32767.0).astype(np.int16))

    primary_mp4 = None
    for fmt_key, W, H in targets:
        target_mp4 = os.path.join(out_dir, f"explainer_{fmt_key}.mp4")
        render_video(style, scenes, total_dur, master_wav, target_mp4, W, H)
        if primary_mp4 is None:
            primary_mp4 = target_mp4

    if primary_mp4 and os.path.exists(primary_mp4):
        shutil.copy2(primary_mp4, os.path.join(build_dir, "final.mp4"))

if __name__ == "__main__":
    asyncio.run(main())
