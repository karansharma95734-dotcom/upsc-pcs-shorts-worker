import json
import os
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

PLAYLIST_MAP = {
    "ca": (
        "Daily PIB & Current Affairs Deep Dives (UPSC & State PCS)",
        "Daily 16:9 deep-dive lectures covering PIB releases, Govt. Schemes, India & State PCS Current Affairs."
    ),
    "polity": (
        "Indian Polity & Constitution Masterclasses (UPSC & PCS)",
        "High-yield Prelims masterclasses on Constitutional Articles, Parliament, Judiciary & Governance."
    ),
    "economy": (
        "Indian Economy, RBI & Budget Masterclasses (UPSC & PCS)",
        "Prelims concept breakdowns on RBI Monetary Policy, Fiscal Indicators, MSP, Banking & Budget."
    ),
    "history": (
        "History, Art & Culture Masterclasses (UPSC & PCS)",
        "Chronology, architecture, Sikh history, and freedom struggle masterclasses for UPSC & State PCS."
    ),
    "geography": (
        "Geography, Rivers & Environment Masterclasses (UPSC & PCS)",
        "River basins, wetlands, monsoon mechanisms, and ecology masterclasses for UPSC & State PCS."
    ),
}


def _resolve_playlist_meta(payload):
    theme = str(payload.get("theme", "")).lower().strip()
    if theme in PLAYLIST_MAP:
        return PLAYLIST_MAP[theme]
    tl = str(payload.get("title", "")).lower()
    if any(k in tl for k in ("pib", "current affairs", "daily", "scheme", "digest")):
        return PLAYLIST_MAP["ca"]
    if any(k in tl for k in ("economy", "rbi", "fiscal", "budget", "monetary", "slr", "crr", "msp")):
        return PLAYLIST_MAP["economy"]
    if any(k in tl for k in ("history", "buddh", "jain", "sikh", "treaty", "temple", "revenue", "movement")):
        return PLAYLIST_MAP["history"]
    if any(k in tl for k in ("river", "wetland", "dam", "monsoon", "el nino", "geography", "environment")):
        return PLAYLIST_MAP["geography"]
    if any(k in tl for k in ("polity", "article", "bill", "parliament", "writ", "emergency", "constitution")):
        return PLAYLIST_MAP["polity"]
    return (
        "UPSC & State PCS Prelims Masterclasses",
        "Complete 16:9 Prelims masterclasses for UPSC CSE, Punjab PCS, UPPSC & BPSC."
    )


def _ensure_playlist_and_add_video(youtube, playlist_title, playlist_desc, video_id):
    playlist_id = None
    req = youtube.playlists().list(part="snippet", mine=True, maxResults=50)
    while req is not None:
        resp = req.execute()
        for item in resp.get("items", []):
            if item.get("snippet", {}).get("title", "").strip().lower() == playlist_title.strip().lower():
                playlist_id = item["id"]
                break
        if playlist_id:
            break
        req = youtube.playlists().list_next(req, resp)

    if not playlist_id:
        created = youtube.playlists().insert(
            part="snippet,status",
            body={
                "snippet": {"title": playlist_title, "description": playlist_desc},
                "status": {"privacyStatus": "public"},
            },
        ).execute()
        playlist_id = created["id"]
        print(f"Created YouTube Playlist: {playlist_title} ({playlist_id})")

    youtube.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
    ).execute()
    print(f"Added video {video_id} to playlist '{playlist_title}' ({playlist_id})")
    return playlist_id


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

    playlist_title, playlist_desc = _resolve_playlist_meta(payload)
    playlist_id = None
    if vid_id:
        try:
            playlist_id = _ensure_playlist_and_add_video(youtube, playlist_title, playlist_desc, vid_id)
        except Exception as pe:
            print("Playlist assignment skipped (ensure youtube.force-ssl scope in YT_REFRESH_TOKEN):", pe)

    bot = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if bot and chat and vid_id:
        pl_line = f"\n📂 Playlist: https://www.youtube.com/playlist?list={playlist_id}" if playlist_id else ""
        requests.post(f"https://api.telegram.org/bot{bot}/sendMessage", data={
            "chat_id": chat,
            "text": f"🎥 <b>Daily 16:9 YouTube Video Published:</b> {title}\n▶️ https://youtu.be/{vid_id}{pl_line}",
            "parse_mode": "HTML"
        })


if __name__ == "__main__":
    main()
