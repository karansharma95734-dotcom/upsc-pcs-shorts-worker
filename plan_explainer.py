"""Plans a 5-card bilingual Prelims visual explainer via Gemini API."""
import json
import os
import sys
import urllib.request
from style_rotator import pick_next_style

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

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
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={GEMINI_API_KEY}"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.5},
    }
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return json.loads(data["candidates"][0]["content"]["parts"][0]["text"])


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
      "en": "One crisp accurate English takeaway (max 110 chars)",
      "pa": "Accurate Punjabi Gurmukhi translation",
      "duration": 9.0,
      "narration": "Natural spoken voiceover sentence (15-24 words)."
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
