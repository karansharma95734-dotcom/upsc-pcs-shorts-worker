"""No-repeat style rotator across 12 distinct lemo-opuscar visual themes."""
import json
import os
import random
from datetime import datetime, timezone

HISTORY_PATH = os.environ.get("STYLE_HISTORY_PATH", "style_history.json")

STYLES = [
    {"id": "dark-keynote", "name": "Dark Tech Keynote", "bg": "#090C11", "surface": "#141A24", "floor": "#0F141D", "ink": "#F8FAFC", "muted": "#94A3B8", "accent": "#38BDF8", "secondary": "#B7F34A", "grid": "hairline", "motif": "glow"},
    {"id": "midcentury-toon", "name": "1950s Mid-century Cartoon", "bg": "#F5E4CA", "surface": "#F6EFE1", "floor": "#E0C097", "ink": "#231F20", "muted": "#5C5248", "accent": "#D6453A", "secondary": "#2E7D87", "grid": "none", "motif": "sunburst"},
    {"id": "blueprint", "name": "Cyanotype Architectural Blueprint", "bg": "#0E335C", "surface": "#134073", "floor": "#0B294A", "ink": "#F2F7FC", "muted": "#A9C7E8", "accent": "#FFD166", "secondary": "#7CE0FF", "grid": "blueprint", "motif": "crosshair"},
    {"id": "art-deco", "name": "1930s Art Deco Gold", "bg": "#11161C", "surface": "#1B222B", "floor": "#0C1014", "ink": "#F5EBD6", "muted": "#C8B894", "accent": "#D4AF37", "secondary": "#2C8C82", "grid": "deco", "motif": "rays"},
    {"id": "risograph", "name": "Risograph Spot Print", "bg": "#F4EEE2", "surface": "#FAF6EC", "floor": "#E6DDCF", "ink": "#1E2235", "muted": "#4F5468", "accent": "#FF5A5F", "secondary": "#00A6A6", "grid": "dots", "motif": "halftone"},
    {"id": "swiss-motion", "name": "Swiss International Grid", "bg": "#F3F2EE", "surface": "#FFFFFF", "floor": "#E2E0DA", "ink": "#111111", "muted": "#555555", "accent": "#E63946", "secondary": "#1D3557", "grid": "swiss", "motif": "bars"},
    {"id": "halftone-dossier", "name": "Investigative Press Dossier", "bg": "#EAE4D3", "surface": "#F7F3E8", "floor": "#D5CCB4", "ink": "#1B1B1B", "muted": "#4E4940", "accent": "#B52B27", "secondary": "#2A4D69", "grid": "dots", "motif": "stamp"},
    {"id": "ukiyoe", "name": "Ukiyo-e Woodblock Print", "bg": "#EFE5CF", "surface": "#F8F2E4", "floor": "#DACBA8", "ink": "#1F2933", "muted": "#52606D", "accent": "#C44536", "secondary": "#2F5D62", "grid": "none", "motif": "waves"},
    {"id": "papercut-red", "name": "Layered Paper-Cut", "bg": "#FFF6EC", "surface": "#FFFFFF", "floor": "#F0DCC8", "ink": "#2B1E1A", "muted": "#6B554D", "accent": "#C83E37", "secondary": "#1E6F5C", "grid": "none", "motif": "rings"},
    {"id": "chalkboard", "name": "Slate Classroom Chalkboard", "bg": "#1F332B", "surface": "#274036", "floor": "#182821", "ink": "#F6F3E8", "muted": "#BFD1C7", "accent": "#F4D35E", "secondary": "#EE964B", "grid": "chalk", "motif": "chalk_ring"},
    {"id": "transit-map", "name": "Metro Transit Schematic", "bg": "#F7F8FA", "surface": "#FFFFFF", "floor": "#E5E9F0", "ink": "#1A202C", "muted": "#4A5568", "accent": "#0066CC", "secondary": "#E53E3E", "grid": "swiss", "motif": "lines"},
    {"id": "bauhaus-shapes", "name": "Bauhaus Geometric", "bg": "#EFECE4", "surface": "#FAF8F3", "floor": "#DDD8CA", "ink": "#181818", "muted": "#4A4A4A", "accent": "#D9381E", "secondary": "#1D4E89", "grid": "none", "motif": "bauhaus"},
]


def load_history():
    if os.path.exists(HISTORY_PATH):
        with open(HISTORY_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"recent": []}


def pick_next_style(forced_id=None, keep_recent=10):
    if forced_id:
        for s in STYLES:
            if s["id"] == forced_id:
                return s
    hist = load_history()
    recent_ids = [r["style_id"] for r in hist.get("recent", [])[-keep_recent:]]
    pool = [s for s in STYLES if s["id"] not in recent_ids] or STYLES
    chosen = random.choice(pool)
    hist.setdefault("recent", []).append({
        "style_id": chosen["id"],
        "date": datetime.now(timezone.utc).isoformat(),
    })
    hist["recent"] = hist["recent"][-50:]
    with open(HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(hist, f, indent=2)
    return chosen


if __name__ == "__main__":
    import sys
    print(json.dumps(pick_next_style(sys.argv[1] if len(sys.argv) > 1 else None), indent=2))
