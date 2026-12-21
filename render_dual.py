"""Dual-format headless Chromium renderer (9:16 YouTube Short + 16:9 YouTube)."""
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

    inject = f"<script>window.__PLAN__={json.dumps(plan, ensure_ascii=False)};window.__W__={width};window.__H__={height};</script>"
    html = html.replace("<script>", inject + "\n<script>", 1)
    tmp_html = f"build/page_{width}x{height}.html"
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(html)

    dur = sum(c.get("duration", 8.0) for c in plan["cards"])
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
                ff_cmd += ["-i", audio_path, "-c:a", "aac", "-b:a", "192k", "-shortest"]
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
        "-show_entries", "stream=width,height", "-of", "json", path
    ]).decode()
    info = json.loads(out)["streams"][0]
    if info["width"] != exp_w or info["height"] != exp_h:
        raise RuntimeError(f"QA failed: expected {exp_w}x{exp_h}, got {info}")
    if os.path.getsize(path) < 50_000:
        raise RuntimeError(f"QA failed: output file too small: {path}")


async def main():
    os.makedirs("out", exist_ok=True)
    audio = "build/mixed.wav" if os.path.exists("build/mixed.wav") else ""
    await render_format("build/scene_plan.json", audio, "out/explainer_9x16.mp4", 1080, 1920, 9251)
    await render_format("build/scene_plan.json", audio, "out/explainer_16x9.mp4", 1280, 720, 9252)


if __name__ == "__main__":
    asyncio.run(main())
