import json
import os
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


def _get_youtube_access_token(cid, csec, rtok):
    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": cid,
            "client_secret": csec,
            "refresh_token": rtok,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if r.status_code != 200:
        raise RuntimeError(f"YouTube OAuth refresh failed ({r.status_code}): {r.text}")
    return r.json()["access_token"]


def main():
    payload = json.loads(os.environ["PAYLOAD_JSON"])
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not (cid and csec and rtok):
        raise RuntimeError("YouTube credentials missing")

    chapters_text = ""
    if os.path.exists("chapters_meta.json"):
        with open("chapters_meta.json", "r", encoding="utf-8") as f:
            chapters_text = json.load(f).get("chapters_text", "")

    title = payload.get("title", "UPSC & State PCS Daily Deep Dive")[:98]
    desc_parts = [
        payload.get("description", "Complete UPSC CSE & State PCS (Punjab, UP, Bihar) Prelims Breakdown."),
        "",
        "📲 Join Free Daily PDFs, PIB Digests & PYQs on Telegram: https://t.me/UPSC_PCS_Auto",
    ]
    if chapters_text:
        desc_parts.extend(["", "⏱️ Chapters:", chapters_text])
    desc_parts.extend(["", "#UPSC #PunjabPCS #UPPCS #BPSC #UPSCPrelims #IAS #PCS #CurrentAffairs #PIB"])

    access_token = _get_youtube_access_token(cid, csec, rtok)
    youtube = build("youtube", "v3", credentials=Credentials(token=access_token))

    body = {
        "snippet": {
            "title": title,
            "description": "\n".join(desc_parts),
            "tags": ["UPSC", "PunjabPCS", "UPPCS", "BPSC", "PIB", "CurrentAffairs", "IAS", "PCS", "Prelims"],
            "categoryId": "27"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }
    media = MediaFileUpload("daily_long.mp4", chunksize=-1, resumable=True, mimetype="video/mp4")
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid_id = resp.get("id")
    print("Uploaded YouTube Long Video:", vid_id)

    if vid_id and os.path.exists("thumbnail.jpg"):
        try:
            youtube.thumbnails().set(
                videoId=vid_id,
                media_body=MediaFileUpload("thumbnail.jpg", mimetype="image/jpeg")
            ).execute()
            print("Uploaded 1280x720 thumbnail.")
        except Exception as te:
            print("Thumbnail upload skipped:", te)

    bot = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if bot and chat and vid_id:
        requests.post(f"https://api.telegram.org/bot{bot}/sendMessage", data={
            "chat_id": chat,
            "text": f"🎥 <b>Daily 16:9 YouTube Video Published:</b> {title}\n▶️ https://youtu.be/{vid_id}",
            "parse_mode": "HTML"
        })


if __name__ == "__main__":
    main()
