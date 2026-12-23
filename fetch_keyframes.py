import io
import json
import os
import time
import urllib.parse
import numpy as np
import requests
from PIL import Image, ImageEnhance, ImageFilter

PLAN_PATH = "build/sarbloh_plan.json"
OUT_DIR = "build/keyframes"
os.makedirs(OUT_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; SarblohDailyWorker/2.0; +https://github.com/karansharma95734-dotcom)",
}

def is_valid_image(raw: bytes) -> bool:
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        if im.width < 400 or im.height < 400:
            return False
        arr = np.asarray(im, dtype=np.float32)
        if arr.std() < 14.0:
            return False
        return True
    except Exception:
        return False

def crop_and_grade(im: Image.Image, crop_bottom_pct=0.07, look="painterly") -> Image.Image:
    # Crop bottom 7% to cleanly remove any corner watermark (e.g. pollinations.ai)
    w, h = im.size
    if crop_bottom_pct > 0:
        im = im.crop((0, 0, w, int(h * (1.0 - crop_bottom_pct))))
    # Center-crop to 9:16 portrait
    tw, th = 768, 1344
    sw, sh = im.size
    target_ratio = tw / th
    src_ratio = sw / sh
    if src_ratio > target_ratio:
        nw = int(sh * target_ratio)
        x0 = (sw - nw) // 2
        im = im.crop((x0, 0, x0 + nw, sh))
    else:
        nh = int(sw / target_ratio)
        y0 = (sh - nh) // 2
        im = im.crop((0, y0, sw, y0 + nh))
    im = im.resize((tw, th), Image.LANCZOS)

    # Subtle cohesive Sarbloh color grade
    if look == "painterly":
        im = ImageEnhance.Contrast(im).enhance(1.08)
        im = ImageEnhance.Color(im).enhance(1.06)
    elif look == "wash":
        im = ImageEnhance.Contrast(im).enhance(0.96)
        im = ImageEnhance.Color(im).enhance(0.92)
    else:
        im = ImageEnhance.Contrast(im).enhance(1.12)
        im = ImageEnhance.Color(im).enhance(1.14)
    return im

def fetch_pollinations(prompt: str, out_path: str, seed: int, look: str) -> bool:
    q = urllib.parse.quote(prompt[:620], safe="")
    attempts = [
        ("flux", 0, 75),
        ("flux", 8, 85),
        ("turbo", 10, 75),
    ]
    for i, (model, wait_s, timeout_s) in enumerate(attempts):
        if wait_s > 0:
            print(f"  [img] waiting {wait_s}s before retry ({model})...")
            time.sleep(wait_s)
        url = f"https://image.pollinations.ai/prompt/{q}?width=768&height=1344&model={model}&nologo=true&private=true&seed={seed + i * 31}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout_s)
            if r.status_code == 200 and is_valid_image(r.content):
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                im = crop_and_grade(im, crop_bottom_pct=0.07, look=look)
                im.save(out_path, "PNG")
                print(f"  [img] OK Pollinations ({model}) -> {out_path}")
                return True
            print(f"  [img] Pollinations attempt {i + 1} ({model}) HTTP {r.status_code}, bytes={len(r.content)}")
        except Exception as e:
            print(f"  [img] Pollinations attempt {i + 1} ({model}) error: {e}")
    return False

def fetch_wikimedia_pool(query_terms):
    """Fetch verified real historical paintings/photos from Wikimedia Commons as backup (NO blank circles!)."""
    found = []
    for term in query_terms:
        try:
            params = {
                "action": "query",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": f"{term} filetype:bitmap",
                "gsrlimit": "6",
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "iiurlwidth": "1200",
                "format": "json",
            }
            r = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=HEADERS, timeout=25)
            if r.status_code != 200:
                continue
            pages = r.json().get("query", {}).get("pages", {})
            for p in pages.values():
                ii = (p.get("imageinfo") or [{}])[0]
                u = ii.get("thumburl") or ii.get("url")
                if not u:
                    continue
                if any(bad in u.lower() for bad in (".svg", ".gif", "map", "flag", "logo", "icon", "diagram")):
                    continue
                if ii.get("width", 0) >= 600 and ii.get("height", 0) >= 450:
                    found.append(u)
        except Exception as e:
            print(f"  [wiki] search error ({term}): {e}")
    # Deduplicate preserving order
    return list(dict.fromkeys(found))

def main():
    with open(PLAN_PATH, "r", encoding="utf-8") as f:
        plan = json.load(f)

    look = plan.get("look", "painterly")
    base_seed = abs(hash(plan.get("story_id", "sarbloh"))) % 100000
    loc = plan.get("location", "Punjab")
    title = plan.get("title", "Punjab Sikh history")

    # Lazy-loaded backup pool from Wikimedia Commons (only fetched if Pollinations misses any scene)
    wiki_pool = None
    wiki_idx = 0
    good_paths = []

    for i, sc in enumerate(plan["scenes"]):
        idx = sc["scene"]
        out_path = os.path.join(OUT_DIR, f"scene_{idx}.png")
        print(f"[img] Fetching Scene {idx}/{len(plan['scenes'])} ({look})...")

        # Polite spacing between Pollinations requests to avoid free-tier 429 rate-limits!
        if i > 0:
            time.sleep(7.0)

        ok = fetch_pollinations(sc["image_prompt"], out_path, base_seed + idx * 19, look)

        # Backup #1: real Wikimedia Commons historical art/photo (NEVER an empty brown circle!)
        if not ok:
            if wiki_pool is None:
                wiki_pool = fetch_wikimedia_pool([
                    f"{loc} painting OR fort OR heritage",
                    f"Maharaja Ranjit Singh Lahore",
                    f"Punjab Sikh heritage architecture",
                ])
                print(f"  [wiki] loaded {len(wiki_pool)} backup historical images")
            while wiki_idx < len(wiki_pool):
                u = wiki_pool[wiki_idx]
                wiki_idx += 1
                try:
                    rr = requests.get(u, headers=HEADERS, timeout=25)
                    if rr.status_code == 200 and is_valid_image(rr.content):
                        im = Image.open(io.BytesIO(rr.content)).convert("RGB")
                        im = crop_and_grade(im, crop_bottom_pct=0.0, look=look)
                        im.save(out_path, "PNG")
                        print(f"  [img] OK Wikimedia backup -> {out_path}")
                        ok = True
                        break
                except Exception as e:
                    print(f"  [wiki] download error: {e}")

        # Backup #2: reuse an earlier real image from THIS video with a fresh atmospheric crop/tint
        if not ok and good_paths:
            src_img = Image.open(good_paths[(idx - 1) % len(good_paths)]).convert("RGB")
            sw, sh = src_img.size
            # Offset zoom crop so it looks like a distinct cinematic angle
            dx = int(sw * (0.06 if idx % 2 == 0 else 0.02))
            dy = int(sh * (0.05 if idx % 2 == 0 else 0.10))
            crop = src_img.crop((dx, dy, sw - dx // 2, sh - dy)).resize((768, 1344), Image.LANCZOS)
            crop = ImageEnhance.Brightness(crop).enhance(0.88 if idx % 2 == 0 else 1.05)
            crop.save(out_path, "PNG")
            print(f"  [img] OK cinematic re-frame from Scene {((idx - 1) % len(good_paths)) + 1}")
            ok = True

        if not ok:
            raise RuntimeError(f"Failed to obtain real artwork for Scene {idx}")

        good_paths.append(out_path)
        sc["image_path"] = out_path

    with open(PLAN_PATH, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print("[img] All 5 real keyframes ready (zero placeholder circles!).")

if __name__ == "__main__":
    main()
