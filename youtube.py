"""Upload a finished video to the owner's YouTube channel through Google's official API.

Usage: python youtube.py connect     once: opens Google's own sign-in page in the browser
       python youtube.py 0004        uploads videos/0004/video.mp4 with its title, description and tags
Needs client_secret*.json from Google Cloud in this folder. The sign-in is stored in youtube_token.json. Neither may be shared.
"""
import json, sys, time

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from animate import ROOT

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
TOKEN = ROOT / "youtube_token.json"


def connect():
    secret = next(ROOT.glob("client_secret*.json"), None)
    if not secret:
        raise SystemExit("client_secret file nahi mili. Google Cloud se download karke evil-mango folder mein rakhein.")
    creds = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES).run_local_server(port=0, timeout_seconds=300)
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    print("YouTube jur gaya")


def upload(vid):
    path = ROOT / "videos" / vid / "story.json"
    story, video = json.loads(path.read_text(encoding="utf-8")), path.parent / "video.mp4"
    if story.get("youtube"):
        raise SystemExit("Yeh video pehle hi upload ho chuki hai")
    if not TOKEN.exists():
        raise SystemExit("YouTube abhi nahi jura")
    if not video.exists() or not story.get("seo"):
        raise SystemExit("Video ya title abhi tayyar nahi")
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds.valid:
        creds.refresh(Request())
        TOKEN.write_text(creds.to_json(), encoding="utf-8")
    clean = lambda t: t.replace("<", "").replace(">", "")
    seo = story["seo"]
    body = {"snippet": {"title": clean(seo["best"])[:100], "description": clean(seo["description"]), "tags": seo["tags"], "categoryId": "23"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    request = build("youtube", "v3", credentials=creds, cache_discovery=False).videos().insert(
        part="snippet,status", body=body, media_body=MediaFileUpload(str(video), mimetype="video/mp4", chunksize=4 << 20, resumable=True))
    answer = None
    while answer is None:
        _, answer = request.next_chunk(num_retries=5)
    story = json.loads(path.read_text(encoding="utf-8"))
    story["youtube"] = {"id": answer["id"], "date": time.strftime("%Y-%m-%d"), "privacy": answer.get("status", {}).get("privacyStatus")}
    path.write_text(json.dumps(story, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Upload ho gayi: https://youtu.be/{answer['id']} ({story['youtube']['privacy']})")


if __name__ == "__main__":
    connect() if sys.argv[1] == "connect" else upload(sys.argv[1])
