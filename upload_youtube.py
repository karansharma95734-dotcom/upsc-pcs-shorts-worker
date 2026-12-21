"""Uploads rendered YouTube video(s) + Instagram Reels (verified direct-MP4 fallback) + Telegram alert."""
import json
import os
import sys
import time
import requests

OUTPUT_FORMAT = os.environ.get("OUTPUT_FORMAT", "9x16").strip().lower()  # 9x16 | 16x9 | both


def load_plan():
    with open("build/scene_plan.json", "r", encoding="utf-8") as f:
        return json.load(f)


def upload_youtube(video_path: str, title: str, description: str, is_short: bool):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
    )
    yt = build("youtube", "v3", credentials=creds)
    yt_title = (f"{title} #Shorts")[:100] if is_short else title[:100]
    if is_short and "#shorts" not in title.lower():
        yt_title = (f"{title[:90]} #Shorts")[:100]
    body = {
        "snippet": {
            "title": yt_title,
            "description": description,
            "categoryId": "27",  # Education
        },
        "status": {
            "privacyStatus": os.environ.get("YT_PRIVACY", "public"),
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)
    resp = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
    vid_id = resp["id"]
    url = f"https://youtube.com/shorts/{vid_id}" if is_short else f"https://youtu.be/{vid_id}"
    print(f"YouTube {'Short' if is_short else '16:9'} uploaded: {url}")
    return url


def _upload_temp_public_url(video_path: str) -> str:
    """Uploads a temporary direct-MP4 public URL for Instagram's video_url fallback."""
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}

    def _is_direct_mp4(url: str) -> bool:
        try:
            hr = requests.get(
                url,
                headers={**headers, "Range": "bytes=0-1023"},
                timeout=15,
                allow_redirects=True,
            )
            ct = hr.headers.get("Content-Type", "").lower()
            ok = hr.status_code in (200, 206) and "text/html" not in ct and len(hr.content) > 200
            if not ok:
                print(f"Skipping non-direct URL ({hr.status_code}, {ct}): {url}")
            return ok
        except Exception as ve:
            print("URL verify failed:", ve)
            return False

    # 1. uguu.se FIRST (direct MP4 bytes, fast, zero HTML wrapper)
    try:
        with open(video_path, "rb") as vf:
            r = requests.post(
                "https://uguu.se/upload",
                files={"files[]": ("reel.mp4", vf, "video/mp4")},
                headers=headers,
                timeout=120,
            )
        if r.status_code == 200:
            files = r.json().get("files") or []
            if files and files[0].get("url", "").startswith("https://"):
                dl_url = files[0]["url"].strip()
                if _is_direct_mp4(dl_url):
                    print("Temp Reel URL ready (uguu):", dl_url)
                    return dl_url
        print("uguu upload failed:", r.status_code, r.text[:160])
    except Exception as e:
        print("uguu exception:", e)

    # 2. tmpfiles.org -> /dl/ direct URL (verified non-HTML)
    try:
        with open(video_path, "rb") as vf:
            r = requests.post(
                "https://tmpfiles.org/api/v1/upload",
                files={"file": ("reel.mp4", vf, "video/mp4")},
                headers=headers,
                timeout=120,
            )
        if r.status_code == 200:
            raw_url = r.json().get("data", {}).get("url", "").strip()
            if raw_url.startswith("https://tmpfiles.org/"):
                dl_url = raw_url.replace("https://tmpfiles.org/", "https://tmpfiles.org/dl/", 1)
                if _is_direct_mp4(dl_url):
                    print("Temp Reel URL ready (tmpfiles):", dl_url)
                    return dl_url
        print("tmpfiles upload failed:", r.status_code, r.text[:160])
    except Exception as e:
        print("tmpfiles exception:", e)

    # 3. litterbox.catbox.moe with browser User-Agent
    try:
        with open(video_path, "rb") as vf:
            r = requests.post(
                "https://litterbox.catbox.moe/resources/internals/api.php",
                data={"reqtype": "fileupload", "time": "1h"},
                files={"fileToUpload": ("reel.mp4", vf, "video/mp4")},
                headers=headers,
                timeout=120,
            )
        url = r.text.strip()
        if r.status_code == 200 and url.startswith("https://") and _is_direct_mp4(url):
            print("Temp Reel URL ready (litterbox):", url)
            return url
        print("litterbox upload failed:", r.status_code, url[:160])
    except Exception as e:
        print("litterbox exception:", e)

    return ""


def upload_instagram_reel(video_path: str, caption: str):
    ig_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    if not (ig_id and token):
        print("Instagram credentials missing; skipping IG Reels upload.")
        return None
    if not os.path.exists(video_path):
        print(f"IG Reel file missing: {video_path}")
        return None

    cid = None
    file_size = os.path.getsize(video_path)

    # 1. Try direct resumable upload first
    try:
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
            with open(video_path, "rb") as vf:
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
            if up_res.get("success") is not True:
                print("IG Resumable upload failed; switching to video_url fallback.")
                cid = None
        else:
            print("IG Resumable init failed; switching to video_url fallback:", r_init)
            cid = None
    except Exception as re_err:
        print("IG Resumable exception; switching to video_url fallback:", re_err)
        cid = None

    # 2. Fallback: public direct-MP4 video_url upload
    if not cid:
        video_url = os.environ.get("REEL_VIDEO_URL", "").strip() or _upload_temp_public_url(video_path)
        if not video_url:
            print("IG Reel upload failed: no video_url available.")
            return None
        for c_try in range(3):
            r1 = requests.post(
                f"https://graph.facebook.com/v22.0/{ig_id}/media",
                data={
                    "media_type": "REELS",
                    "video_url": video_url,
                    "caption": caption,
                    "share_to_feed": "true",
                    "access_token": token,
                },
                timeout=30,
            ).json()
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
            timeout=30,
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
        print("IG Reel did not finish within 180s; attempting publish anyway.")

    time.sleep(3)
    pub = {}
    for pub_try in range(4):
        pub = requests.post(
            f"https://graph.facebook.com/v22.0/{ig_id}/media_publish",
            data={"creation_id": cid, "access_token": token},
            timeout=30,
        ).json()
        err = pub.get("error") or {}
        if err.get("code") == 9007 or err.get("error_subcode") == 2207027:
            print(f"IG Reel still settling (attempt {pub_try + 1}/4), retrying in 10s...")
            time.sleep(10)
            continue
        break

    print("Published IG Reel:", pub)
    return pub.get("id")


def notify_telegram(yt_url, ig_id, title, is_short: bool):
    bot = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (bot and chat):
        return
    label = "Opuscar Short" if is_short else "Opuscar 16:9 Video"
    lines = [f"🎬 <b>{label} Published:</b> {title}"]
    if yt_url:
        lines.append(f"▶️ YouTube: {yt_url}")
    if ig_id:
        lines.append(f"📸 Instagram Reel ID: <code>{ig_id}</code>")
    if not yt_url and not ig_id:
        lines.append("⚠️ Upload failed — check GitHub Actions logs.")
    requests.post(
        f"https://api.telegram.org/bot{bot}/sendMessage",
        data={"chat_id": chat, "text": "\n".join(lines), "parse_mode": "HTML"},
        timeout=20,
    )


if __name__ == "__main__":
    plan = load_plan()
    targets = []
    if OUTPUT_FORMAT in ("9x16", "both") and os.path.exists("out/explainer_9x16.mp4"):
        targets.append(("out/explainer_9x16.mp4", True))
    if OUTPUT_FORMAT in ("16x9", "both") and os.path.exists("out/explainer_16x9.mp4"):
        targets.append(("out/explainer_16x9.mp4", False))

    if "--publish" not in sys.argv:
        print(f"[DRY RUN] Verified videos ready (format={OUTPUT_FORMAT}):")
        for path, is_short in targets:
            print(f"  {'Short (9:16) -> YT + IG' if is_short else 'Full (16:9) -> YT'}: {path}")
        print("  Title:", plan["yt_title"])
        sys.exit(0)

    if not targets:
        raise RuntimeError(f"No rendered MP4 found for OUTPUT_FORMAT={OUTPUT_FORMAT}")

    caption = f"{plan['yt_title']}\n\n{plan['yt_description']}\n#UPSC #PunjabPCS #Reels #IAS #PCS"
    for path, is_short in targets:
        yt_url = None
        ig_id = None
        try:
            yt_url = upload_youtube(path, plan["yt_title"], plan["yt_description"], is_short=is_short)
        except Exception as e:
            print("YouTube upload error:", e)
        if is_short:
            try:
                ig_id = upload_instagram_reel(path, caption)
            except Exception as e:
                print("Instagram upload error:", e)
        notify_telegram(yt_url, ig_id, plan["yt_title"], is_short=is_short)
