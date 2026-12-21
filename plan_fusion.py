"""plan_fusion.py — Generate a 7-beat second-person narrative storyboard JSON
for the 5-skill fusion UPSC/PCS illustrated ink-wash video worker.

Outputs:
- out/beats.json (read by render_fusion.py)
- build/scene_plan.json (full legacy alias copy read by upload_youtube.py)

Uses GEMINI_API_KEY with retry/backoff and automatic model-list fallback so
deprecated/404 model IDs never break the GitHub Actions run.
"""
import json
import os
import time
import urllib.error
import urllib.request

OUT_DIR = "out"
BUILD_DIR = "build"
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(BUILD_DIR, exist_ok=True)

OUT_JSON = os.path.join(OUT_DIR, "beats.json")
LEGACY_PLAN_JSON = os.path.join(BUILD_DIR, "scene_plan.json")

API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TOPIC = os.environ.get("TOPIC", "1857 Revolt and British Retaliation").strip()

PREFERRED_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
]

STYLE_LOCK = (
    "Hand-drawn 2D illustrated comic art style inspired by Japanese ink-wash sumi-e "
    "and educational history explainer cartoons, thick clean dark ink outlines, "
    "muted warm watercolor earth tones on textured aged parchment paper, expressive "
    "stylized figures, zero text, zero labels, zero speech bubbles, zero watermarks."
)


def discover_models() -> list:
    """Query Gemini ListModels endpoint to find live generateContent flash models."""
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
                "temperature": 0.7,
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


def build_prompt(topic: str) -> str:
    return f"""You are a master documentary scriptwriter for Indian UPSC & Punjab PCS history videos.
Create a gripping, second-person ("इमेजिन करो..." style) 7-beat illustrated ink-wash story script for:
TOPIC: {topic}

Return STRICT JSON matching this exact schema:
{{
  "topic": "{topic}",
  "seal_top": "short 4-char stamp e.g. 1857",
  "seal_bottom": "short 4-char stamp e.g. 1858",
  "youtube_title": "Catchy SEO title under 85 chars with Hindi+English hook",
  "youtube_description": "Concise 2-paragraph summary + UPSC Prelims note + hashtags",
  "instagram_caption": "Engaging short Reels caption with hashtags",
  "tags": ["UPSC", "PunjabPCS", "History", "Prelims", "UPSC_PCS_Auto"],
  "beats": [
    {{
      "num": "01",
      "label": "Short 2-3 word English chapter title",
      "date": "SHORT TAG (max 10 chars, e.g. MAY 1857)",
      "hi_narration": "1 concise dramatic Hindi Devanagari spoken sentence (12-18 words).",
      "hi_caption": "Ultra-short crisp Hindi Devanagari subtitle (6-10 words).",
      "mood": "calm | fire | march | storm | barrage | ash | crown",
      "image_prompt": "One concrete cinematic scene matching the beat. Start with: {STYLE_LOCK}",
      "kb": [1.0, 1.09, 0.5, 0.5, 0.48, 0.5]
    }}
  ]
}}

Rules:
- Exactly 7 beats telling a clear beginning -> rising action -> climax -> aftermath -> legacy story arc.
- Beat 1 MUST hook the viewer in second person ("इमेजिन करो...").
- Total spoken Hindi across all 7 beats should be ~85-105 words (~40-50 seconds).
- Use historically accurate UPSC Prelims facts only; no fabrication.
- Every image_prompt MUST include zero text/labels/watermarks and keep the locked style verbatim.
"""


def main():
    raw = call_gemini(build_prompt(TOPIC))
    txt = raw.strip()
    if txt.startswith("```"):
        txt = txt.split("\n", 1)[1]
        if txt.endswith("```"):
            txt = txt.rsplit("```", 1)[0]
    plan = json.loads(txt)
    if "beats" not in plan or len(plan["beats"]) < 5:
        raise ValueError("Invalid beats JSON returned by Gemini")

    # Populate ALL legacy key aliases expected by existing upload_youtube.py
    title = str(plan.get("youtube_title") or plan.get("yt_title") or plan.get("title") or TOPIC)[:95]
    desc = str(plan.get("youtube_description") or plan.get("yt_description") or plan.get("description") or TOPIC)
    ig_cap = str(plan.get("instagram_caption") or plan.get("ig_caption") or plan.get("caption") or f"{title}\n\n#UPSC #PunjabPCS")
    tags = plan.get("tags") or plan.get("yt_tags") or ["UPSC", "PunjabPCS", "History", "Prelims", "UPSC_PCS_Auto"]
    full_script = " ".join(b.get("hi_narration", "") for b in plan["beats"]).strip()

    # Title aliases
    plan["title"] = title
    plan["yt_title"] = title
    plan["youtube_title"] = title
    plan["short_title"] = title
    plan["video_title"] = title

    # Description aliases
    plan["description"] = desc
    plan["yt_desc"] = desc
    plan["yt_description"] = desc
    plan["youtube_description"] = desc
    plan["desc"] = desc
    plan["summary"] = desc

    # Instagram caption aliases
    plan["caption"] = ig_cap
    plan["ig_caption"] = ig_cap
    plan["instagram_caption"] = ig_cap
    plan["reel_caption"] = ig_cap

    # Tag & script aliases
    plan["tags"] = tags
    plan["yt_tags"] = tags
    plan["hashtags"] = " ".join(t if str(t).startswith("#") else f"#{t}" for t in tags)
    plan["topic"] = plan.get("topic") or TOPIC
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
