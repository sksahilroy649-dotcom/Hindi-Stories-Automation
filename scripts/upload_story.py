import os, json, base64, subprocess, textwrap
from pathlib import Path
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = Path(".")
PARTS = [ROOT / "stories/parts" / f"calendar_part{i}.txt" for i in range(1, 6)]
STATE = ROOT / "stories/next_part.txt"
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)

part = int(STATE.read_text().strip()) if STATE.exists() else 1
if part > len(PARTS):
    print("Calendar story is complete; no more parts to upload.")
    raise SystemExit(0)

story = PARTS[part - 1].read_text(encoding="utf-8").strip()
(OUT / "story.txt").write_text(story, encoding="utf-8")

subprocess.run([
    "edge-tts", "--voice", "hi-IN-MadhurNeural",
    "--text", story, "--write-media", str(OUT / "voice.mp3")
], check=True)

duration = float(subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", str(OUT / "voice.mp3")
], text=True).strip())

# Create a vertical video with a clean animated background and Hindi story captions.
# This first free version uses typography and motion graphics, not AI-generated pictures.
font = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
if not Path(font).exists():
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

wrapped = "\n".join(textwrap.wrap(story, width=30))
(OUT / "caption.txt").write_text(wrapped, encoding="utf-8")

safe_title = f"कैलेंडर और नए साल का इतिहास | भाग {part}"
(OUT / "title.txt").write_text(safe_title, encoding="utf-8")

# Subtitle file: show the narration as readable multi-line Hindi captions.
lines = textwrap.wrap(story, width=28)
chunk = max(3.0, duration / max(1, len(lines)))
def stamp(t):
    ms = int(t * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"
srt = []
for i, line in enumerate(lines):
    start, end = i * chunk, min(duration, (i + 1) * chunk)
    srt += [str(i+1), f"{stamp(start)} --> {stamp(end)}", line, ""]
(OUT / "captions.srt").write_text("\n".join(srt), encoding="utf-8")

subprocess.run([
    "ffmpeg", "-y", "-f", "lavfi", "-i",
    f"color=c=#101b36:s=1080x1920:r=30:d={duration}",
    "-i", str(OUT / "voice.mp3"),
    "-vf", f"drawbox=x=55:y=120:w=970:h=250:color=#d49b37@0.95:t=fill,drawtext=fontfile={font}:text='कैलेंडर का इतिहास':fontcolor=white:fontsize=54:x=(w-text_w)/2:y=205,subtitles={OUT / 'captions.srt'}:force_style='FontName=Noto Sans Devanagari,FontSize=25,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BorderStyle=1,Outline=2,Alignment=2,MarginV=180'",
    "-t", str(duration), "-r", "30", "-c:v", "libx264",
    "-preset", "veryfast", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "128k", "-shortest",
    "-movflags", "+faststart", str(OUT / "calendar-part.mp4")
], check=True)

encoded = os.environ["YOUTUBE_TOKEN_JSON"].strip()
token_json = base64.b64decode(encoded).decode("utf-8")
info = json.loads(token_json)
creds = Credentials.from_authorized_user_info(
    info, ["https://www.googleapis.com/auth/youtube.upload"]
)
if creds.expired and creds.refresh_token:
    creds.refresh(Request())

youtube = build("youtube", "v3", credentials=creds)
request = youtube.videos().insert(
    part="snippet,status",
    body={
        "snippet": {
            "title": safe_title,
            "description": f"कैलेंडर और नए साल के इतिहास की कहानी। यह भाग {part} है।",
            "categoryId": "22",
            "tags": ["Hindi story", "Calendar history", "New Year", "Hindi facts"]
        },
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}
    },
    media_body=MediaFileUpload(str(OUT / "calendar-part.mp4"), mimetype="video/mp4", resumable=True)
)
response = request.execute()
print("Uploaded privately:", response.get("id"))

STATE.write_text(str(part + 1) + "\n", encoding="utf-8")
