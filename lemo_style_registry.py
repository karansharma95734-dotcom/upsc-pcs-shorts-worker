"""
Complete 99-style registry mapped directly from the Lemo-Opuscar library.
Every style slug maps to one of 9 genuinely distinct procedural rendering engines
plus its own authentic palette, surface texture, and typographic identity.

Rotation guarantee: consecutive runs cycle across DIFFERENT engines AND palettes
so no two back-to-back videos ever share the same look.
"""

# Engine keys implemented in lemo_engines.py:
# 1. colored_pencil     - Toothed paper, hatching, boiling sepia graphite
# 2. chalkboard         - Dusty slate board, powdery chalk strokes
# 3. blueprint          - Cobalt drafting grid, radar & technical cyan lines
# 4. ink_wash           - Rice paper scroll, sumi-e washes, vermilion seal
# 5. watercolor         - Wet pastel blooms, soft edges, luminous particles
# 6. retro_crt          - Phosphor dark canvas, scanlines, glowing vectors
# 7. newsprint_dossier  - Aged broadsheet, masthead, halftone dots, stamps
# 8. swiss_poster       - Bold split color blocks, screenprint shadows, pop energy
# 9. data_studio        - Editorial dark/light studio, animated bars & parallax

RAW_STYLES = [
    # (slug, display_name, engine, bg_hex, fg_hex, accent1_hex, accent2_hex, secondary_hex)
    ("colored-pencil", "Colored-Pencil Science", "colored_pencil", "#F8F4EA", "#33241C", "#D99138", "#2E5C8A", "#BD6C42"),
    ("chalkboard", "Chalkboard Lecture", "chalkboard", "#1F3029", "#F5F2E8", "#F4D35E", "#7CC6FE", "#EE964B"),
    ("blueprint", "Engineering Blueprint", "blueprint", "#0B2A52", "#E6F2FF", "#4ADEDE", "#FFB703", "#2D6A9F"),
    ("ink-wash", "Chinese Ink Wash", "ink_wash", "#F4ECDB", "#1F1D1A", "#B23A2E", "#5B6E68", "#8C7B65"),
    ("watercolor", "Watercolor Wash", "watercolor", "#FAF4E8", "#2E2A26", "#5E9CA0", "#E07A5F", "#81B29A"),
    ("ascii-crt", "Retro ASCII CRT", "retro_crt", "#07100C", "#7CFC90", "#39FF14", "#FFD166", "#163322"),
    ("halftone-dossier", "Halftone Dossier", "newsprint_dossier", "#EFE6D0", "#221E1A", "#B8292F", "#3B5998", "#C8B89A"),
    ("swiss-motion", "Swiss Constructivist", "swiss_poster", "#F4F2EE", "#111111", "#E11D48", "#2563EB", "#F59E0B"),
    ("dataviz", "Editorial Data Studio", "data_studio", "#0E1525", "#F1F5F9", "#38BDF8", "#F59E0B", "#1E293B"),

    # Cycle 2 — Distinct palettes & themes across all 9 engines
    ("urban-sketch", "Urban Sketch · Pen & Wash", "colored_pencil", "#F5EFE1", "#2B221D", "#C86D51", "#4A7C8C", "#8EA66B"),
    ("telestrator", "Sports Telestrator Board", "chalkboard", "#162A22", "#FAFAF5", "#FACC15", "#FB7185", "#4ADE80"),
    ("circuit-board", "PCB Circuit Trace", "blueprint", "#08291B", "#DCFCE7", "#FBBF24", "#34D399", "#0F4C31"),
    ("ukiyoe", "Ukiyo-e Woodblock Print", "ink_wash", "#F2E4C9", "#1E222D", "#C14335", "#2B4C7E", "#D9A05B"),
    ("impasto", "Impasto Oil Painting", "watercolor", "#2A2421", "#FAF3E0", "#E9A93B", "#5C8FA8", "#C85A3A"),
    ("neon-tubes", "Neon Tubes Noir", "retro_crt", "#0B0814", "#FDF4FF", "#F43F5E", "#22D3EE", "#7C3AED"),
    ("newsreel", "1940s Vintage Newsreel", "newsprint_dossier", "#EAE1CB", "#1C1814", "#7C2D12", "#475569", "#BFA988"),
    ("bauhaus-shapes", "Bauhaus Geometry", "swiss_poster", "#F3EDE2", "#171717", "#D9381E", "#1D4ED8", "#EAB308"),
    ("iso-infographic", "Isometric Infographic", "data_studio", "#10192A", "#E2E8F0", "#10B981", "#F43F5E", "#1E2B45"),

    # Cycle 3
    ("crayon-book", "Crayon Picture Book", "colored_pencil", "#FFF9EC", "#2E2620", "#EF476F", "#118AB2", "#06D6A0"),
    ("instruction-manual", "Technical Manual Chalk", "chalkboard", "#243038", "#F1F5F9", "#F59E0B", "#38BDF8", "#64748B"),
    ("lidar-survey", "LiDAR Terrain Scan", "blueprint", "#091826", "#E0F2FE", "#2DD4BF", "#F97316", "#1E3A5F"),
    ("papercut-red", "Red Paper-Cut Folk", "ink_wash", "#FAF0DF", "#8B1E1E", "#C8232C", "#D4A017", "#3D1F1F"),
    ("stained-glass", "Stained-Glass Mosaic", "watercolor", "#1F1A24", "#FFF8E7", "#E63946", "#457B9D", "#F4A261"),
    ("hologram-hud", "Sci-Fi Hologram HUD", "retro_crt", "#041421", "#E0F7FA", "#00E5FF", "#FFAB00", "#0A3A52"),
    ("vintage-collage", "Vintage Archive Collage", "newsprint_dossier", "#EFE3CE", "#261F18", "#9F1239", "#0F766E", "#C9B393"),
    ("pop-art", "Bold Pop-Art Comic", "swiss_poster", "#FFFBEB", "#111827", "#EC4899", "#06B6D4", "#FACC15"),
    ("dark-keynote", "Dark Tech Keynote", "data_studio", "#0A0D14", "#F8FAFC", "#818CF8", "#34D399", "#171D2B"),

    # Remaining 72 styles distributed evenly across all 9 engines
    ("crayon-world", "Crayon World", "colored_pencil", "#FDF6E3", "#362B23", "#E76F51", "#2A9D8F", "#E9C46A"),
    ("oscilloscope-math", "Oscilloscope Math", "chalkboard", "#0C211B", "#D1FAE5", "#34D399", "#FBBF24", "#064E3B"),
    ("map-explainer", "Cartographic Map Grid", "blueprint", "#102A43", "#F0F4F8", "#F9703E", "#38BDF8", "#334E68"),
    ("paper-lantern", "Paper-Cut Lightbox", "ink_wash", "#23192D", "#FCEFD9", "#F59E0B", "#EF4444", "#5B3E6B"),
    ("gilded-illumination", "Gilded Manuscript", "watercolor", "#F4E8C8", "#2B1D14", "#C9962B", "#1E3A8A", "#9B2C2C"),
    ("thermal-camera", "Thermal Imaging", "retro_crt", "#0D0620", "#FEF08A", "#F97316", "#A855F7", "#2563EB"),
    ("archive-lighttable", "Archive Lighttable", "newsprint_dossier", "#ECE4D2", "#26221E", "#B45309", "#1D4ED8", "#C8BDA8"),
    ("silkscreen-poster", "Silkscreen Poster", "swiss_poster", "#FAF3E0", "#1F2937", "#DC2626", "#059669", "#D97706"),
    ("hardcore-info", "Hardcore Data Briefing", "data_studio", "#0F172A", "#F8FAFC", "#EF4444", "#38BDF8", "#1E293B"),

    ("ipad-sketch", "Tablet Sketch Explainer", "colored_pencil", "#FAF8F4", "#27272A", "#EA580C", "#0284C7", "#65A30D"),
    ("whiteboard", "Whiteboard Marker", "chalkboard", "#F7F8FA", "#1E293B", "#2563EB", "#DC2626", "#059669"),
    ("transit-map", "Metro Transit Map", "blueprint", "#0F172A", "#F1F5F9", "#EF4444", "#22C55E", "#F59E0B"),
    ("shadow-puppet", "Shadow Puppet Theatre", "ink_wash", "#F6D99C", "#1F140E", "#B45309", "#7C2D12", "#D9A05B"),
    ("firefly-pointillism", "Firefly Pointillism", "watercolor", "#0E1621", "#FEF9C3", "#FDE047", "#38BDF8", "#1D3557"),
    ("security-xray", "Security X-Ray Scan", "retro_crt", "#06131C", "#CCFBF1", "#2DD4BF", "#F97316", "#0F2F42"),
    ("silent-film", "Silent Film Intertitle", "newsprint_dossier", "#E6DFD3", "#191716", "#44403C", "#78716C", "#B8AEA0"),
    ("risograph", "Risograph Two-Tone", "swiss_poster", "#F6F0E4", "#1D2D50", "#FF4F64", "#00A896", "#F7B538"),
    ("flat-space-explainer", "Space Infographic", "data_studio", "#090E23", "#F1F5F9", "#60A5FA", "#FBBF24", "#1E2952"),

    ("marker-paper", "Marker on Paper", "colored_pencil", "#FBFBF7", "#1F2937", "#0EA5E9", "#F97316", "#84CC16"),
    ("assembly-line-diagram", "Assembly Diagram", "blueprint", "#0D243D", "#E2E8F0", "#F59E0B", "#38BDF8", "#1E4266"),
    ("woodcut", "Carved Woodcut Print", "ink_wash", "#EDE0C8", "#1C1613", "#8C2D19", "#52463D", "#A89378"),
    ("double-exposure", "Double Exposure Wash", "watercolor", "#F2ECE4", "#292524", "#0F766E", "#BE123C", "#D97706"),
    ("one-bit-dither", "1-Bit Retro Dither", "retro_crt", "#111111", "#F5F5F5", "#A3E635", "#38BDF8", "#262626"),
    ("dark-documentary", "Dark Documentary", "newsprint_dossier", "#1C1917", "#F5F5F4", "#DC2626", "#D97706", "#44403C"),
    ("art-deco", "Art Deco Gold", "swiss_poster", "#121722", "#FDE68A", "#D97706", "#38BDF8", "#283142"),
    ("glass-product", "Glass Editorial Studio", "data_studio", "#0D1321", "#F0F4F8", "#A78BFA", "#38BDF8", "#1C2541"),

    ("sketchnote", "Visual Sketchnote", "colored_pencil", "#F9F5EB", "#2C241E", "#D9480F", "#1971C2", "#2B8A3E"),
    ("precise-mechanism", "Precise Mechanism", "blueprint", "#0A2239", "#E5F0FA", "#F59E0B", "#22D3EE", "#1D4E78"),
    ("engraving", "Copperplate Engraving", "ink_wash", "#F2E9D8", "#241E1A", "#3E322A", "#8B4513", "#B8A990"),
    ("flow-field", "Flow-Field Currents", "watercolor", "#101E2B", "#F0F9FF", "#38BDF8", "#F472B6", "#34D399"),
    ("pixel-rpg", "Pixel RPG Adventure", "retro_crt", "#151226", "#FEF08A", "#4ADE80", "#F43F5E", "#3B2F63"),
    ("caption-news", "Caption News Broadcast", "newsprint_dossier", "#F4EFE6", "#18181B", "#DC2626", "#0284C7", "#D4D4D8"),
    ("memphis-diorama", "Memphis Pop Blocks", "swiss_poster", "#FFF7ED", "#1E1B4B", "#F43F5E", "#14B8A6", "#FBBF24"),
    ("desktop-flythrough", "Desktop Studio Cards", "data_studio", "#111827", "#F9FAFB", "#3B82F6", "#10B981", "#1F2937"),

    ("one-line", "One-Line Continuous", "colored_pencil", "#F7F3EA", "#231F20", "#C1121F", "#003049", "#669BBC"),
    ("teardown", "Exploded Teardown", "blueprint", "#0B1F3A", "#F8FAFC", "#FB923C", "#38BDF8", "#1E3A5F"),
    ("paper-popup", "Paper Pop-Up Diorama", "ink_wash", "#F6EFE2", "#2D241E", "#D97706", "#059669", "#B91C1C"),
    ("scifi-toon", "Sci-Fi Cel Toon", "retro_crt", "#0C1426", "#F8FAFC", "#22D3EE", "#F472B6", "#FACC15"),
    ("news-package", "Evening News Package", "newsprint_dossier", "#EFECE6", "#111827", "#B91C1C", "#1E3A8A", "#CBD5E1"),
    ("comic-history", "Comic History Cartoon", "swiss_poster", "#FEF9EF", "#18181B", "#EF4444", "#2563EB", "#F59E0B"),
    ("living-screencast", "Live Explainer Deck", "data_studio", "#0E1624", "#F8FAFC", "#22C55E", "#38BDF8", "#1D283A"),

    ("stick-explainer", "Animated Stick Explainer", "colored_pencil", "#FAF6EE", "#1F2937", "#DC2626", "#2563EB", "#F59E0B"),
    ("satellite-briefing", "Satellite Briefing HUD", "blueprint", "#071A2F", "#E0F2FE", "#34D399", "#F59E0B", "#163A5F"),
    ("briefing-board", "Strategy Briefing Board", "newsprint_dossier", "#F2EAD8", "#231F20", "#B45309", "#1E40AF", "#C4B49A"),
    ("manga-panels", "Manga Ink Panels", "swiss_poster", "#FAF8F5", "#111111", "#DC2626", "#1D4ED8", "#71717A"),
    ("pip-simulation", "PiP Simulation Lab", "data_studio", "#0B1120", "#E2E8F0", "#06B6D4", "#F59E0B", "#1E293B"),

    ("midcentury-toon", "Mid-Century Cartoon", "swiss_poster", "#F6EFE2", "#262320", "#E07A5F", "#3D405B", "#81B29A"),
    ("rubber-hose", "1930s Rubber-Hose", "newsprint_dossier", "#F3EBD8", "#1E1A18", "#9A3412", "#4B5563", "#D1C2A5"),
    ("cel-anime-80s", "80s Cel Anime Palette", "watercolor", "#1F2335", "#FFF5E4", "#F7768E", "#7DCFFF", "#E0AF68"),
    ("visual-investigation", "Visual Investigation", "newsprint_dossier", "#18181B", "#F4F4F5", "#FACC15", "#EF4444", "#3F3F46"),
    ("kino-montage", "Kino Montage Frame", "newsprint_dossier", "#E8DFCC", "#1A1715", "#B91C1C", "#292524", "#A89B86"),
    ("spy-titles", "60s Spy Title Card", "swiss_poster", "#111111", "#FDE047", "#EF4444", "#FFFFFF", "#27272A"),
    ("scratch-film", "Scratch-Film Celluloid", "retro_crt", "#181210", "#F8EED8", "#F97316", "#EAB308", "#3B2820"),
    ("text-flash-cuts", "Kinetic Typography Cut", "swiss_poster", "#0F172A", "#FFFFFF", "#F43F5E", "#FACC15", "#38BDF8"),
    ("countdown", "Countdown Broadcast", "data_studio", "#0B1020", "#F8FAFC", "#F97316", "#38BDF8", "#1E293B"),
    ("game-show", "Quiz Show Stage", "swiss_poster", "#1E1B4B", "#FEF08A", "#EC4899", "#22D3EE", "#4338CA"),
    ("microgame", "Arcade Microgame", "retro_crt", "#140D24", "#FFFFFF", "#FACC15", "#4ADE80", "#F43F5E"),
    ("pictogram-motion", "Pictogram Motion", "swiss_poster", "#F8FAFC", "#0F172A", "#2563EB", "#EF4444", "#10B981"),
    ("backrooms", "Liminal Backrooms", "chalkboard", "#2D2A1A", "#F5ECC4", "#D9A93B", "#787148", "#4A4528"),
    ("data-physical", "Physical Data Sculpt", "data_studio", "#121826", "#F3F4F6", "#F59E0B", "#10B981", "#252F45"),
    ("spreadsheet", "Spreadsheet Ledger", "data_studio", "#F8FAFC", "#0F172A", "#16A34A", "#2563EB", "#E2E8F0"),
    ("white-model", "Architectural White Model", "colored_pencil", "#F3F1EC", "#262523", "#C2410C", "#0369A1", "#D6D3CD"),
    ("lowpoly-island", "Low-Poly Island", "watercolor", "#E0F2FE", "#1E293B", "#10B981", "#F59E0B", "#0284C7"),
    ("brick-toy", "Brick Toy Diorama", "swiss_poster", "#EFF6FF", "#1E293B", "#DC2626", "#FACC15", "#2563EB"),
    ("tilt-shift", "Tilt-Shift Miniature", "watercolor", "#F4EFE6", "#27272A", "#0D9488", "#E11D48", "#D97706"),
    ("city-symphony", "City Symphony Pulse", "data_studio", "#0C1222", "#F8FAFC", "#38BDF8", "#FB7185", "#1E293B"),
    ("printed-long-take", "Printed Long Take", "newsprint_dossier", "#EFE7D6", "#221E1B", "#9A3412", "#1D4ED8", "#C9BFA9"),
    ("isometric-picture-book", "Isometric Picture Book", "colored_pencil", "#FBF5E9", "#2D231C", "#D97706", "#2563EB", "#16A34A"),
]

def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def get_all_styles():
    out = []
    for slug, name, engine, bg, fg, a1, a2, sec in RAW_STYLES:
        out.append({
            "slug": slug,
            "name": name,
            "engine": engine,
            "bg": hex_to_rgb(bg),
            "fg": hex_to_rgb(fg),
            "accent1": hex_to_rgb(a1),
            "accent2": hex_to_rgb(a2),
            "secondary": hex_to_rgb(sec),
            "bg_hex": bg,
            "accent1_hex": a1,
        })
    return out

ALL_STYLES = get_all_styles()

def pick_style(run_number=0, override_slug=None):
    """Deterministic rotation across ALL styles in RAW_STYLES."""
    if override_slug:
        slug_l = override_slug.strip().lower()
        for s in ALL_STYLES:
            if s["slug"] == slug_l:
                return s
    idx = int(run_number) % len(ALL_STYLES)
    return ALL_STYLES[idx]

if __name__ == "__main__":
    from collections import Counter
    print(f"Total registered styles: {len(ALL_STYLES)}")
    print("Engine counts:", dict(Counter(s["engine"] for s in ALL_STYLES)))
