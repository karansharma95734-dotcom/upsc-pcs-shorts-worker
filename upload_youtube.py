"""Uploads rendered YouTube video(s) via YouTube Data API v3."""
import json
import os
import sys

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
    body = {
        "snippet": {
            "title": (f"{title} #Shorts")[:100] if is_short else title[:100],
            "description": description,
            "categoryId": "27",  # Education
        },
        "status": {"privacyStatus": os.environ.get("YT_PRIVACY", "public")},
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)
    resp = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
    kind = "Short" if is_short else "16:9"
    print(f"YouTube {kind} uploaded: https://youtu.be/{resp['id']}")


if __name__ == "__main__":
    plan = load_plan()
    targets = []
    if OUTPUT_FORMAT in ("9x16", "both") and os.path.exists("out/explainer_9x16.mp4"):
        targets.append(("out/explainer_9x16.mp4", True))
    if OUTPUT_FORMAT in ("16x9", "both") and os.path.exists("out/explainer_16x9.mp4"):
        targets.append(("out/explainer_16x9.mp4", False))

    if "--publish" not in sys.argv:
        print(f"[DRY RUN] Verified videos ready for YouTube (format={OUTPUT_FORMAT}):")
        for path, is_short in targets:
            print(f"  {'Short (9:16)' if is_short else 'Full (16:9)'}: {path}")
        print("  Title:      ", plan["yt_title"])
        sys.exit(0)

    if not targets:
        raise RuntimeError(f"No rendered MP4 found for OUTPUT_FORMAT={OUTPUT_FORMAT}")

    for path, is_short in targets:
        upload_youtube(path, plan["yt_title"], plan["yt_description"], is_short=is_short)
