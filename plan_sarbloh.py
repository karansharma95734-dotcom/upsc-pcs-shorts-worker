import datetime
import json
import os
import re
import sys
import requests

BUILD_DIR = "build"
QUEUE_PATH = "story_queue.json"
OUT_PLAN = os.path.join(BUILD_DIR, "sarbloh_plan.json")
os.makedirs(BUILD_DIR, exist_ok=True)

LOOK_STYLES = {
    "painterly": (
        "19th century classical oil painting in the style of August Schoefft Court of Lahore, "
        "vertical 9:16 dramatic cinematic composition, warm golden diya lamplight and deep burnt umber chiaroscuro shadows, "
        "visible impasto oil brushstrokes, museum-grade historical painting, atmospheric dust motes, "
        "strictly no text, no letters, no watermark, no frame."
    ),
    "wash": (
        "Expressive 19th century ink and watercolour wash painting inspired by William Carpenter 1854, "
        "vertical 9:16 composition on textured warm cream cotton paper, loose sepia ink outlines, "
        "luminous transparent amber, rose, and pale indigo washes bleeding into paper, atmospheric serene depth, "
        "strictly no text, no letters, no watermark, no border frame."
    ),
    "flat": (
        "Bold vertical 9:16 woodblock print illustration inspired by Katsushika Hokusai ukiyoe prints ca. 1830 "
        "blended with historic Sikh Punjab royal motifs, flat matte mineral pigments in Prussian indigo, vermilion red, "
        "ochre gold, and warm cream washi paper grain, crisp black sumi ink keylines, bold graphic rays and stylized waves or clouds, "
        "strictly no text, no letters, no numbers, no watermark, no border."
    ),
}

def pick_look(run_num: int) -> str:
    env_look = os.environ.get("SARBLOH_LOOK", "auto").strip().lower()
    if env_look in ("painterly", "wash", "flat"):
        return env_look
    # Auto-match to IST time slot: 09:15 (painterly), 14:15 (wash), 19:45 (flat)
    utc_hour = datetime.datetime.utcnow().hour
    ist_hour = (utc_hour + 5 + (1 if datetime.datetime.utcnow().minute >= 30 else 0)) % 24
    if 6 <= ist_hour < 12:
        return "painterly"
    if 12 <= ist_hour < 17:
        return "wash"
    if 17 <= ist_hour < 23:
        return "flat"
    return ["painterly", "wash", "flat"][run_num % 3]

def pick_story(queue, look: str, run_num: int, custom_topic: str):
    if custom_topic and custom_topic.strip().upper() != "AUTO":
        t = custom_topic.strip()
        return {
            "id": re.sub(r"[^a-z0-9]+", "-", t.lower())[:36].strip("-"),
            "look": look,
            "title": t[:58],
            "hook": f"Discover the dramatic hidden story behind {t}.",
            "era": "Punjab History",
            "location": "Punjab",
            "facts": [
                f"{t} shaped a defining chapter in Punjab's political and cultural history.",
                "Behind the famous headline lies a sharp turning point in leadership and identity.",
                "Remember the exact timeline, key site, and lasting legacy for Punjab heritage.",
            ],
        }
    pool = [s for s in queue if s.get("look") == look] or queue
    day_of_year = datetime.datetime.utcnow().timetuple().tm_yday
    idx = (day_of_year + run_num) % len(pool)
    return pool[idx]

def build_fallback_plan(story, look):
    f = story.get("facts", ["", "", ""])
    while len(f) < 3:
        f.append(story["hook"])
    style_suffix = LOOK_STYLES[look]
    era = story.get("era", "Punjab History")
    loc = story.get("location", "Punjab")
    title = story["title"]
    short_title = " ".join(title.split()[:4])

    scenes = [
        {
            "scene": 1,
            "look_label": f"{look.upper()}  •  {era.upper()}",
            "title": short_title,
            "hi_narration": f"क्या आप जानते हैं? {story['hook']}",
            "image_prompt": f"Dramatic opening hero shot set at {loc} ({era}). {story['title']}. Towering historical architecture, atmospheric twilight light shafts, dignified Sikh Punjabi silhouettes, {style_suffix}",
            "sub_light": look != "wash",
            "flicker": look == "painterly",
            "cam": [1.03, 1.15, 0.50, 0.54, 0.46, 0.56],
        },
        {
            "scene": 2,
            "look_label": f"{look.upper()}  •  THE TURNING POINT",
            "title": "The Hidden Story",
            "hi_narration": f"इतिहास के पन्नों के अनुसार, {f[0]}",
            "image_prompt": f"Close-up iconic artifact and dramatic historical action scene representing: {f[0]} Set in {loc}, {era}. Rich period detail, {style_suffix}",
            "sub_light": look != "wash",
            "flicker": look == "painterly",
            "cam": [1.14, 1.03, 0.50, 0.48, 0.50, 0.52],
        },
        {
            "scene": 3,
            "look_label": f"{look.upper()}  •  {loc.upper()}",
            "title": "Inside the Moment",
            "hi_narration": f"सबसे चौंकाने वाली बात यह थी कि {f[1]}",
            "image_prompt": f"Expressive wide historical courtyard or landscape composition depicting: {f[1]} At {loc}, golden dawn haze, birds in flight, poetic negative space, {style_suffix}",
            "sub_light": look != "wash",
            "flicker": False,
            "cam": [1.04, 1.14, 0.50, 0.56, 0.48, 0.48],
        },
        {
            "scene": 4,
            "look_label": f"{look.upper()}  •  IMPACT",
            "title": "Why It Matters",
            "hi_narration": f"यही वजह है कि {f[2]}",
            "image_prompt": f"Grand ensemble historical scene showing the lasting impact of: {f[2]} Period Punjabi warriors, scholars, or citizens beneath historic arches at {loc}, {style_suffix}",
            "sub_light": look != "wash",
            "flicker": look == "painterly",
            "cam": [1.03, 1.16, 0.50, 0.55, 0.50, 0.46],
        },
        {
            "scene": 5,
            "look_label": f"{look.upper()}  •  LEGACY",
            "title": era,
            "hi_narration": "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
            "image_prompt": f"Serene atmospheric twilight silhouette of {loc} reflected in calm water under a deep indigo and burnt saffron sky with birds soaring across the upper sky, ample quiet upper space for closing title, {style_suffix}",
            "sub_light": True,
            "flicker": False,
            "cam": [1.12, 1.02, 0.50, 0.55, 0.50, 0.48],
        },
    ]
    return {
        "story_id": story["id"],
        "look": look,
        "title": title,
        "youtube_title": f"{title} | Punjab History #Shorts",
        "caption": f"{title}\n\n{story['hook']}\n\n#PunjabHistory #SikhHistory #PunjabHeritage #Shorts #Reels",
        "era": era,
        "scenes": scenes,
    }

def call_gemini(story, look):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    style_suffix = LOOK_STYLES[look]
    prompt = f"""You are a master documentary writer for a viral 50-second vertical 9:16 Sikh & Punjab History Reels channel inspired by Sarbloh Dev.
Story title: {story['title']}
Era & place: {story.get('era', 'Punjab')} — {story.get('location', 'Punjab')}
Hook: {story['hook']}
Verified facts: {json.dumps(story.get('facts', []), ensure_ascii=False)}
Visual style for ALL 5 images: {look} — {style_suffix}

Return STRICT JSON ONLY (no markdown fences) with this exact schema:
{{
  "story_id": "{story['id']}",
  "look": "{look}",
  "title": "{story['title']}",
  "youtube_title": "Catchy title under 70 chars #Shorts",
  "caption": "2-sentence intriguing Instagram/Telegram caption with 5 relevant hashtags",
  "era": "{story.get('era', 'Punjab History')}",
  "scenes": [
    {{
      "scene": 1,
      "look_label": "{look.upper()}  •  SHORT TAG",
      "title": "3-4 Word English Title",
      "hi_narration": "1 crisp intriguing Hindi sentence in Devanagari ONLY (no English letters/digits, 14-24 words)",
      "image_prompt": "Detailed visual prompt for this specific scene ending with the exact style rules (no text, no watermark, vertical 9:16)",
      "sub_light": true
    }}
  ]
}}
Create EXACTLY 5 scenes:
1. Hook (scroll-stopping mystery/question)
2. Historical context / artifact reveal
3. Dramatic turning point
4. Payoff / significance
5. Serene legacy close + quick follow CTA (with twilight silhouette & calm upper sky).
Keep every hi_narration strictly pure Hindi Devanagari for clean TTS & font rendering."""

    for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        try:
            r = requests.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.7}},
                timeout=40,
            )
            if r.status_code != 200:
                print(f"[plan] {model} HTTP {r.status_code}")
                continue
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S).strip()
            data = json.loads(txt)
            if isinstance(data.get("scenes"), list) and len(data["scenes"]) == 5:
                cams = [
                    [1.03, 1.15, 0.50, 0.54, 0.46, 0.56],
                    [1.14, 1.03, 0.50, 0.48, 0.50, 0.52],
                    [1.04, 1.14, 0.50, 0.56, 0.48, 0.48],
                    [1.03, 1.16, 0.50, 0.55, 0.50, 0.46],
                    [1.12, 1.02, 0.50, 0.55, 0.50, 0.48],
                ]
                for i, sc in enumerate(data["scenes"]):
                    sc["scene"] = i + 1
                    sc["cam"] = cams[i]
                    sc["flicker"] = (look == "painterly" and i in (0, 3))
                    if i == 4:
                        sc["sub_light"] = True
                    elif look == "wash":
                        sc["sub_light"] = False
                    else:
                        sc["sub_light"] = True
                    if "no text" not in sc.get("image_prompt", "").lower():
                        sc["image_prompt"] = sc.get("image_prompt", "") + " " + style_suffix
                print(f"[plan] Generated via {model}")
                return data
        except Exception as e:
            print(f"[plan] {model} error: {e}")
    return None

def main():
    run_num = int(os.environ.get("GITHUB_RUN_NUMBER", "1") or "1")
    custom_topic = os.environ.get("SARBLOH_TOPIC", "AUTO")
    look = pick_look(run_num)

    with open(QUEUE_PATH, "r", encoding="utf-8") as f:
        queue = json.load(f)

    story = pick_story(queue, look, run_num, custom_topic)
    print(f"[plan] Run #{run_num} | Look={look} | Story={story['id']} ({story['title']})")

    plan = call_gemini(story, look)
    if not plan:
        print("[plan] Using built-in 5-scene fallback script")
        plan = build_fallback_plan(story, look)

    with open(OUT_PLAN, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print(f"[plan] Saved -> {OUT_PLAN}")

    # Also write metadata.json for downstream uploaders
    meta = {
        "title": plan.get("youtube_title", story["title"]),
        "caption": plan.get("caption", story["hook"]),
        "look": look,
        "story_id": story["id"],
    }
    with open(os.path.join(BUILD_DIR, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
