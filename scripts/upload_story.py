import os, json, base64, subprocess, textwrap, requests
from pathlib import Path
from urllib.parse import quote
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = Path(".")
OUT = ROOT / "output"
IMG = OUT / "images"
OUT.mkdir(exist_ok=True)
IMG.mkdir(exist_ok=True)

PARTS = [Path(f"stories/parts/calendar_part{i}.txt") for i in range(1, 6)]
STATE = Path("stories/next_part.txt")
part = int(STATE.read_text().strip()) if STATE.exists() else 1

if part > len(PARTS):
    print("All calendar story parts completed.")
    raise SystemExit(0)

story = PARTS[part-1].read_text(encoding="utf-8").strip()
(OUT / "story.txt").write_text(story, encoding="utf-8")

# Wikimedia Commons images. Downloaded automatically, free to reuse
# under the respective public-domain/CC0 licenses.
files = [
    "Calendario egizio.jpg",
    "Ishtar Gate at the Ancient City of Babylon.png",
    "Passing lion Babylon AO21118.jpg",
    "Roman-calendar.png",
    "Inter gravissimas.jpg"
]

for i, name in enumerate(files, 1):
    target = IMG / f"scene{i}.jpg"
    url = "https://commons.wikimedia.org/wiki/Special:FilePath/" + quote(name) + "?width=1600"
    response = requests.get(
        url, headers={"User-Agent": "HindiStoriesAutomation/1.0"},
        timeout=60
    )
    response.raise_for_status()
    if not response.headers.get("Content-Type", "").startswith("image/"):
        raise RuntimeError(f"Image download failed: {name}")
    target.write_bytes(response.content)
    print("Downloaded scene", i, name)

# Hindi male narration
subprocess.run([
    "edge-tts", "--voice", "hi-IN-MadhurNeural",
    "--text", story, "--write-media", str(OUT / "voice.mp3")
], check=True)

duration = float(subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", str(OUT / "voice.mp3")
], text=True).strip())

# Split narration duration into five visual scenes
scene_duration = duration / 5
scene_files = []

for i in range(1, 6):
    target = OUT / f"scene{i}.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-framerate", "30",
        "-i", str(IMG / f"scene{i}.jpg"),
        "-t", str(scene_duration),
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,"
        "zoompan=z='min(zoom+0.0005,1.08)':d=1:s=1080x1920:fps=30,"
        "format=yuv420p",
        "-an", "-c:v", "libx264", "-preset", "veryfast",
        str(target)
    ], check=True)
    scene_files.append(target)

concat_list = OUT / "list.txt"
concat_list.write_text(
    "".join(f"file '{p.resolve()}'\n" for p in scene_files),
    encoding="utf-8"
)

silent_video = OUT / "silent.mp4"
subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0",
    "-i", str(concat_list), "-c", "copy", str(silent_video)
], check=True)

# Hindi subtitles
lines = textwrap.wrap(story, width=28)
chunk = duration / max(1, len(lines))

def stamp(t):
    ms = int(t * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

srt = []
for i, line in enumerate(lines):
    start = i * chunk
    end = min(duration, (i + 1) * chunk)
    srt.extend([str(i+1), f"{stamp(start)} --> {stamp(end)}", line, ""])

(OUT / "captions.srt").write_text("\n".join(srt), encoding="utf-8")

font = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
if not Path(font).exists():
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

final_video = OUT / "calendar-part.mp4"
subprocess.run([
    "ffmpeg", "-y", "-i", str(silent_video),
    "-i", str(OUT / "voice.mp3"),
    "-vf",
    f"subtitles={OUT / 'captions.srt'}:"
    "force_style='FontName=Noto Sans Devanagari,FontSize=25,"
    "PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,"
    "BorderStyle=1,Outline=2,Alignment=2,MarginV=180'",
    "-map", "0:v", "-map", "1:a",
    "-c:v", "libx264", "-preset", "veryfast",
    "-pix_fmt", "yuv420p", "-c:a", "aac",
    "-shortest", "-movflags", "+faststart", str(final_video)
], check=True)

# Decode GitHub secret and authenticate YouTube
encoded = os.environ["YOUTUBE_TOKEN_JSON"].strip()
token_json = base64.b64decode(encoded, validate=True).decode("utf-8")
info = json.loads(token_json)

creds = Credentials.from_authorized_user_info(
    info, ["https://www.googleapis.com/auth/youtube.upload"]
)
if creds.expired and creds.refresh_token:
    creds.refresh(Request())

youtube = build("youtube", "v3", credentials=creds)

title = f"कैलेंडर और नए साल का इतिहास | भाग {part}"
description = (
    f"कैलेंडर और नए साल के इतिहास की हिंदी कहानी। भाग {part}।\n\n"
    "Visual sources: Wikimedia Commons\n"
    "https://commons.wikimedia.org/wiki/File:Calendario_egizio.jpg\n"
    "https://commons.wikimedia.org/wiki/File:Ishtar_Gate_at_the_Ancient_City_of_Babylon.png\n"
    "https://commons.wikimedia.org/wiki/File:Passing_lion_Babylon_AO21118.jpg\n"
    "https://commons.wikimedia.org/wiki/File:Roman-calendar.png\n"
    "https://commons.wikimedia.org/wiki/File:Inter_gravissimas.jpg"
)

request = youtube.videos().insert(
    part="snippet,status",
    body={
        "snippet": {
            "title": title,
            "description": description,
            "categoryId": "22",
            "tags": ["Hindi story", "Calendar history", "New Year"]
        },
        "status": {
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": False
        }
    },
    media_body=MediaFileUpload(
        str(final_video), mimetype="video/mp4", resumable=True
    )
)

result = request.execute()
print("PRIVATE VIDEO UPLOADED:", result.get("id"))

STATE.write_text(str(part + 1) + "\n", encoding="utf-8")
