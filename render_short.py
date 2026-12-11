import asyncio
import json
import os
import subprocess
import textwrap
from PIL import Image, ImageDraw, ImageFont
import edge_tts
from gtts import gTTS

W, H = 1080, 1920
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def draw_rounded_rect(draw, xy, radius, fill, outline=None, width=4):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def render_slide(idx, total, title, hook, slide, out_path):
    img = Image.new("RGB", (W, H), "#0F172A")
    draw = ImageDraw.Draw(img)

    f_tag = ImageFont.truetype(FONT_BOLD, 30)
    f_title = ImageFont.truetype(FONT_BOLD, 52)
    f_hook = ImageFont.truetype(FONT_REG, 36)
    f_badge = ImageFont.truetype(FONT_BOLD, 34)
    f_head = ImageFont.truetype(FONT_BOLD, 62)
    f_body = ImageFont.truetype(FONT_REG, 48)
    f_foot = ImageFont.truetype(FONT_BOLD, 32)

    accent = slide.get("accent", "#F59E0B")

    draw_rounded_rect(draw, (60, 90, W - 60, 320), 32, "#064E3B", outline="#FBBF24", width=4)
    draw.text((W // 2, 135), "UPSC & PUNJAB PCS PRELIMS", font=f_tag, fill="#34D399", anchor="mm")
    title_lines = textwrap.wrap(title.replace("#Shorts", "").strip(), width=26)[:2]
    y_t = 200 if len(title_lines) == 1 else 185
    for line in title_lines:
        draw.text((W // 2, y_t), line, font=f_title, fill="#FBBF24", anchor="mm")
        y_t += 62

    draw_rounded_rect(draw, (80, 360, W - 80, 450), 22, "#1E293B", outline="#475569", width=2)
    draw.text((W // 2, 405), hook[:46], font=f_hook, fill="#E2E8F0", anchor="mm")

    draw_rounded_rect(draw, (70, 520, W - 70, 1480), 40, "#1E293B", outline=accent, width=6)

    badge = slide.get("badge", f"POINT {idx+1}").upper()
    draw_rounded_rect(draw, (120, 570, 520, 650), 20, accent)
    draw.text((320, 610), badge, font=f_badge, fill="#0F172A", anchor="mm")

    draw.text((W - 140, 610), f"{idx+1} / {total}", font=f_badge, fill="#94A3B8", anchor="rm")

    head_lines = textwrap.wrap(slide.get("heading", ""), width=18)[:3]
    y = 750
    for line in head_lines:
        draw.text((120, y), line, font=f_head, fill="#FFFFFF")
        y += 80

    draw.line((120, y + 20, W - 120, y + 20), fill=accent, width=5)

    body_lines = textwrap.wrap(slide.get("body", ""), width=26)[:6]
    y = y + 75
    for line in body_lines:
        draw.text((120, y), line, font=f_body, fill="#E2E8F0")
        y += 68

    dot_x_start = W // 2 - (total * 40) // 2
    for d in range(total):
        cx = dot_x_start + d * 45 + 20
        col = accent if d == idx else "#475569"
        draw.ellipse((cx - 12, 1550 - 12, cx + 12, 1550 + 12), fill=col)

    draw_rounded_rect(draw, (100, 1650, W - 100, 1760), 26, "#0F2922", outline="#10B981", width=3)
    draw.text((W // 2, 1705), "@UPSC_PCS_Auto  |  Save & Follow", font=f_foot, fill="#A7F3D0", anchor="mm")

    img.save(out_path)


async def try_edge_tts(text, out_mp3):
    for voice in ("en-IN-PrabhatNeural", "en-IN-NeerjaNeural"):
        try:
            communicate = edge_tts.Communicate(text, voice, rate="+6%")
            await communicate.save(out_mp3)
            if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
                return True
        except Exception as e:
            print(f"edge-tts ({voice}) failed: {e}")
    return False


def generate_tts(text, out_mp3):
    if asyncio.run(try_edge_tts(text, out_mp3)):
        print("TTS generated with edge-tts")
        return
    print("Falling back to gTTS (en-IN)...")
    tts = gTTS(text=text, lang="en", tld="co.in", slow=False)
    tts.save(out_mp3)
    print("TTS generated with gTTS")


def get_audio_duration(path):
    res = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ]).decode().strip()
    return float(res)


def main():
    payload = json.loads(os.environ["PAYLOAD_JSON"])
    title = payload.get("title", "UPSC & Punjab PCS Prelims")
    hook = payload.get("hook", "High-Yield Prelims Trap!")
    slides = payload.get("slides", [])[:5]
    narration = payload.get("narration", "Subscribe for daily UPSC and Punjab PCS Prelims tricks.")

    generate_tts(narration, "voice.mp3")
    dur = max(12.0, get_audio_duration("voice.mp3"))
    per_slide = dur / max(1, len(slides))

    concat_lines = []
    for i, s in enumerate(slides):
        p = f"slide_{i}.png"
        render_slide(i, len(slides), title, hook, s, p)
        concat_lines.append(f"file '{p}'\nduration {per_slide:.2f}\n")
    concat_lines.append(f"file 'slide_{len(slides)-1}.png'\n")

    with open("slides.txt", "w") as f:
        f.writelines(concat_lines)

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "slides.txt",
        "-i", "voice.mp3",
        "-vf", "scale=1080:1920,format=yuv420p",
        "-c:v", "libx264", "-r", "30", "-preset", "medium", "-crf", "22",
        "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
        "daily_short.mp4"
    ], check=True)
    print(f"Rendered daily_short.mp4 ({dur:.1f}s)")


if __name__ == "__main__":
    main()
