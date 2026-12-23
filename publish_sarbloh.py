"""
publish_sarbloh.py — Self-contained publisher for sarbloh_daily.yml.
Publishes out/explainer_9x16.mp4 directly to YouTube Shorts, Instagram Reels, and Telegram
using existing repository secrets (no external upload_youtube.py required).
"""

import json
import os
import sys
import time
import requests

VIDEO_PATH = "out/explainer_9x16.mp4"
META_PATH = "build/metadata.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "karansharma95734-dotcom/upsc-pcs-shorts-worker")
RELEASE_TAG = "ig-reel-latest"
IG_VIDEO_URL = f"https://github.com/{REPO}/releases/download/{RELEASE_TAG}/explainer_9x16.mp4"


def load_meta():
    if os.path.exists(META_PATH):
        try:
            with open(META_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"[meta] warning reading {META_PATH}: {e}", flush=True)
    return {
        "title": "Punjab & Sikh History #Shorts",
        "caption": "Punjab & Sikh History #PunjabHistory #SikhHistory #Shorts #Reels",
    }


def upload_youtube(video_path, title, description):
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not (cid and csec and rtok):
        print("[youtube] SKIPPED (missing YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN)", flush=True)
        return False

    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": (title or "Punjab History #Shorts")[:98],
            "description": description or title or "",
            "categoryId": "27",
            "defaultLanguage": "hi",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", chunksize=4 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp.get("id", "")
    print(f"[youtube] OK -> https://youtu.be/{vid}", flush=True)
    return True


def publish_instagram_reel(video_url, caption):
    ig_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    if not (ig_id and token):
        print("[instagram] SKIPPED (missing IG_USER_ID / META_ACCESS_TOKEN)", flush=True)
        return False

    # Short pause so GitHub Release CDN propagates cleanly
    time.sleep(8)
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
    return True


def send_telegram(video_path, caption):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (tok and chat):
        print("[telegram] SKIPPED (missing TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)", flush=True)
        return False

    with open(video_path, "rb") as f:
        r = requests.post(
            f"https://api.telegram.org/bot{tok}/sendVideo",
            data={"chat_id": chat, "caption": (caption or "")[:1000]},
            files={"video": ("explainer_9x16.mp4", f, "video/mp4")},
            timeout=120,
        )
    if r.status_code != 200 or not r.json().get("ok"):
        raise RuntimeError(f"Telegram sendVideo failed: {r.text}")
    print("[telegram] OK sent video", flush=True)
    return True


def main():
    if not os.path.exists(VIDEO_PATH):
        print(f"[publish] ERROR: {VIDEO_PATH} not found!", flush=True)
        sys.exit(1)

    meta = load_meta()
    title = meta.get("title", "Punjab & Sikh History #Shorts")
    caption = meta.get("caption", title)
    print(f"[publish] Video: {VIDEO_PATH} | CDN: {IG_VIDEO_URL}", flush=True)
    print(f"[publish] Title: {title}", flush=True)

    any_failed = False

    try:
        upload_youtube(VIDEO_PATH, title, caption)
    except Exception as e:
        any_failed = True
        print(f"[youtube] ERROR: {e}", flush=True)

    try:
        publish_instagram_reel(IG_VIDEO_URL, caption)
    except Exception as e:
        any_failed = True
        print(f"[instagram] ERROR: {e}", flush=True)

    try:
        send_telegram(VIDEO_PATH, caption)
    except Exception as e:
        any_failed = True
        print(f"[telegram] ERROR: {e}", flush=True)

    if any_failed:
        print("[publish] Completed with one or more platform errors (check logs above).", flush=True)
    else:
        print("[publish] ALL PLATFORMS OK!", flush=True)


if __name__ == "__main__":
    main()
