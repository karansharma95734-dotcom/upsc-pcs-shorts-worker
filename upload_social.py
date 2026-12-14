import json
import os
import time
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


def _get_youtube_access_token(cid, csec, rtok):
    print(f"YT creds check: cid_len={len(cid)} ({cid[:12]}...), csec_len={len(csec)}, rtok_len={len(rtok)} ({rtok[:10]}...)")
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
        raise RuntimeError(f"YouTube OAuth token refresh failed ({r.status_code}): {r.text}")
    tok = r.json().get("access_token")
    if not tok:
        raise RuntimeError(f"YouTube OAuth response missing access_token: {r.text}")
    return tok


def upload_youtube_short(payload):
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not (cid and csec and rtok):
        print("YouTube credentials missing; skipping YouTube upload.")
        return None

    access_token = _get_youtube_access_token(cid, csec, rtok)
    creds = Credentials(token=access_token)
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
    if vid_id:
        try:
            youtube.commentThreads().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": vid_id,
                        "topLevelComment": {
                            "snippet": {
                                "textOriginal": "📲 Get FREE Daily UPSC & Punjab PCS Prelims PDFs, PIB Digests & PYQs on Telegram: https://t.me/UPSC_PCS_Auto"
                            }
                        }
                    }
                }
            ).execute()
            print("Posted Telegram invite comment on YouTube Short.")
        except Exception as ce:
            print("Auto-comment skipped (optional scope):", ce)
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

    finished = False
    for attempt in range(36):
        time.sleep(5)
        st = requests.get(
            f"https://graph.facebook.com/v21.0/{cid}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=30
        ).json()
        code = st.get("status_code")
        if code == "FINISHED":
            finished = True
            break
        if code == "ERROR":
            print("IG Reel processing error:", st)
            return None
        if attempt % 6 == 5:
            print(f"Waiting for IG Reel processing ({(attempt + 1) * 5}s): {code}")

    if not finished:
        print("IG Reel container did not reach FINISHED within 180s; attempting publish anyway.")

    time.sleep(3)
    pub = {}
    for pub_try in range(4):
        pub = requests.post(f"https://graph.facebook.com/v21.0/{ig_id}/media_publish", data={
            "creation_id": cid,
            "access_token": token
        }, timeout=30).json()
        err = pub.get("error") or {}
        if err.get("code") == 9007 or err.get("error_subcode") == 2207027:
            print(f"IG Reel still settling (attempt {pub_try + 1}/4), retrying in 10s...")
            time.sleep(10)
            continue
        break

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
    if not yt_url and not ig_id:
        lines.append("⚠️ Both YouTube and Instagram uploads failed — check GitHub Actions logs.")
    requests.post(f"https://api.telegram.org/bot{bot}/sendMessage", data={
        "chat_id": chat,
        "text": "\n".join(lines),
        "parse_mode": "HTML"
    })


def main():
    payload = json.loads(os.environ["PAYLOAD_JSON"])
    yt_url = None
    ig_id = None
    try:
        yt_url = upload_youtube_short(payload)
    except Exception as e:
        print("YouTube upload error:", e)
    try:
        ig_id = upload_instagram_reel(payload)
    except Exception as e:
        print("Instagram upload error:", e)
    notify_telegram(yt_url, ig_id, payload.get("title", "Daily Short"))
    if not yt_url and not ig_id:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
