"""Headless Chromium renderer with edge-tts narration, bgm.mp3 mix, and format control."""
import asyncio
import base64
import json
import os
import shutil
import subprocess
import time
import urllib.request
import websockets

CHROME = shutil.which("chromium") or shutil.which("google-chrome") or "/usr/bin/chromium"
FPS = 24
TTS_VOICE = os.environ.get("TTS_VOICE", "en-IN-PrabhatNeural")
OUTPUT_FORMAT = os.environ.get("OUTPUT_FORMAT", "9x16").strip().lower()  # 9x16 | 16x9 | both


def probe_duration(path: str) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ]).decode().strip()
    return float(out)


async def build_mixed_audio(plan_path: str, bgm_path: str = "bgm.mp3") -> str:
    """Synthesizes per-card TTS, updates card durations in plan, and mixes bgm.mp3."""
    os.makedirs("build/audio", exist_ok=True)
    with open(plan_path, "r", encoding="utf-8") as f:
        plan = json.load(f)

    try:
        import edge_tts
        has_tts = True
    except Exception as e:
        print(f"edge_tts unavailable ({e}); falling back to BGM only.")
        has_tts = False

    seg_paths = []
    for idx, card in enumerate(plan["cards"]):
        text = str(card.get("narration") or card.get("en") or "").strip()
        fallback_dur = max(4.0, float(card.get("duration", 8.0)))
        seg_wav = f"build/audio/seg_{idx:02d}.wav"

        spoken_ok = False
        if has_tts and text:
            raw_mp3 = f"build/audio/seg_{idx:02d}.mp3"
            try:
                await edge_tts.Communicate(text, TTS_VOICE).save(raw_mp3)
                spoken_dur = probe_duration(raw_mp3)
                card_dur = round(max(4.0, spoken_dur + 0.65), 2)
                subprocess.run([
                    "ffmpeg", "-y", "-i", raw_mp3,
                    "-af", f"apad=whole_dur={card_dur:.3f}",
                    "-ar", "44100", "-ac", "2", seg_wav,
                ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                card["duration"] = card_dur
                spoken_ok = True
                print(f"Card {idx+1} TTS: {spoken_dur:.2f}s -> slot {card_dur:.2f}s")
            except Exception as e:
                print(f"Card {idx+1} TTS failed ({e}); using silence.")

        if not spoken_ok:
            subprocess.run([
                "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", f"{fallback_dur:.3f}", seg_wav,
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            card["duration"] = fallback_dur

        seg_paths.append(seg_wav)

    # Save synced durations back so renderFrame matches narration exactly
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    concat_list = "build/audio/concat.txt"
    with open(concat_list, "w", encoding="utf-8") as f:
        for p in seg_paths:
            f.write(f"file '{os.path.abspath(p)}'\n")

    narr_wav = "build/narration.wav"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list,
        "-c", "copy", narr_wav,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    mixed_wav = "build/mixed.wav"
    total_dur = sum(float(c["duration"]) for c in plan["cards"])

    if os.path.exists(bgm_path):
        fade_start = max(0.0, total_dur - 1.5)
        subprocess.run([
            "ffmpeg", "-y",
            "-i", narr_wav,
            "-stream_loop", "-1", "-i", bgm_path,
            "-filter_complex",
            f"[1:a]volume=0.10,atrim=0:{total_dur:.3f},afade=t=out:st={fade_start:.3f}:d=1.5[bg];"
            f"[0:a]volume=1.0[vo];"
            f"[vo][bg]amix=inputs=2:duration=first:dropout_transition=0,aresample=44100[out]",
            "-map", "[out]", "-ac", "2", mixed_wav,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"Mixed narration + {bgm_path} -> {mixed_wav} ({total_dur:.2f}s)")
    else:
        shutil.copyfile(narr_wav, mixed_wav)
        print(f"No {bgm_path} found; using narration only -> {mixed_wav} ({total_dur:.2f}s)")

    return mixed_wav


async def cdp_send(ws, mid, method, params=None):
    payload = {"id": mid, "method": method}
    if params:
        payload["params"] = params
    await ws.send(json.dumps(payload))
    while True:
        resp = json.loads(await ws.recv())
        if resp.get("id") == mid:
            if "error" in resp:
                raise RuntimeError(resp["error"])
            return resp.get("result", {})


async def render_format(plan_path: str, audio_path: str, out_mp4: str, width: int, height: int, port: int):
    with open(plan_path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    with open("template_scene.html", "r", encoding="utf-8") as f:
        html = f.read()

    inject = (
        f"<script>window.__PLAN__={json.dumps(plan, ensure_ascii=False)};"
        f"window.__W__={width};window.__H__={height};</script>"
    )
    html = html.replace("<script>", inject + "\n<script>", 1)
    tmp_html = f"build/page_{width}x{height}.html"
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(html)

    dur = sum(float(c.get("duration", 8.0)) for c in plan["cards"])
    total_frames = int(round(FPS * dur))

    proc = subprocess.Popen(
        [
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--disable-dev-shm-usage", f"--window-size={width},{height}",
            f"--remote-debugging-port={port}", "--allow-file-access-from-files", "about:blank",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        targets = None
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as r:
                    targets = json.loads(r.read().decode())
                if targets:
                    break
            except Exception:
                await asyncio.sleep(0.15)
        async with websockets.connect(targets[0]["webSocketDebuggerUrl"], max_size=30 * 1024 * 1024) as ws:
            mid = 1
            await cdp_send(ws, mid, "Page.enable"); mid += 1
            await cdp_send(ws, mid, "Emulation.setDeviceMetricsOverride",
                           {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False}); mid += 1
            await cdp_send(ws, mid, "Page.navigate", {"url": f"file://{os.path.abspath(tmp_html)}"}); mid += 1
            await cdp_send(ws, mid, "Runtime.evaluate", {"expression": "document.fonts.ready", "awaitPromise": True}); mid += 1
            await asyncio.sleep(0.2)

            ff_cmd = ["ffmpeg", "-y", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(FPS), "-i", "-"]
            if audio_path and os.path.exists(audio_path):
                ff_cmd += ["-i", audio_path, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-shortest"]
            ff_cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_mp4]

            t0 = time.time()
            ff = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for i in range(total_frames):
                ts = i / FPS
                expr = f"window.renderFrame({ts:.4f}); document.getElementById('c').toDataURL('image/jpeg', 0.92);"
                res = await cdp_send(ws, mid, "Runtime.evaluate", {"expression": expr, "returnByValue": True}); mid += 1
                ff.stdin.write(base64.b64decode(res["result"]["value"].split(",", 1)[1]))
            ff.stdin.close()
            ff.wait()
            qa_check(out_mp4, width, height)
            print(f"Rendered {out_mp4} ({width}x{height}) in {time.time()-t0:.1f}s")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


def qa_check(path: str, exp_w: int, exp_h: int):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "json", path,
    ]).decode()
    info = json.loads(out)["streams"][0]
    if info["width"] != exp_w or info["height"] != exp_h:
        raise RuntimeError(f"QA failed: expected {exp_w}x{exp_h}, got {info}")
    if os.path.getsize(path) < 50_000:
        raise RuntimeError(f"QA failed: output file too small: {path}")


async def main():
    os.makedirs("out", exist_ok=True)
    audio = await build_mixed_audio("build/scene_plan.json", "bgm.mp3")
    if OUTPUT_FORMAT in ("9x16", "both"):
        await render_format("build/scene_plan.json", audio, "out/explainer_9x16.mp4", 1080, 1920, 9251)
    if OUTPUT_FORMAT in ("16x9", "both"):
        await render_format("build/scene_plan.json", audio, "out/explainer_16x9.mp4", 1280, 720, 9252)


if __name__ == "__main__":
    asyncio.run(main())
