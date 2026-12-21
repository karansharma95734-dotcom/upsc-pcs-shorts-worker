"""Plans a 5-card trilingual (EN / HI / PA) Prelims visual explainer via Gemini API."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from style_rotator import pick_next_style

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
MODELS = [os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"), "gemini-3.8-flash"]

DEFAULT_TOPICS = [
    "Types of Majorities in Parliament (Simple, Absolute, Effective, Special Art. 249/368/61)",
    "Money Bill (Art. 110) vs Financial Bill I & II (Art. 117)",
    "Writs under Art. 32: Prohibition vs Certiorari vs Mandamus",
    "Emergency Provisions: Art. 352 vs 356 vs 360 and Fundamental Rights",
    "President Veto Powers vs Governor Reservation (Art. 200 & 201)",
    "Parliamentary Motions: Censure vs No-Confidence vs Cut Motions",
    "Seventh Schedule: Union, State & Concurrent List Transfers (42nd Amendment)",
]


def call_gemini(prompt: str) -> dict:
    if not GEMINI_API_KEY:
        raise RuntimeError("Missing GEMINI_API_KEY secret.")
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.5},
    }
    last_err = None
    delays = [5, 12, 25]
    for model in dict.fromkeys(MODELS):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        for attempt in range(1, 4):
            req = urllib.request.Request(
                url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}
            )
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                print(f"Planned successfully with {model} (attempt {attempt})")
                return json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
            except urllib.error.HTTPError as e:
                print(f"Model {model} attempt {attempt}/3 HTTP {e.code}: {e.reason}")
                last_err = e
                if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                    wait_s = delays[attempt - 1]
                    print(f"Retrying in {wait_s}s...")
                    time.sleep(wait_s)
                    continue
                break
            except Exception as e:
                print(f"Model {model} attempt {attempt}/3 failed: {e}")
                last_err = e
                if attempt < 3:
                    wait_s = delays[attempt - 1]
                    print(f"Retrying in {wait_s}s...")
                    time.sleep(wait_s)
    raise last_err


def build_plan(topic: str, style: dict) -> dict:
    prompt = f"""Create a 5-card UPSC & Punjab PCS Prelims explainer plan for: "{topic}"
Visual theme: {style['name']} ({style['id']}).
Return strictly valid JSON:
{{
  "topic": "...",
  "yt_title": "Under-70-char punchy YouTube title with key Article",
  "yt_description": "Prelims revision summary + join UPSC_PCS_Auto on Telegram",
  "cards": [
    {{
      "kicker": "CARD 01 · SHORT TAG",
      "headline": "2-5 word title",
      "metric": "Key number or Article (e.g. 151, ART 368, 2/3)",
      "en": "One crisp accurate English takeaway (max 95 chars)",
      "hi": "Pure Hindi Devanagari translation (max 95 chars, concise)",
      "pa": "Pure Punjabi Gurmukhi script only (zero English words mixed in, max 95 chars)",
      "duration": 9.0,
      "narration": "Natural warm spoken HINDI (Devanagari script only, 16-24 words) explaining this card clearly like an experienced UPSC teacher."
    }}
  ]
}}
Create exactly 5 cards: 1 hook + 3 core contrasts/traps + 1 revision takeaway."""
    plan = call_gemini(prompt)
    plan["style"] = style
    return plan


if __name__ == "__main__":
    topic = sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip() else DEFAULT_TOPICS[0]
    style = pick_next_style(os.environ.get("FORCE_STYLE") or None)
    plan = build_plan(topic, style)
    os.makedirs("build", exist_ok=True)
    with open("build/scene_plan.json", "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print(f"Planned '{plan['topic']}' in style '{style['id']}'")
