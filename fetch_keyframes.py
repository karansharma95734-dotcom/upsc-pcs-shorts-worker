import io
import json
import os
import time
import urllib.parse
import numpy as np
import requests
from PIL import Image, ImageDraw

PLAN_PATH = "build/sarbloh_plan.json"
OUT_DIR = "build/keyframes"
os.makedirs(OUT_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; SarblohDailyWorker/1.0)",
}

PALETTES = {
    "painterly": [(32, 22, 18), (94, 52, 28), (194, 128, 48), (242, 198, 108)],
    "wash": [(244, 236, 218), (218, 194, 158), (146, 128, 118), (62, 68, 92)],
    "flat": [(24, 50, 92), (192, 57, 43), (226, 168, 68), (242, 232, 204)],
}

def make_fallback_canvas(out_path: str, look: str, seed: int):
    rng = np.random.default_rng(seed)
    w, h = 768, 1344
    cols = PALETTES.get(look, PALETTES["painterly"])
    arr = np.zeros((h, w, 3), dtype=np.float32)
    yy = np.linspace(0, 1, h)[:, None]
    for c in range(3):
        grad = (
            cols[0][c] * np.clip(1 - yy * 2.0, 0, 1)
            + cols[1][c] * np.clip(1 - np.abs(yy - 0.45) * 2.2, 0, 1)
            + cols[2][c] * np.clip(1 - np.abs(yy - 0.78) * 2.5, 0, 1)
            + cols[3][c] * np.clip((yy - 0.72) * 3.0, 0, 1)
        )
        arr[..., c] = grad
    grain = rng.normal(0, 6.0, (h // 2, w // 2)).astype(np.float32)
    grain = np.array(Image.fromarray(grain + 128).resize((w, h), Image.BILINEAR)) - 128.0
    for c in range(3):
        arr[..., c] = np.clip(arr[..., c] + grain, 0, 255)
    img = Image.fromarray(arr.astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img)
    # Atmospheric arch & silhouette so fallback still looks cohesive
    arch_col = (24, 18, 14) if look != "wash" else (112, 92, 74)
    d.rectangle((0, int(h * 0.72), w, h), fill=arch_col)
    d.ellipse((w // 2 - 190, int(h * 0.34), w // 2 + 190, int(h * 0.62)), outline=cols[3], width=6)
    img.save(out_path, "PNG")

def is_valid_image(raw: bytes) -> bool:
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        if im.width < 400 or im.height < 600:
            return False
        arr = np.asarray(im, dtype=np.float32)
        if arr.std() < 12.0:
            return False
        return True
    except Exception:
        return False

def fetch_pollinations(prompt: str, out_path: str, seed: int) -> bool:
    q = urllib.parse.quote(prompt[:700], safe="")
    # Try flux first, then flux-realism, then turbo
    models = ["flux", "flux-realism", "turbo"]
    for attempt, model in enumerate(models):
        url = f"https://image.pollinations.ai/prompt/{q}?width=768&height=1344&model={model}&nologo=true&seed={seed + attempt}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=75)
            if r.status_code == 200 and is_valid_image(r.content):
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                im.save(out_path, "PNG")
                print(f"  [img] OK via Pollinations ({model}) -> {out_path} ({im.width}x{im.height})")
                return True
            print(f"  [img] attempt {attempt + 1} ({model}) HTTP {r.status_code}, len={len(r.content)}")
        except Exception as e:
            print(f"  [img] attempt {attempt + 1} ({model}) error: {e}")
        time.sleep(2.5)
    return False

def main():
    with open(PLAN_PATH, "r", encoding="utf-8") as f:
        plan = json.load(f)

    look = plan.get("look", "painterly")
    base_seed = abs(hash(plan.get("story_id", "sarbloh"))) % 100000

    for sc in plan["scenes"]:
        idx = sc["scene"]
        out_path = os.path.join(OUT_DIR, f"scene_{idx}.png")
        print(f"[img] Fetching Scene {idx}/{len(plan['scenes'])} ({look})...")
        ok = fetch_pollinations(sc["image_prompt"], out_path, base_seed + idx * 17)
        if not ok:
            print(f"  [img] Using painterly atmospheric fallback for Scene {idx}")
            make_fallback_canvas(out_path, look, base_seed + idx * 17)
        sc["image_path"] = out_path

    with open(PLAN_PATH, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print("[img] All keyframes ready.")

if __name__ == "__main__":
    main()
