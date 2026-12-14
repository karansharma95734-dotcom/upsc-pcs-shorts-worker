import json
import os
import time
import requests
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SHORTS_PLAYLIST_MAP = {
    "polity": (
        "UPSC & PCS Shorts — Polity & Governance",
        "45-second Prelims Shorts on Constitutional Articles, Parliament, Judiciary & Governance."
    ),
    "economy": (
        "UPSC & PCS Shorts — Economy & RBI",
        "45-second Prelims Shorts on RBI Monetary Tools, Inflation, Budget, FDI & Banking."
    ),
    "history": (
        "UPSC & PCS Shorts — History & Culture",
        "45-second Prelims Shorts on Ancient/Modern History, Architecture & Punjab Heritage."
    ),
    "geography": (
        "UPSC & PCS Shorts — Geography & Environment",
        "45-second Prelims Shorts on Rivers, Wetlands, Dams, Climate & Ecology."
    ),
}


def _resolve_shorts_playlist_meta(payload):
    theme = str(payload.get("theme", "")).lower().strip()
    if theme in SHORTS_PLAYLIST_MAP:
        return SHORTS_PLAYLIST_MAP[theme]
    tl = str(payload.get("title", "")).lower()
    if any(k in tl for k in ("economy", "rbi", "fiscal", "slr", "crr", "fdi", "cpi", "budget", "msp")):
        return SHORTS_PLAYLIST_MAP["economy"]
    if any(k in tl for k in ("treaty", "temple", "buddh", "rock edict", "ryotwari", "kuka", "sculpt", "history")):
        return SHORTS_PLAYLIST_MAP["history"]
    if any(k in tl for k in ("wetland", "river", "doab", "park", "nino", "dam", "indus", "geography")):
        return SHORTS_PLAYLIST_MAP["geography"]
    return SHORTS_PLAYLIST_MAP["polity"]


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
        print(f"Created YouTube Shorts Playlist: {playlist_title} ({playlist_id})")

    youtube.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
    ).execute()
    print(f"Added Short {video_id} to playlist '{playlist_title}' ({playlist_id})")
    return playlist_id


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
        return None, None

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
            "categoryId": "27"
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
    playlist_id = None
    if vid_id:
        try:
            pl_title, pl_desc = _resolve_shorts_playlist_meta(payload)
            playlist_id = _ensure_playlist_and_add_video(youtube, pl_title, pl_desc, vid_id)
        except Exception as pe:
            print("Shorts playlist assignment skipped:", pe)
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
    return (f"https://youtube.com/shorts/{vid_id}" if vid_id else None), playlist_id


def upload_instagram_reel(payload):
    ig_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    video_url = os.environ.get("REEL_VIDEO_URL", "").strip()
    if not (ig_id and token):
        print("Instagram credentials missing; skipping IG Reels upload.")
        return None

    caption = payload.get("caption", "#UPSC #PunjabPCS #Reels")
    try:
        me_res = requests.get(f"https://graph.facebook.com/v22.0/me", params={"fields": "id,name", "access_token": token}, timeout=15).json()
        ig_res = requests.get(f"https://graph.facebook.com/v22.0/{ig_id}", params={"fields": "id,username", "access_token": token}, timeout=15).json()
        print("IG token /me check:", me_res, "| IG account check:", ig_res)
        q_res = requests.get(
            f"https://graph.facebook.com/v22.0/{ig_id}/content_publishing_limit",
            params={"fields": "config,quota_usage", "access_token": token},
            timeout=15,
        ).json()
        print("IG publishing quota check:", q_res)
    except Exception as qe:
        print("IG quota check skipped:", qe)
    cid = None

    # Primary: Direct Resumable Upload (bypasses GitHub Release CDN/redirect issues)
    if os.path.exists("daily_short.mp4"):
        file_size = os.path.getsize("daily_short.mp4")
        r_init = requests.post(
            f"https://graph.facebook.com/v22.0/{ig_id}/media",
            data={
                "media_type": "REELS",
                "upload_type": "resumable",
                "caption": caption,
                "share_to_feed": "true",
                "access_token": token,
            },
            timeout=30,
        ).json()
        cid = r_init.get("id")
        upload_uri = r_init.get("uri")
        if cid and upload_uri:
            with open("daily_short.mp4", "rb") as vf:
                up_res = requests.post(
                    upload_uri,
                    headers={
                        "Authorization": f"OAuth {token}",
                        "offset": "0",
                        "file_size": str(file_size),
                        "Content-Type": "application/octet-stream",
                    },
                    data=vf.read(),
                    timeout=180,
                ).json()
            print("IG Resumable upload response:", up_res)
            if not up_res.get("success", True) and up_res.get("error"):
                cid = None
        else:
            print("IG Resumable init failed, falling back to video_url:", r_init)
            cid = None

    # Fallback: URL-based upload
    if not cid and video_url:
        for c_try in range(3):
            r1 = requests.post(f"https://graph.facebook.com/v22.0/{ig_id}/media", data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": token
            }, timeout=30).json()
            cid = r1.get("id")
            if cid:
                break
            print(f"IG Reel URL container attempt {c_try + 1}/3 failed:", r1)
            time.sleep(10)

    if not cid:
        print("IG Reel upload failed: could not create media container.")
        return None

    finished = False
    for attempt in range(36):
        time.sleep(5)
        st = requests.get(
            f"https://graph.facebook.com/v22.0/{cid}",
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
        pub = requests.post(f"https://graph.facebook.com/v22.0/{ig_id}/media_publish", data={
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


def notify_telegram(yt_url, ig_id, title, playlist_id=None, style="classic"):
    bot = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (bot and chat):
        return
    tag = " [2.5D Animated]" if str(style).lower() == "2.5d" else ""
    lines = [f"🎬 <b>Daily Short Video Published{tag}:</b> {title}"]
    if yt_url:
        lines.append(f"▶️ YouTube Shorts: {yt_url}")
    if playlist_id:
        lines.append(f"📂 Playlist: https://www.youtube.com/playlist?list={playlist_id}")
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
    raw_payload = os.environ.get("PAYLOAD_JSON", "").strip()
    if raw_payload:
        payload = json.loads(raw_payload)
    elif os.path.exists("payload.json"):
        with open("payload.json", "r", encoding="utf-8") as pf:
            payload = json.load(pf)
    else:
        raise RuntimeError("Neither PAYLOAD_JSON nor payload.json was provided.")

    skip_yt = os.environ.get("SKIP_YOUTUBE", "").strip().lower() in ("1", "true", "yes")
    yt_url = None
    playlist_id = None
    ig_id = None
    if not skip_yt:
        try:
            yt_url, playlist_id = upload_youtube_short(payload)
        except Exception as e:
            print("YouTube upload error:", e)
    else:
        print("SKIP_YOUTUBE=true; skipping YouTube upload.")
    try:
        ig_id = upload_instagram_reel(payload)
    except Exception as e:
        print("Instagram upload error:", e)
    notify_telegram(yt_url, ig_id, payload.get("title", "Daily Short"), playlist_id=playlist_id, style=payload.get("style", "classic"))
    if not yt_url and not ig_id:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
