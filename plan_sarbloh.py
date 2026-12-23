import datetime
import json
import os
import re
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

# Pure Hindi fallback narrations keyed by story_id (zero Latin/English -> zero tofu boxes, clean Hindi TTS)
HINDI_FALLBACKS = {
    "ranjit-no-crown": [
        "एक ऐसा सम्राट जिसने पूरा पंजाब जीत लिया, पर कभी खुद को राजा नहीं कहा और न अपना चेहरा सिक्के पर छपवाया। क्यों?",
        "लाहौर जीतने के बाद महाराजा रणजीत सिंह ने नानकशाही सिक्का चलाया, जिस पर गुरुओं का नाम और देग तेग फतेह लिखा था।",
        "उन्होंने अपने शासन को सरकार ए खालसा नाम दिया और खुद को केवल खालसा पंथ का विनम्र सेवक व सिंह साहब माना।",
        "उनका लाहौर दरबार पूरी तरह धर्मनिरपेक्ष था — विदेश मंत्री फकीर अजीजुद्दीन और वजीर राजा ध्यान सिंह साथ काम करते थे।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
    "hari-singh-jamrud": [
        "जमरूद के किले में अट्ठारह सौ सैंतीस में घायल होने के बाद भी अफगान सेना कई दिनों तक हमला नहीं कर पाई। आखिर क्यों?",
        "गंभीर रूप से घायल सेनापति हरि सिंह नलवा ने अपनी शहादत की खबर दुश्मन से पूरी तरह गुप्त रखने का आदेश दिया।",
        "उनके सैनिक चुपचाप दीवारों पर डटे रहे, जबकि लाहौर से तेज रफ्तार मदद जमरूद की ओर रवाना हो चुकी थी।",
        "अफगान फौज को लगा कि पंजाब का शेर अभी किले के भीतर मौजूद है, और वे पीछे हटने को मजबूर हो गए।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
    "mai-bhago-muktsar": [
        "जब चालीस सिख आनंदपुर से लौट आए, तब एक वीरांगना ने उन्हें पंजाब की सबसे अमर लड़ाई के लिए तैयार किया।",
        "सत्रह सौ पांच में माई भागो उन चालीस योद्धाओं को लेकर खिदराना के मैदान में विशाल मुगल सेना के सामने डट गईं।",
        "तपती धूप में उन्होंने पानी के इकलौते सरोवर की रक्षा की और अंतिम सांस तक पीछे नहीं हटे।",
        "गुरु गोबिंद सिंह जी ने उन्हें चाली मुक्ते कहकर आशीर्वाद दिया, और तभी से यह भूमि श्री मुक्तसर साहिब कहलाई।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
    "jassa-singh-ahluwalia": [
        "सत्रह सौ तिरासी में सिख घुड़सवार दिल्ली की दीवारों को पार करके सीधे लाल किले के भीतर पहुंच गए।",
        "सरदार बघेल सिंह, जस्सा सिंह आहलूवालिया और जस्सा सिंह रामगढ़िया ने सभी मिसलों को एक साथ जोड़ा था।",
        "तख्त पर कब्जा करने के बजाय उन्होंने दिल्ली में पवित्र गुरुद्वारों के ऐतिहासिक स्थलों को सुरक्षित करवाया।",
        "यही शौर्य और सेवा भावना पंजाब के इतिहास की सबसे गौरवशाली पहचान बन गई।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
    "maharani-jind-kaur": [
        "अठारह सौ उनचास में चुनार किले की ऊंची दीवारों के भीतर कैद महारानी जिंद कौर ने सबको चौंका दिया।",
        "ब्रिटिश अफसरों को उनकी हिम्मत से इतना डर था कि उन्होंने महारानी को सबसे खतरनाक विद्रोही घोषित किया।",
        "एक रात वे दासी के वेश में पहरेदारों की आंखों में धूल झोंककर किले से बाहर निकल गईं।",
        "नेपाल पहुंचकर भी उन्होंने पंजाब की आज़ादी की उम्मीद और संघर्ष की लौ को कभी बुझने नहीं दिया।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
    "kartar-singh-sarabha": [
        "भगत सिंह अपनी जेब में केवल एक ही तस्वीर रखते थे — लुधियाना के एक उन्नीस साल के निडर नौजवान की।",
        "सिर्फ सत्रह साल की उम्र में करतार सिंह सराभा ने सैन फ्रांसिस्को में गदर अखबार निकालकर क्रांति की चिंगारी जलाई।",
        "वे देश लौटे और अंग्रेजी छावनियों में बड़े विद्रोह की योजना बनाने लगे ताकि पूरा हिंदुस्तान एक साथ जाग सके।",
        "लाहौर सेंट्रल जेल में उन्नीस वर्ष की उम्र में हंसते हुए शहीद होकर वे भगत सिंह के सबसे बड़े प्रेरणा स्रोत बने।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
    "sixth-river-punjab": [
        "प्राचीन नक्शों के अनुसार पंजाब हमेशा पांच नदियों की धरती नहीं था — एक छठी विशाल नदी कहीं खो चुकी है।",
        "सैटेलाइट तस्वीरों में सतलुज के समानांतर एक चौड़ी सूखी नदी की धारा आज भी साफ दिखाई देती है।",
        "हजारों साल पहले इसी घग्गर हकरा नदी के किनारे सैकड़ों हड़प्पा बस्तियां और समृद्ध शहर बसे हुए थे।",
        "मौसम और भूगर्भ में आए बदलावों ने धीरे धीरे इस नदी का हिमालयी जल सूखा दिया।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
    "qila-mubarak-bathinda": [
        "लाहौर और आगरा के किलों से भी पहले, बठिंडा के इस ऊंचे ईंटों के किले ने इतिहास के बड़े मोड़ देखे थे।",
        "करीब एक हजार साल पुराने किला मुबारक की दीवारें मैदान से एक सौ अठारह फीट ऊपर तक उठती हैं।",
        "बारह सौ चालीस के विद्रोह के बाद दिल्ली की पहली महिला शासक रजिया सुल्तान यहीं कैद रखी गई थीं।",
        "बाद में गुरु गोबिंद सिंह जी के पावन चरण भी इस ऐतिहासिक किले की भूमि पर पड़े।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
    "kohinoor-journey-lahore": [
        "लंदन के टावर पहुंचने से पहले दुनिया का सबसे प्रसिद्ध हीरा लाहौर में महाराजा रणजीत सिंह की बाजू पर चमकता था।",
        "अठारह सौ तेरह में अफगान शासक शाह शुजा ने यह अमूल्य कोहिनूर हीरा महाराजा रणजीत सिंह को सौंपा था।",
        "बड़े उत्सवों और शाही दरबार में महाराजा इसे अपने बाजूबंद पर धारण करते थे।",
        "अठारह सौ उनचास की लाहौर संधि के बाद यह हीरा पंजाब से निकलकर इंग्लैंड पहुंच गया।",
        "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
    ],
}

def pick_look(run_num: int) -> str:
    env_look = os.environ.get("SARBLOH_LOOK", "auto").strip().lower()
    if env_look in ("painterly", "wash", "flat"):
        return env_look
    utc_now = datetime.datetime.utcnow()
    ist_hour = (utc_now.hour + 5 + (1 if utc_now.minute >= 30 else 0)) % 24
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

    hi_lines = HINDI_FALLBACKS.get(story["id"])
    if not hi_lines:
        # Pure Hindi generic storytelling fallback (NO English text mixed into Devanagari!)
        hi_lines = [
            "क्या आप जानते हैं? पंजाब के इतिहास में एक ऐसा अनसुना अध्याय है जो आज भी हर किसी को हैरान कर देता है।",
            "इस ऐतिहासिक दौर में साहस, दूरदृष्टि और समर्पण ने पूरे क्षेत्र की दिशा हमेशा के लिए बदल दी।",
            "जब परिस्थितियां सबसे कठिन थीं, तब इस फैसले ने आने वाली पीढ़ियों के लिए एक नई मिसाल कायम की।",
            "यही कारण है कि आज भी इतिहास के पन्नों में इस गाथा को गर्व और सम्मान से याद किया जाता है।",
            "पंजाब के ऐसे ही अनसुने और रोमांचक इतिहास के लिए अभी फॉलो और सेव करें।",
        ]

    scenes = [
        {
            "scene": 1,
            "look_label": f"{look.upper()}  •  {era.upper()}",
            "title": short_title,
            "hi_narration": hi_lines[0],
            "image_prompt": f"Dramatic opening hero shot set at {loc} ({era}). {story['title']}. Towering historical architecture, atmospheric twilight light shafts, dignified Sikh Punjabi silhouettes, {style_suffix}",
            "sub_light": look != "wash",
            "flicker": look == "painterly",
            "cam": [1.03, 1.15, 0.50, 0.54, 0.46, 0.56],
        },
        {
            "scene": 2,
            "look_label": f"{look.upper()}  •  THE TURNING POINT",
            "title": "The Hidden Story",
            "hi_narration": hi_lines[1],
            "image_prompt": f"Close-up iconic historical artifact and dramatic period action scene representing: {f[0]} Set in {loc}, {era}. Rich period detail, {style_suffix}",
            "sub_light": look != "wash",
            "flicker": look == "painterly",
            "cam": [1.14, 1.03, 0.50, 0.48, 0.50, 0.52],
        },
        {
            "scene": 3,
            "look_label": f"{look.upper()}  •  {loc.upper()}",
            "title": "Inside the Moment",
            "hi_narration": hi_lines[2],
            "image_prompt": f"Expressive wide historical courtyard or landscape composition depicting: {f[1]} At {loc}, golden dawn haze, birds in flight, poetic negative space, {style_suffix}",
            "sub_light": look != "wash",
            "flicker": False,
            "cam": [1.04, 1.14, 0.50, 0.56, 0.48, 0.48],
        },
        {
            "scene": 4,
            "look_label": f"{look.upper()}  •  IMPACT",
            "title": "Why It Matters",
            "hi_narration": hi_lines[3],
            "image_prompt": f"Grand ensemble historical scene showing the lasting impact of: {f[2]} Period Punjabi warriors, scholars, or citizens beneath historic arches at {loc}, {style_suffix}",
            "sub_light": look != "wash",
            "flicker": look == "painterly",
            "cam": [1.03, 1.16, 0.50, 0.55, 0.50, 0.46],
        },
        {
            "scene": 5,
            "look_label": f"{look.upper()}  •  LEGACY",
            "title": era,
            "hi_narration": hi_lines[4],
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
        "location": loc,
        "youtube_title": f"{title} | Punjab History #Shorts",
        "caption": f"{title}\n\n{story['hook']}\n\n#PunjabHistory #SikhHistory #PunjabHeritage #Shorts #Reels",
        "era": era,
        "scenes": scenes,
    }

def call_gemini(story, look):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("[plan] GEMINI_API_KEY missing -> using pure Hindi fallback script")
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
  "location": "{story.get('location', 'Punjab')}",
  "youtube_title": "Catchy title under 70 chars #Shorts",
  "caption": "2-sentence intriguing Instagram/Telegram caption with 5 relevant hashtags",
  "era": "{story.get('era', 'Punjab History')}",
  "scenes": [
    {{
      "scene": 1,
      "look_label": "{look.upper()}  •  SHORT TAG",
      "title": "3-4 Word English Title",
      "hi_narration": "1 crisp intriguing Hindi sentence strictly in Devanagari ONLY (ZERO English letters or digits, spell years in Hindi words, 14-24 words)",
      "image_prompt": "Detailed visual prompt for this specific scene ending with the exact style rules (no text, no watermark, vertical 9:16)",
      "sub_light": true
    }}
  ]
}}
Create EXACTLY 5 scenes: Hook, Artifact/Context, Turning Point, Payoff, Serene Legacy + Follow CTA."""

    for model in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        try:
            r = requests.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.7}},
                timeout=45,
            )
            if r.status_code != 200:
                print(f"[plan] {model} HTTP {r.status_code}: {r.text[:220]}")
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
                    sc["sub_light"] = True if i == 4 else (look != "wash")
                    if "no text" not in sc.get("image_prompt", "").lower():
                        sc["image_prompt"] = sc.get("image_prompt", "") + " " + style_suffix
                data["location"] = story.get("location", "Punjab")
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
        print("[plan] Using pure Hindi built-in 5-scene fallback script")
        plan = build_fallback_plan(story, look)

    with open(OUT_PLAN, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print(f"[plan] Saved -> {OUT_PLAN}")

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
