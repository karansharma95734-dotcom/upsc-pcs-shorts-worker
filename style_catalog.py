"""style_catalog.py — 108 Unique Visual Styles x 8 Story Formats x 72 UPSC/PCS Topics.

Every GitHub Actions run automatically rotates style, storytelling format, and
(when TOPIC is empty or 'AUTO') topic using GITHUB_RUN_NUMBER + coprime strides
so consecutive videos NEVER look or read alike.
"""
import colorsys
import hashlib
import os

# 9 Core Art & Layout Families inspired by Opuscar, Motion Canvas, Remocn,
# HyperFrames, and Tesseract editorial archetypes
FAMILIES = [
    {
        "id": "ukiyo_sumi",
        "name": "Ukiyo-e Sumi-e Ink Wash",
        "frame": "double_gold",
        "transition": "whip_wipe",
        "caption_skin": "frosted_pill",
        "art_prompt": "Japanese sumi-e ink-wash and ukiyo-e woodblock illustration, expressive dark brush outlines, soft watercolor washes on aged textured washi paper, dramatic negative space, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Serif", Georgia, serif',
    },
    {
        "id": "comic_explainer",
        "name": "Bright Comic Map & Metaphor",
        "frame": "bold_poster",
        "transition": "zoom_punch",
        "caption_skin": "poster_block",
        "art_prompt": "Bright hand-drawn 2D educational history comic illustration like OverSimplified and Infographics Show, crisp thick black ink outlines, flat expressive stick-limb characters, vibrant muted earth tones, parchment maps, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Sans", Arial, sans-serif',
    },
    {
        "id": "impasto_oil",
        "name": "Impasto Oil Painting",
        "frame": "double_gold",
        "transition": "ink_fade",
        "caption_skin": "underline_editorial",
        "art_prompt": "Dramatic thick impasto oil painting with visible palette-knife brushstrokes, chiaroscuro golden lighting, museum-grade historical canvas texture, painterly atmosphere, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Serif", Georgia, serif',
    },
    {
        "id": "blueprint_cad",
        "name": "Architectural Blueprint Teardown",
        "frame": "blueprint_ticks",
        "transition": "curtain_split",
        "caption_skin": "mono_hud",
        "art_prompt": "Clean technical architectural blueprint and cross-section diagram illustration, crisp vector linework on deep slate drafting paper, subtle grid lines, exploded structural perspective, high-contrast scientific explainer art, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Mono", ui-monospace, monospace',
    },
    {
        "id": "satellite_brief",
        "name": "Satellite Terrain Briefing",
        "frame": "editorial_grid",
        "transition": "curtain_split",
        "caption_skin": "mono_hud",
        "art_prompt": "High-altitude editorial satellite cartography and topographic relief map illustration, crisp contour lines, moody tactical lighting, subtle mountain shadows, geographical documentary visual, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Mono", ui-monospace, monospace',
    },
    {
        "id": "risograph_retro",
        "name": "Risograph Vintage Poster",
        "frame": "bold_poster",
        "transition": "whip_wipe",
        "caption_skin": "poster_block",
        "art_prompt": "Vintage mid-century risograph screenprint poster art, halftone grain texture, bold limited-color duotone ink layers, crisp geometric shapes, nostalgic editorial magazine illustration, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Sans", Arial, sans-serif',
    },
    {
        "id": "watercolor_atlas",
        "name": "Watercolor Botanical Atlas",
        "frame": "minimal_zen",
        "transition": "ink_fade",
        "caption_skin": "underline_editorial",
        "art_prompt": "Delicate museum watercolor atlas illustration on cold-press cotton paper, fine sepia ink pen contours, translucent layered pigment washes, gentle luminous lighting, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Serif", Georgia, serif',
    },
    {
        "id": "noir_archive",
        "name": "Noir Documentary Stills",
        "frame": "film_strip",
        "transition": "ink_fade",
        "caption_skin": "frosted_pill",
        "art_prompt": "Moody monochrome noir archival illustration with silver-gelatin film grain, stark shafts of light and deep charcoal shadows, single subtle crimson accent, cinematic historical documentary frame, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Serif", Georgia, serif',
    },
    {
        "id": "swiss_kinetic",
        "name": "Kinetic Swiss Editorial",
        "frame": "editorial_grid",
        "transition": "zoom_punch",
        "caption_skin": "mono_hud",
        "art_prompt": "Clean Swiss modernist editorial collage illustration, bold Bauhaus geometric forms, crisp flat shadows, balanced asymmetric composition, refined matte magazine print look, zero text, zero labels, zero watermarks.",
        "font_title": '"Liberation Sans", Arial, sans-serif',
    },
]


def _hex(h, s, v):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return "#{:02X}{:02X}{:02X}".format(int(r * 255), int(g * 255), int(b * 255))


def build_108_styles() -> list:
    """Generate 108 unique style presets (9 families x 12 golden-angle palettes)."""
    styles = []
    golden = 0.618033988749895
    idx = 0
    for f_idx, fam in enumerate(FAMILIES):
        for v_idx in range(12):
            hue = (f_idx * 0.11 + v_idx * golden) % 1.0
            is_light = (v_idx % 3 == 1) and fam["id"] != "noir_archive"
            if fam["id"] == "noir_archive":
                top = "#121214"
                mid = "#2E2E32"
                bot = "#8C8C90"
                accent = _hex((0.02 + v_idx * 0.08) % 1.0, 0.72, 0.85)
                sun = "#EDEDEA"
            elif fam["id"] == "blueprint_cad":
                top = _hex(0.58 + v_idx * 0.01, 0.62, 0.16)
                mid = _hex(0.58 + v_idx * 0.01, 0.56, 0.28)
                bot = _hex(0.56 + v_idx * 0.01, 0.42, 0.44)
                accent = _hex((hue + 0.12) % 1.0, 0.75, 0.94)
                sun = "#D9F0FF"
            elif is_light:
                top = _hex(hue, 0.24, 0.82)
                mid = _hex((hue + 0.04) % 1.0, 0.18, 0.90)
                bot = _hex((hue + 0.08) % 1.0, 0.22, 0.74)
                accent = _hex((hue + 0.52) % 1.0, 0.76, 0.72)
                sun = _hex((hue + 0.08) % 1.0, 0.52, 0.96)
            else:
                top = _hex(hue, 0.42, 0.17)
                mid = _hex((hue + 0.05) % 1.0, 0.36, 0.32)
                bot = _hex((hue + 0.10) % 1.0, 0.26, 0.68)
                accent = _hex((hue + 0.48) % 1.0, 0.78, 0.88)
                sun = _hex((hue + 0.09) % 1.0, 0.45, 0.95)

            styles.append({
                "style_id": f"{fam['id']}_{v_idx + 1:02d}",
                "style_name": f"{fam['name']} #{v_idx + 1}",
                "family": fam["id"],
                "frame": fam["frame"],
                "transition": fam["transition"],
                "caption_skin": fam["caption_skin"],
                "font_title": fam["font_title"],
                "art_prompt": fam["art_prompt"],
                "is_light": is_light,
                "palette": {
                    "top": top,
                    "mid": mid,
                    "bot": bot,
                    "accent": accent,
                    "sun": sun,
                    "text": "#181614" if is_light else "#F7F0E4",
                    "scrim": "rgba(245,239,228,0.86)" if is_light else "rgba(14,12,10,0.84)",
                },
            })
            idx += 1
    return styles


STYLES_108 = build_108_styles()

# 8 Distinct Storytelling / Video Formats (NOT just X vs Y comparisons!)
FORMATS_8 = [
    {
        "id": "story_2nd_person",
        "label": "2nd-Person Historical Immersion",
        "guide": "Open Beat 1 directly in second person ('इमेजिन करो...'). Immerse the viewer inside the moment with sensory details (sound, weather, tension) leading to the key historical turning point and UPSC takeaway.",
    },
    {
        "id": "mystery_unpacked",
        "label": "Mystery & Myth-Buster",
        "guide": "Open with a surprising paradox or common misconception ('ज़्यादातर छात्र यह गलत समझते हैं...'). Unpack clues step by step and reveal the real reason in Beat 6.",
    },
    {
        "id": "timeline_epic",
        "label": "Chronological Epic",
        "guide": "Fast, dramatic chronological chain from the first spark to the final legacy across 7 dated milestones. Every beat advances the clock.",
    },
    {
        "id": "map_campaign",
        "label": "Strategic Map & Geography",
        "guide": "Focus on terrain, rivers, mountain passes, borders, or trade routes explaining how geography decided the outcome.",
    },
    {
        "id": "explainer_mechanism",
        "label": "How It Actually Works (Mechanism)",
        "guide": "Explain the step-by-step chain reaction (cause -> pressure -> trigger -> consequence) visually without boring definitions.",
    },
    {
        "id": "prelims_5_traps",
        "label": "Prelims Exam Traps",
        "guide": "Highlight the exact 5 subtle traps examiners plant in UPSC/Punjab PCS MCQs on this topic, closing with a crisp memory hook.",
    },
    {
        "id": "case_verdict",
        "label": "Landmark Judgment / Policy Drama",
        "guide": "Frame the story as a courtroom or Parliament showdown: the crisis -> the clash -> the verdict -> how it protects citizens today.",
    },
    {
        "id": "bio_portrait",
        "label": "Biographical Turning Point",
        "guide": "Spotlight one defining crisis or decision in the historical figure's life that changed India or Punjab forever.",
    },
]

# 72 Diverse Topics across History, Punjab Heritage, Polity, Geography,
# Economy, Environment, and Science (NO repetitive GI-tag comparisons!)
TOPICS_72 = [
    # History & 1857 / Freedom Struggle
    "1857 Revolt in Meerut and Delhi Retaliation",
    "Battle of Plassey 1757: The Betrayal That Changed India",
    "Battle of Buxar 1764 and Diwani Rights",
    "Quit India Movement 1942: Underground Radio & Usha Mehta",
    "Dandi March 1930: Why Salt Broke the British Empire",
    "Jallianwala Bagh 1919 and the Udham Singh Revenge Story",
    "Partition of Bengal 1905 and the Swadeshi Spark",
    "Kakori Train Action 1925: Revolutionaries on Trial",
    "INA and Subhas Chandra Bose: The March Toward Imphal",
    "Champaran Satyagraha 1917: Gandhi's First Test in India",
    "Indus Valley Civilization: How Harappan Drainage Beat Modern Cities",
    "Ashoka After Kalinga: From Conqueror to Dhamma",
    "Battle of Panipat 1526: How Babur's Cannons Ended the Sultanate",
    "Maratha Guerrilla Warfare: Shivaji's Sahyadri Strategy",
    "Chola Navy: How South India Ruled the Bay of Bengal",
    # Punjab & Sikh Heritage
    "Hari Singh Nalwa and the Battle of Jamrud 1837",
    "Maharaja Ranjit Singh: How He Built the Sikh Empire Army",
    "Battle of Saragarhi 1897: 21 Sikhs Against 10,000",
    "Ghadar Movement 1913: From San Francisco to Punjab",
    "Komagata Maru Incident 1914: Voyage of Resistance",
    "Bhagat Singh and the Central Assembly Bombing 1929",
    "Kuka Movement (Namdhari) and Ram Singh's Boycott",
    "Sikh Misls: How 12 Confederacies United Punjab",
    "Battle of Chamkaur 1704: Courage Against Impossible Odds",
    "Green Revolution in Punjab: Miracle and Groundwater Cost",
    "Anandpur Sahib Resolution and Centre-State Debates",
    "Banda Singh Bahadur: First Sikh Land Reforms",
    "Treaty of Amritsar 1809: Why Ranjit Singh Drew the Sutlej Line",
    # Polity & Landmark Judgments
    "Kesavananda Bharati 1973: The Basic Structure Miracle",
    "Maneka Gandhi Case 1978: Redefining Right to Life (Art 21)",
    "Puttaswamy Judgment 2017: How Privacy Became a Fundamental Right",
    "Emergency 1975 and the 42nd vs 44th Amendments",
    "Article 32: Why Ambedkar Called It the Heart and Soul",
    "Anti-Defection Law (10th Schedule): Why MLAs Switch Parties",
    "Money Bill vs Finance Bill: The Rajya Sabha Power Struggle",
    "Collegium System: Who Actually Appoints Supreme Court Judges",
    "Gram Sabha & 73rd Amendment: India's Village Democracy",
    "Uniform Civil Code (Article 44): Historical Debates",
    "Governor's Discretionary Powers Under Article 163",
    "Writ Jurisdiction: Habeas Corpus to Quo Warranto Explained",
    # Geography & Climate
    "Indian Monsoon Mechanism: Why June Changes Everything",
    "El Nino vs La Nina: How Pacific Water Controls Indian Harvests",
    "Western Disturbances: How Punjab Gets Winter Rain",
    "Why the Himalayas Are Still Rising Every Year",
    "Indus Waters Treaty 1960: The Six-River Formula",
    "Suez Canal & Red Sea Chokepoint: Global Trade Lifeline",
    "Coral Bleaching: How Warm Oceans Kill Living Reefs",
    "Ring of Fire: Why Earthquakes & Volcanoes Cluster Around the Pacific",
    "Jet Streams and Heatwaves Over North India",
    "Sutlej-Yamuna Link (SYL): Geography and Dispute Timeline",
    # Economy & Institutions
    "1991 Economic Crisis: 47 Tonnes of Gold & LPG Reforms",
    "How RBI Controls Inflation Using the Repo Rate",
    "Demonetisation 1978 vs 2016: Historical Context",
    "UPI Revolution: How India Built Real-Time Digital Cash",
    "MSP Formula Explained: A2, A2+FL and C2",
    "Stagflation: Why Rising Prices + Rising Unemployment Trap Economies",
    "Finance Commission: How Taxes Flow From Centre to States",
    "Sovereign Wealth Funds vs Foreign Exchange Reserves",
    "Balance of Payments: Current Account vs Capital Account",
    # Environment & Science
    "Project Tiger 1973: How India Saved Its Apex Predator",
    "Ramsar Wetlands of Punjab: Harike, Kanjli & Ropar",
    "Stubble Burning Science: PM2.5, Inversion Layer & Delhi Smog",
    "ISRO Mangalyaan 2014: Reaching Mars on a Tight Budget",
    "Chandrayaan-3 South Pole Landing: Why Water Ice Matters",
    "CRISPR Gene Editing: Editing DNA Like Word Text",
    "Quantum Computing Basics: Qubits vs Classical Bits",
    "Green Hydrogen: Why Electrolysis Could Replace Diesel",
    "Montreal Protocol 1987: How the World Healed the Ozone Hole",
    "Carbon Credits & Net Zero 2070: India's Energy Transition",
    "Microplastics in the Food Chain: From Oceans to Blood",
    "UPI Offline & CBDC e-Rupee: How Digital Currency Works",
    "Semiconductor Supply Chain: Why Tiny Chips Decide Superpowers",
]


def pick_run_config(user_topic: str = "", run_number: int = 0) -> dict:
    """Deterministically rotate across 108 styles x 8 formats x 72 topics."""
    if not run_number:
        env_rn = os.environ.get("GITHUB_RUN_NUMBER", "").strip()
        if env_rn.isdigit():
            run_number = int(env_rn)
        else:
            seed_str = f"{os.environ.get('GITHUB_RUN_ID', '')}-{user_topic}"
            run_number = int(hashlib.md5(seed_str.encode()).hexdigest(), 16) % 10000

    # Coprime strides guarantee non-repeating combinations across runs
    style = STYLES_108[(run_number * 7) % len(STYLES_108)]
    fmt = FORMATS_8[(run_number * 3) % len(FORMATS_8)]
    topic_clean = (user_topic or "").strip()
    if not topic_clean or topic_clean.upper() in ("AUTO", "RANDOM", "ROTATE"):
        topic_clean = TOPICS_72[(run_number * 5) % len(TOPICS_72)]

    return {
        "run_number": run_number,
        "topic": topic_clean,
        "style": style,
        "format": fmt,
    }


if __name__ == "__main__":
    print(f"Loaded {len(STYLES_108)} styles, {len(FORMATS_8)} formats, {len(TOPICS_72)} topics.")
    for r in range(1, 6):
        c = pick_run_config("AUTO", run_number=r)
        print(f"Run {r}: [{c['style']['style_id']}] ({c['format']['id']}) -> {c['topic']}")
