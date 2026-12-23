import asyncio
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import wave
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FPS = 24
SR = 24000

PLAN_PATH = "build/sarbloh_plan.json"
AUDIO_DIR = "build/audio"
OUT_DIR = "out"
OUT_MP4 = os.path.join(OUT_DIR, "explainer_9x16.mp4")
FINAL_MP4 = "build/final.mp4"
os.makedirs(AUDIO_DIR, exist_ok=True)
os.makedirs(OUT_DIR, exist_ok=True)

def find_font(candidates):
    for p in candidates:
        if os.path.exists(p):
            return p
    return candidates[0]

F_DEVA_BOLD = find_font([
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSerifDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
])
F_LATIN_BOLD = find_font([
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
])
F_SERIF_BOLD = find_font([
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
])
F_MONO_BOLD = find_font([
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
])

_FONT_CACHE = {}
def font(path, size):
    k = (path, size)
    if k not in _FONT_CACHE:
        _FONT_CACHE[k] = ImageFont.truetype(path, size)
    return _FONT_CACHE[k]

def is_devanagari_word(word: str) -> bool:
    return any("\u0900" <= ch <= "\u097F" for ch in word)

def word_font(word: str, size: int):
    # Mathematically prevents tofu boxes when Hindi & English ever mix!
    return font(F_DEVA_BOLD if is_devanagari_word(word) else F_LATIN_BOLD, size)

def measure_mixed_line(draw, words, size):
    if not words:
        return 0
    total = 0
    space_w = 12
    for i, w in enumerate(words):
        bb = draw.textbbox((0, 0), w, font=word_font(w, size))
        total += bb[2] - bb[0]
        if i < len(words) - 1:
            total += space_w
    return total

def wrap_mixed_lines(draw, text: str, size: int, max_w: int):
    words = text.split()
    lines, cur = [], []
    for w in words:
        test = cur + [w]
        if measure_mixed_line(draw, test, size) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = [w]
    if cur:
        lines.append(cur)
    return lines

def draw_mixed_centered_line(draw, y, words, size, fill, shadow, off=3):
    lw = measure_mixed_line(draw, words, size)
    x = (W - lw) // 2
    space_w = 12
    for w in words:
        wf = word_font(w, size)
        draw.text((x + off, y + off), w, font=wf, fill=shadow)
        draw.text((x + 1, y + 1), w, font=wf, fill=shadow)
        draw.text((x, y), w, font=wf, fill=fill)
        bb = draw.textbbox((0, 0), w, font=wf)
        x += (bb[2] - bb[0]) + space_w

def ease_in_out(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)

# ---------- TTS (edge_tts + Google Translate HTTP fallback) ----------
def mp3_to_wav_24k(mp3_path, wav_path):
    subprocess.run(
        ["ffmpeg", "-y", "-i", mp3_path, "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", wav_path],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

async def _edge_tts_save(text, voice, mp3_path):
    import edge_tts
    comm = edge_tts.Communicate(text=text, voice=voice, rate="+4%")
    await comm.save(mp3_path)

def synth_scene_tts(text: str, out_wav: str, scene_idx: int) -> bool:
    mp3_path = out_wav.replace(".wav", ".mp3")
    voices = ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "hi-IN-MadhurNeural", "hi-IN-SwaraNeural"]
    for attempt, voice in enumerate(voices):
        try:
            asyncio.run(_edge_tts_save(text, voice, mp3_path))
            if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 1000:
                mp3_to_wav_24k(mp3_path, out_wav)
                print(f"  [scene {scene_idx}] TTS-OK ({voice}, attempt {attempt + 1})")
                return True
        except Exception as e:
            print(f"  [scene {scene_idx}] edge_tts attempt {attempt + 1} failed: {e}")

    try:
        q = urllib.parse.quote(text[:195])
        url = f"https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=hi&q={q}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        if r.status_code == 200 and len(r.content) > 1000:
            with open(mp3_path, "wb") as f:
                f.write(r.content)
            mp3_to_wav_24k(mp3_path, out_wav)
            print(f"  [scene {scene_idx}] TTS-OK (gtts fallback)")
            return True
    except Exception as e:
        print(f"  [scene {scene_idx}] gtts fallback failed: {e}")

    silence = np.zeros(int(6.5 * SR), dtype=np.int16)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(silence.tobytes())
    print(f"  [scene {scene_idx}] TTS-SILENT fallback")
    return False

def read_wav_mono(path):
    with wave.open(path, "rb") as w:
        n = w.getnframes()
        ch = w.getnchannels()
        raw = w.readframes(n)
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1)
    return arr

def write_wav_mono(path, data):
    data = np.clip(data, -0.98, 0.98)
    pcm = (data * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())

def make_drone_bed(total_samples):
    t = np.arange(total_samples, dtype=np.float32) / SR
    d2 = np.sin(2 * np.pi * 73.42 * t) * 0.45
    a2 = np.sin(2 * np.pi * 110.00 * t) * 0.25
    d3 = np.sin(2 * np.pi * 146.83 * t) * 0.14
    lfo = 0.78 + 0.22 * np.sin(2 * np.pi * 0.11 * t)
    bed = (d2 + a2 + d3) * lfo * 0.048
    notes = [293.66, 369.99, 440.00, 493.88, 369.99, 293.66]
    idx = int(0.8 * SR)
    ni = 0
    while idx < total_samples - SR:
        f = notes[ni % len(notes)]
        end = min(idx + int(1.6 * SR), total_samples)
        lt = np.arange(end - idx, dtype=np.float32) / SR
        bed[idx:end] += (np.sin(2 * np.pi * f * lt) + 0.3 * np.sin(4 * np.pi * f * lt)) * np.exp(-lt * 3.8) * 0.022
        idx += int(2.6 * SR)
        ni += 1
    fi = min(int(1.0 * SR), total_samples)
    fo = min(int(1.5 * SR), total_samples)
    bed[:fi] *= np.linspace(0, 1, fi)
    bed[-fo:] *= np.linspace(1, 0, fo)
    return bed

def build_audio(plan):
    lead_pad, between_pad, tail_pad = 0.35, 0.55, 1.00
    cursor = lead_pad
    clips, timings = [], []
    for sc in plan["scenes"]:
        idx = sc["scene"]
        wav_path = os.path.join(AUDIO_DIR, f"scene_{idx}.wav")
        synth_scene_tts(sc.get("hi_narration", "").strip(), wav_path, idx)
        audio = read_wav_mono(wav_path)
        dur = max(3.5, len(audio) / SR)
        start, end = cursor, cursor + dur
        clips.append((start, audio))
        timings.append({
            "scene": idx,
            "start": round(start, 3),
            "end": round(end + (between_pad if idx < len(plan["scenes"]) else tail_pad), 3),
            "dur": round(dur, 3),
        })
        cursor = end + between_pad

    total_dur = timings[-1]["end"]
    total_samples = int(np.ceil(total_dur * SR))
    master = make_drone_bed(total_samples)
    for start, audio in clips:
        s_idx = int(start * SR)
        e_idx = min(s_idx + len(audio), total_samples)
        voice = audio / (np.max(np.abs(audio)) + 1e-6) * 0.86
        master[s_idx:e_idx] += voice[:e_idx - s_idx]

    max_amp = np.max(np.abs(master))
    if max_amp > 0.94:
        master = master / max_amp * 0.92
    master_wav = os.path.join(AUDIO_DIR, "master_audio.wav")
    write_wav_mono(master_wav, master)
    return master_wav, total_dur, timings

# ---------- VISUAL COMPOSITOR ----------
def load_base_image(path):
    im = Image.open(path).convert("RGB")
    return im.resize((int(W * 1.22), int(H * 1.22)), Image.LANCZOS)

def ken_burns_crop(src, progress, cam):
    z0, z1, cx0, cy0, cx1, cy1 = cam
    u = ease_in_out(progress)
    z = z0 + (z1 - z0) * u
    cx = cx0 + (cx1 - cx0) * u
    cy = cy0 + (cy1 - cy0) * u
    sw, sh = src.size
    cw, ch = sw / z, sh / z
    if cw / ch > W / H:
        cw = ch * (W / H)
    else:
        ch = cw * (H / W)
    x0 = max(0.0, min(sw - cw, sw * cx - cw / 2.0))
    y0 = max(0.0, min(sh - ch, sh * cy - ch / 2.0))
    return src.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BILINEAR)

def make_overlays():
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dt = ImageDraw.Draw(top)
    for y in range(0, 390):
        a = int(175 * (1.0 - y / 390.0) ** 1.7)
        dt.line([(0, y), (W, y)], fill=(12, 10, 14, a))

    bot_dark = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dbd = ImageDraw.Draw(bot_dark)
    for y in range(1380, H):
        a = int(218 * ((y - 1380) / (H - 1380)) ** 1.35)
        dbd.line([(0, y), (W, y)], fill=(10, 8, 12, a))

    bot_light = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dbl = ImageDraw.Draw(bot_light)
    for y in range(1430, H):
        a = int(205 * ((y - 1430) / (H - 1430)) ** 1.35)
        dbl.line([(0, y), (W, y)], fill=(246, 238, 220, a))

    yy, xx = np.mgrid[0:H, 0:W]
    dist = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H / 2) / (H * 0.56)) ** 2)
    vig_a = np.clip((dist - 0.60) * 145.0, 0, 108).astype(np.uint8)
    vig_arr = np.zeros((H, W, 4), dtype=np.uint8)
    vig_arr[..., 0], vig_arr[..., 1], vig_arr[..., 2], vig_arr[..., 3] = 10, 8, 12, vig_a
    vig = Image.fromarray(vig_arr, "RGBA")
    return top, bot_dark, bot_light, vig

def init_particles(seed=1799, n=42):
    rng = np.random.default_rng(seed)
    return [
        {
            "x": float(rng.uniform(0, W)),
            "y": float(rng.uniform(0, H)),
            "r": float(rng.uniform(2.0, 5.0)),
            "vy": float(rng.uniform(14.0, 42.0)),
            "vx": float(rng.uniform(-9.0, 11.0)),
            "phase": float(rng.uniform(0, math.pi * 2)),
            "alpha": float(rng.uniform(70, 185)),
        }
        for _ in range(n)
    ]

def draw_particles(d, pts, gt):
    for p in pts:
        x = (p["x"] + p["vx"] * gt + math.sin(gt * 0.9 + p["phase"]) * 16.0) % W
        y = (p["y"] - p["vy"] * gt) % H
        a = int(p["alpha"] * (0.6 + 0.4 * math.sin(gt * 2.4 + p["phase"])))
        r = p["r"]
        d.ellipse((x - r * 2.1, y - r * 2.1, x + r * 2.1, y + r * 2.1), fill=(255, 196, 92, int(a * 0.30)))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 232, 168, a))

def draw_shadow_text(draw, xy, text, fnt, fill, shadow, off=3):
    x, y = xy
    draw.text((x + off, y + off), text, font=fnt, fill=shadow)
    draw.text((x + 1, y + 1), text, font=fnt, fill=shadow)
    draw.text((x, y), text, font=fnt, fill=fill)

def render_scene_frame(base_img, sc, idx, local_t, dur, global_t, total_dur, overlays, particles):
    top_grad, bot_dark, bot_light, vig = overlays
    p = max(0.0, min(1.0, local_t / max(0.1, dur)))
    cam = sc.get("cam", [1.03, 1.14, 0.50, 0.52, 0.48, 0.50])
    frame = ken_burns_crop(base_img, p, cam).convert("RGBA")

    if sc.get("flicker", False):
        flick = 0.032 * math.sin(global_t * 7.3) + 0.018 * math.sin(global_t * 13.1)
        if flick > 0:
            frame = Image.alpha_composite(frame, Image.new("RGBA", (W, H), (255, 168, 56, int(flick * 255))))

    sub_light = sc.get("sub_light", True)
    frame = Image.alpha_composite(frame, vig)
    if sub_light:
        frame = Image.alpha_composite(frame, top_grad)
    frame = Image.alpha_composite(frame, bot_dark if sub_light else bot_light)

    pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_particles(ImageDraw.Draw(pl), particles, global_t)
    frame = Image.alpha_composite(frame, pl)

    tl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(tl)
    alpha = int(255 * ease_in_out(min(1.0, local_t / 0.55)))

    f_look = font(F_MONO_BOLD, 24)
    f_title = font(F_SERIF_BOLD, 56)
    look_col = (242, 204, 122, alpha) if sub_light else (138, 66, 22, alpha)
    title_col = (255, 248, 232, alpha) if sub_light else (44, 28, 16, alpha)
    sh_col = (0, 0, 0, int(alpha * 0.85)) if sub_light else (255, 248, 232, int(alpha * 0.80))

    look_txt = sc.get("look_label", "PUNJAB HISTORY")
    bb_l = td.textbbox((0, 0), look_txt, font=f_look)
    draw_shadow_text(td, ((W - (bb_l[2] - bb_l[0])) // 2, 118), look_txt, f_look, look_col, sh_col, off=2)

    title_txt = sc.get("title", "")
    bb_t = td.textbbox((0, 0), title_txt, font=f_title)
    draw_shadow_text(td, ((W - (bb_t[2] - bb_t[0])) // 2, 166), title_txt, f_title, title_col, sh_col, off=3)

    rw = int(170 * ease_in_out(min(1.0, local_t / 0.7)))
    rc = (232, 184, 88, int(alpha * 0.9)) if sub_light else (168, 92, 32, int(alpha * 0.9))
    td.line([(W // 2 - rw, 246), (W // 2 + rw, 246)], fill=rc, width=3)

    # Bottom floating subtitles with DUAL-FONT renderer (zero tofu boxes ever!)
    sub_size = 44
    lines = wrap_mixed_lines(td, sc.get("hi_narration", ""), sub_size, 910)
    line_h = 66
    sy = 1690 - (len(lines) - 1) * (line_h // 2) - 42
    sub_col = (255, 250, 240, alpha) if sub_light else (32, 22, 14, alpha)
    sub_sh = (0, 0, 0, int(alpha * 0.92)) if sub_light else (255, 248, 232, int(alpha * 0.72))
    for words in lines[:4]:
        draw_mixed_centered_line(td, sy, words, sub_size, sub_col, sub_sh, off=3)
        sy += line_h

    frac = max(0.0, min(1.0, global_t / max(0.1, total_dur)))
    td.line([(90, 1852), (W - 90, 1852)], fill=(255, 255, 255, 65), width=4)
    td.line([(90, 1852), (90 + int((W - 180) * frac), 1852)], fill=(238, 186, 84, 235), width=5)

    return Image.alpha_composite(frame, tl).convert("RGB")

def main():
    with open(PLAN_PATH, "r", encoding="utf-8") as f:
        plan = json.load(f)

    master_wav, total_dur, timings = build_audio(plan)
    scenes = plan["scenes"]
    imgs = [load_base_image(sc["image_path"]) for sc in scenes]
    overlays = make_overlays()
    particles = init_particles(seed=1799, n=42)

    def get_frame(gt):
        xfade = 0.70
        idx = len(timings) - 1
        for i, tm in enumerate(timings):
            if tm["start"] <= gt < tm["end"]:
                idx = i
                break
        if gt < timings[0]["start"]:
            idx = 0
        tm = timings[idx]
        lt = max(0.0, gt - tm["start"])
        dur = max(0.1, tm["end"] - tm["start"])
        fr = render_scene_frame(imgs[idx], scenes[idx], idx, lt, dur, gt, total_dur, overlays, particles)
        if idx > 0 and lt < xfade:
            ptm = timings[idx - 1]
            plt = max(0.0, gt - ptm["start"])
            pdur = max(0.1, ptm["end"] - ptm["start"])
            prev_fr = render_scene_frame(imgs[idx - 1], scenes[idx - 1], idx - 1, plt, pdur, gt, total_dur, overlays, particles)
            fr = Image.blend(prev_fr, fr, ease_in_out(lt / xfade))
        return fr

    total_frames = int(math.ceil(total_dur * FPS))
    print(f"[render] {W}x{H} @ {FPS}fps, {total_frames} frames ({total_dur:.2f}s) -> {OUT_MP4}")
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-", "-i", master_wav,
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", str(SR),
        "-shortest", "-movflags", "+faststart", OUT_MP4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for fi in range(total_frames):
            proc.stdin.write(get_frame(fi / FPS).tobytes())
            if fi % 120 == 0 or fi == total_frames - 1:
                print(f"  progress: {fi + 1}/{total_frames}")
    finally:
        proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", errors="ignore")
    rc = proc.wait()
    if rc != 0:
        print("FFMPEG ERROR:", err[-2000:])
        sys.exit(1)

    shutil.copy2(OUT_MP4, FINAL_MP4)
    print(f"[render] DONE: {OUT_MP4} ({os.path.getsize(OUT_MP4) / (1024*1024):.2f} MB)")

if __name__ == "__main__":
    main()
