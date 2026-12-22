"""plan_fusion.py — Rotating 108-style x 8-format x 72-topic storyboard planner.

Outputs:
- out/beats.json (read by render_fusion.py, includes dynamic style object)
- build/scene_plan.json (full legacy alias copy read by upload_youtube.py)
"""
import json
import os
import time
import urllib.error
import urllib.request

from style_catalog import pick_run_config

OUT_DIR = "out"
BUILD_DIR = "build"
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(BUILD_DIR, exist_ok=True)

OUT_JSON = os.path.join(OUT_DIR, "beats.json")
LEGACY_PLAN_JSON = os.path.join(BUILD_DIR, "scene_plan.json")

API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
RAW_TOPIC = os.environ.get("TOPIC", "AUTO").strip()

PREFERRED_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
]


def discover_models() -> list:
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={API_KEY}"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        found = []
        for m in data.get("models", []):
            methods = m.get("supportedGenerationMethods", [])
            name = m.get("name", "").replace("models/", "")
            if "generateContent" in methods and "flash" in name and "tts" not in name and "image" not in name:
                found.append(name)
        print(f"[info] Discovered live Gemini flash models: {found}")
        return found
    except Exception as e:
        print(f"[warn] Could not list models dynamically: {e}")
        return []


def call_gemini(prompt: str) -> str:
    if not API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set")

    candidates = list(PREFERRED_MODELS)
    for m in discover_models():
        if m not in candidates:
            candidates.append(m)

    errors = []
    for model in candidates:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={API_KEY}"
        )
        payload = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.78,
                "responseMimeType": "application/json",
            },
        }).encode("utf-8")

        for attempt, wait_s in enumerate((5, 12, 25), start=1):
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                print(f"[ok] Storyboard generated using model: {model}")
                return data["candidates"][0]["content"]["parts"][0]["text"]
            except urllib.error.HTTPError as e:
                body = ""
                try:
                    body = e.read().decode("utf-8", errors="ignore")[:180]
                except Exception:
                    pass
                msg = f"{model} HTTP {e.code} ({body.strip()})"
                print(f"[warn] attempt {attempt}: {msg}")
                errors.append(msg)
                if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(wait_s)
                    continue
                break
            except Exception as e:
                msg = f"{model}: {e}"
                print(f"[warn] attempt {attempt}: {msg}")
                errors.append(msg)
                if attempt < 3:
                    time.sleep(wait_s)
                    continue
                break

    raise RuntimeError("All Gemini attempts failed: " + " | ".join(errors[-4:]))


def build_prompt(cfg: dict) -> str:
    topic = cfg["topic"]
    style = cfg["style"]
    fmt = cfg["format"]
    return f"""You are a master documentary writer for Indian UPSC & Punjab PCS videos.
Create a fresh, vivid 7-beat video script using this assigned format and visual style:

TOPIC: {topic}
STORY FORMAT: {fmt['label']} ({fmt['guide']})
VISUAL ART STYLE: {style['style_name']} — {style['art_prompt']}

Return STRICT JSON matching this exact schema:
{{
  "topic": "{topic}",
  "seal_top": "short 4-char stamp e.g. 1857 or UPSC",
  "seal_bottom": "short 4-char stamp e.g. PCS or 2026",
  "youtube_title": "Catchy SEO title under 85 chars matching the topic & format (no spammy 'Battle' every time)",
  "youtube_description": "Concise 2-paragraph summary + UPSC/PCS Prelims key takeaway + hashtags",
  "instagram_caption": "Engaging short Reels caption with hashtags",
  "tags": ["UPSC", "PunjabPCS", "Prelims", "UPSC_PCS_Auto"],
  "beats": [
    {{
      "num": "01",
      "label": "Short 2-3 word English chapter title",
      "date": "SHORT TAG (max 10 chars)",
      "hi_narration": "1 crisp engaging Hindi Devanagari spoken sentence (11-17 words).",
      "hi_caption": "Ultra-short crisp Hindi Devanagari subtitle (5-9 words).",
      "mood": "calm | fire | march | storm | barrage | ash | crown",
      "image_prompt": "One concrete cinematic scene matching this beat. Style: {style['art_prompt']}",
      "kb": [1.0, 1.10, 0.5, 0.5, 0.48, 0.48]
    }}
  ]
}}

Rules:
- Exactly 7 beats following the assigned STORY FORMAT ({fmt['label']}).
- Total spoken Hindi across all 7 beats should be ~80-100 words (~40-48 seconds).
- Use historically and factually accurate UPSC/PCS Prelims details only.
- Do NOT write generic 'X vs Y comparison' copy unless the topic itself demands it.
- Every image_prompt MUST keep the assigned art style and forbid text/labels/watermarks.
"""


def main():
    cfg = pick_run_config(RAW_TOPIC)
    print(f"[rotate] Run #{cfg['run_number']} | Style: {cfg['style']['style_name']} ({cfg['style']['style_id']}) | Format: {cfg['format']['label']} | Topic: {cfg['topic']}")

    raw = call_gemini(build_prompt(cfg))
    txt = raw.strip()
    if txt.startswith("```"):
        txt = txt.split("\n", 1)[1]
        if txt.endswith("```"):
            txt = txt.rsplit("```", 1)[0]
    plan = json.loads(txt)
    if "beats" not in plan or len(plan["beats"]) < 5:
        raise ValueError("Invalid beats JSON returned by Gemini")

    # Attach style & format metadata for render_fusion.py
    plan["style"] = cfg["style"]
    plan["story_format"] = cfg["format"]
    plan["run_number"] = cfg["run_number"]

    # Populate ALL legacy key aliases expected by upload_youtube.py
    topic = cfg["topic"]
    title = str(plan.get("youtube_title") or plan.get("yt_title") or plan.get("title") or topic)[:95]
    desc = str(plan.get("youtube_description") or plan.get("yt_description") or plan.get("description") or topic)
    ig_cap = str(plan.get("instagram_caption") or plan.get("ig_caption") or plan.get("caption") or f"{title}\n\n#UPSC #PunjabPCS")
    tags = plan.get("tags") or ["UPSC", "PunjabPCS", "Prelims", "UPSC_PCS_Auto"]
    full_script = " ".join(b.get("hi_narration", "") for b in plan["beats"]).strip()

    plan["title"] = title
    plan["yt_title"] = title
    plan["youtube_title"] = title
    plan["short_title"] = title
    plan["video_title"] = title

    plan["description"] = desc
    plan["yt_desc"] = desc
    plan["yt_description"] = desc
    plan["youtube_description"] = desc
    plan["desc"] = desc
    plan["summary"] = desc

    plan["caption"] = ig_cap
    plan["ig_caption"] = ig_cap
    plan["instagram_caption"] = ig_cap
    plan["reel_caption"] = ig_cap

    plan["tags"] = tags
    plan["yt_tags"] = tags
    plan["hashtags"] = " ".join(t if str(t).startswith("#") else f"#{t}" for t in tags)
    plan["topic"] = topic
    plan["hook"] = plan["beats"][0].get("hi_narration", "")
    plan["script"] = full_script
    plan["hi_narration"] = full_script

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    with open(LEGACY_PLAN_JSON, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    print(f"Saved storyboard plan ({len(plan['beats'])} beats) -> {OUT_JSON} & {LEGACY_PLAN_JSON}")


if __name__ == "__main__":
    main()
