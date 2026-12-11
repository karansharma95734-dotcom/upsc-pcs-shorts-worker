import json
import os
import time
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


def upload_youtube_short(payload):
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not (cid and csec and rtok):
        print("YouTube credentials missing; skipping YouTube upload.")
        return None

    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
        scopes=["https://www.googleapis.com/auth/youtube.upload"]
    )
    youtube = build("youtube", "v3", credentials=creds)
    title = payload.get("title", "UPSC & Punjab PCS Prelims #Shorts")[:95]
    if "#shorts" not in title.lower():
        title = (title[:85] + " #Shorts").strip()
    desc = payload.get("caption", "#UPSC #PunjabPCS #Shorts")

    body = {
        "snippet": {
            "title": title,
            "description": desc,
            "tags": ["UPSC", "PunjabPCS", "Shorts", "IAS", "PCS", "Prelims"],
            "categoryId": "27"  # Education
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }
    media = MediaFileUpload("daily_short.mp4", chunksize=-1, resumable=True, mimetype="video/mp4")
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid_id = resp.get("id")
    print("Uploaded YouTube Short:", vid_id)
    return f"https://youtube.com/shorts/{vid_id}" if vid_id else None


def upload_instagram_reel(payload):
    ig_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    video_url = os.environ.get("REEL_VIDEO_URL", "").strip()
    if not (ig_id and token and video_url):
        print("Instagram credentials missing; skipping IG Reels upload.")
        return None

    r1 = requests.post(f"https://graph.facebook.com/v21.0/{ig_id}/media", data={
        "media_type": "REELS",
        "video_url": video_url,
        "caption": payload.get("caption", "#UPSC #PunjabPCS #Reels"),
        "share_to_feed": "true",
        "access_token": token
    }).json()
    cid = r1.get("id")
    if not cid:
        print("IG Reel container error:", r1)
        return None

    for _ in range(18):
        time.sleep(5)
        st = requests.get(
            f"https://graph.facebook.com/v21.0/{cid}",
            params={"fields": "status_code", "access_token": token}
        ).json()
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code == "ERROR":
            print("IG Reel processing error:", st)
            return None

    pub = requests.post(f"https://graph.facebook.com/v21.0/{ig_id}/media_publish", data={
        "creation_id": cid,
        "access_token": token
    }).json()
    print("Published IG Reel:", pub)
    return pub.get("id")


def notify_telegram(yt_url, ig_id, title):
    bot = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (bot and chat):
        return
    lines = [f"🎬 <b>Daily Short Video Published:</b> {title}"]
    if yt_url:
        lines.append(f"▶️ YouTube Shorts: {yt_url}")
    if ig_id:
        lines.append(f"📸 Instagram Reel ID: <code>{ig_id}</code>")
    requests.post(f"https://api.telegram.org/bot{bot}/sendMessage", data={
        "chat_id": chat,
        "text": "\n".join(lines),
        "parse_mode": "HTML"
    })


def main():
    payload = json.loads(os.environ["PAYLOAD_JSON"])
    yt_url = upload_youtube_short(payload)
    ig_id = upload_instagram_reel(payload)
    notify_telegram(yt_url, ig_id, payload.get("title", "Daily Short"))


if __name__ == "__main__":
    main()
