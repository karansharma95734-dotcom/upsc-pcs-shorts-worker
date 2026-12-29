"""
manual_publish.py (V2.1) — Instant, Scheduled (IST), and 1-Click Flush Queue publisher
for YouTube Shorts, Instagram Reels & Telegram (with YouTube Tags support).
"""

import json
import os
import time
from datetime import datetime, timedelta, timezone
import requests

IST = timezone(timedelta(hours=5, minutes=30))
QUEUE_FILE = "publish_queue.json"
TMP_VIDEO = "/tmp/manual_upload.mp4"


def parse_ist_to_utc(ist_str):
    s = (ist_str or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(s, fmt).replace(tzinfo=IST)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    raise ValueError(f"Invalid publish_at_ist format '{s}'. Use 'YYYY-MM-DD HH:MM' (24-hour IST).")


def parse_tags(raw_tags, max_total_chars=480):
    """Parse comma-separated string or list into clean YouTube tags within YT's 500-char limit."""
    if not raw_tags:
        return []
    if isinstance(raw_tags, list):
        candidates = [str(x) for x in raw_tags]
    else:
        candidates = str(raw_tags).split(",")

    seen = set()
    cleaned = []
    total_len = 0
    for item in candidates:
        tag = item.strip().lstrip("#").strip()
        if not tag:
            continue
        key = tag.lower()
        if key in seen:
            continue
        # Account for comma/quote overhead in YouTube's 500-char tags cap
        added_len = len(tag) + (2 if " " in tag else 0) + (1 if cleaned else 0)
        if total_len + added_len > max_total_chars:
            break
        seen.add(key)
        cleaned.append(tag)
        total_len += added_len
    return cleaned


def load_queue():
    if not os.path.exists(QUEUE_FILE):
        return []
    try:
        with open(QUEUE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_queue(items):
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def download_video(url, dst=TMP_VIDEO):
    print(f"[download] {url}", flush=True)
    with requests.get(url, stream=True, timeout=120, allow_redirects=True) as r:
        r.raise_for_status()
        with open(dst, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 256):
                if chunk:
                    f.write(chunk)
    mb = os.path.getsize(dst) / (1024 * 1024)
    print(f"[download] saved {dst} ({mb:.2f} MB)", flush=True)
    return dst


def upload_youtube(video_path, title, description, tags=None, publish_at_utc=None):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    cid = os.environ.get("YT_CLIENT_ID", "")
    csec = os.environ.get("YT_CLIENT_SECRET", "")
    rtok = os.environ.get("YT_REFRESH_TOKEN", "")
    if not (cid and csec and rtok):
        raise RuntimeError("Missing YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN secrets.")

    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds)

    status = {"selfDeclaredMadeForKids": False}
    now_utc = datetime.now(timezone.utc)
    if publish_at_utc and publish_at_utc > now_utc + timedelta(minutes=2):
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        mode = f"SCHEDULED ({status['publishAt']})"
    else:
        status["privacyStatus"] = "public"
        mode = "PUBLIC NOW"

    snippet = {
        "title": (title or "UPSC & Punjab PCS Explainer")[:98],
        "description": description or title or "",
        "categoryId": "27",
        "defaultLanguage": "hi",
    }
    clean_tags = parse_tags(tags)
    if clean_tags:
        snippet["tags"] = clean_tags

    body = {
        "snippet": snippet,
        "status": status,
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", chunksize=4 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp.get("id", "")
    print(f"[youtube] OK {mode} (tags={len(clean_tags)}) -> https://youtu.be/{vid}", flush=True)
    return vid


def publish_instagram_reel(video_url, caption):
    ig_id = os.environ.get("IG_USER_ID", "")
    token = os.environ.get("META_ACCESS_TOKEN", "")
    if not (ig_id and token):
        raise RuntimeError("Missing IG_USER_ID / META_ACCESS_TOKEN secrets.")

    base = "https://graph.facebook.com/v21.0"
    r1 = requests.post(
        f"{base}/{ig_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": (caption or "")[:2100],
            "share_to_feed": "true",
            "access_token": token,
        },
        timeout=60,
    )
    d1 = r1.json()
    if "id" not in d1:
        raise RuntimeError(f"IG container create failed: {d1}")
    cid = d1["id"]
    print(f"[instagram] container created: {cid}", flush=True)

    for attempt in range(18):
        time.sleep(10)
        rs = requests.get(
            f"{base}/{cid}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=30,
        ).json()
        code = rs.get("status_code", "")
        print(f"[instagram] status ({attempt + 1}/18): {code}", flush=True)
        if code == "FINISHED":
            break
        if code == "ERROR":
            raise RuntimeError(f"IG processing error: {rs}")
    else:
        raise RuntimeError("IG processing timed out after 180s.")

    r2 = requests.post(
        f"{base}/{ig_id}/media_publish",
        data={"creation_id": cid, "access_token": token},
        timeout=60,
    ).json()
    if "id" not in r2:
        raise RuntimeError(f"IG publish failed: {r2}")
    print(f"[instagram] OK published media_id={r2['id']}", flush=True)
    return r2["id"]


def send_telegram(video_path, caption):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not (tok and chat):
        print("[telegram] skipped (missing TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)", flush=True)
        return False
    with open(video_path, "rb") as f:
        r = requests.post(
            f"https://api.telegram.org/bot{tok}/sendVideo",
            data={"chat_id": chat, "caption": (caption or "")[:1000]},
            files={"video": ("video.mp4", f, "video/mp4")},
            timeout=120,
        )
    if r.status_code != 200 or not r.json().get("ok"):
        raise RuntimeError(f"Telegram sendVideo failed: {r.text}")
    print("[telegram] OK sent video", flush=True)
    return True


def wants(platforms, name):
    p = (platforms or "all").strip().lower()
    return p == "all" or name in p


def handle_manual():
    platforms = (os.environ.get("PLATFORMS") or "all").strip().lower()
    if platforms == "flush_queue":
        print("[manual] flush_queue selected — processing due queued items now.", flush=True)
        handle_cron()
        return

    video_url = (os.environ.get("VIDEO_URL") or "").strip()
    title = (os.environ.get("VIDEO_TITLE") or "UPSC & Punjab PCS Explainer").strip()
    description = (os.environ.get("VIDEO_DESCRIPTION") or title).strip()
    tags = parse_tags(os.environ.get("VIDEO_TAGS") or "")
    caption = (os.environ.get("IG_CAPTION") or title).strip()
    publish_at_ist = (os.environ.get("PUBLISH_AT_IST") or "").strip()

    if not video_url:
        raise RuntimeError("VIDEO_URL is required unless platforms='flush_queue'.")

    pub_utc = parse_ist_to_utc(publish_at_ist)
    now_utc = datetime.now(timezone.utc)
    is_future = bool(pub_utc and pub_utc > now_utc + timedelta(minutes=2))

    yt_done = not wants(platforms, "youtube")
    ig_done = not wants(platforms, "instagram")
    tg_done = not wants(platforms, "telegram")

    local_mp4 = None
    if wants(platforms, "youtube") or (wants(platforms, "telegram") and not is_future):
        local_mp4 = download_video(video_url)

    if wants(platforms, "youtube"):
        upload_youtube(local_mp4, title, description, tags=tags, publish_at_utc=pub_utc)
        yt_done = True

    if is_future:
        if not (ig_done and tg_done):
            q = load_queue()
            q.append({
                "video_url": video_url,
                "title": title,
                "description": description,
                "tags": tags,
                "caption": caption,
                "publish_at_ist": publish_at_ist,
                "publish_at_utc": pub_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "yt_done": yt_done,
                "ig_done": ig_done,
                "tg_done": tg_done,
            })
            save_queue(q)
            print(f"[queue] queued Instagram/Telegram for {publish_at_ist} IST ({len(q)} total in queue)", flush=True)
        return

    if wants(platforms, "instagram"):
        try:
            publish_instagram_reel(video_url, caption)
        except Exception as e:
            print(f"[instagram] ERROR: {e}", flush=True)
    if wants(platforms, "telegram"):
        try:
            send_telegram(local_mp4, caption)
        except Exception as e:
            print(f"[telegram] ERROR: {e}", flush=True)


def handle_cron():
    q = load_queue()
    now_utc = datetime.now(timezone.utc)
    print(f"[cron] now_utc={now_utc.strftime('%Y-%m-%dT%H:%M:%SZ')} | items={len(q)}", flush=True)
    if not q:
        print("[cron] queue empty — nothing to publish.", flush=True)
        return

    changed = False
    remaining = []
    for i, item in enumerate(q):
        try:
            due_utc = datetime.strptime(item["publish_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except Exception:
            print(f"[cron] item {i+1}: invalid publish_at_utc -> keeping", flush=True)
            remaining.append(item)
            continue

        if due_utc > now_utc:
            print(f"[cron] item {i+1}: not due yet ({item.get('publish_at_ist')} IST)", flush=True)
            remaining.append(item)
            continue

        print(f"[cron] item {i+1}: DUE -> {item.get('title')} ({item.get('publish_at_ist')} IST)", flush=True)
        local_mp4 = None
        if not item.get("yt_done") or not item.get("tg_done"):
            try:
                local_mp4 = download_video(item["video_url"])
            except Exception as e:
                print(f"[download] ERROR: {e}", flush=True)

        if not item.get("yt_done") and local_mp4:
            try:
                upload_youtube(
                    local_mp4,
                    item.get("title", ""),
                    item.get("description", ""),
                    tags=item.get("tags"),
                    publish_at_utc=None,
                )
                item["yt_done"] = True
                changed = True
            except Exception as e:
                print(f"[youtube] ERROR: {e}", flush=True)

        if not item.get("ig_done"):
            try:
                publish_instagram_reel(item["video_url"], item.get("caption", ""))
                item["ig_done"] = True
                changed = True
            except Exception as e:
                print(f"[instagram] ERROR: {e}", flush=True)

        if not item.get("tg_done") and local_mp4:
            try:
                send_telegram(local_mp4, item.get("caption", ""))
                item["tg_done"] = True
                changed = True
            except Exception as e:
                print(f"[telegram] ERROR: {e}", flush=True)

        # Keep item in queue only if at least one platform is still pending
        if not (item.get("yt_done") and item.get("ig_done") and item.get("tg_done")):
            remaining.append(item)
        else:
            changed = True

    if changed or len(remaining) != len(q):
        save_queue(remaining)
        print(f"[cron] updated {QUEUE_FILE} ({len(remaining)} pending)", flush=True)


def main():
    mode = os.environ.get("EVENT_NAME", "workflow_dispatch")
    if mode == "schedule":
        handle_cron()
    else:
        handle_manual()


if __name__ == "__main__":
    main()
