import os
import subprocess
import asyncio
from pathlib import Path
from openai import OpenAI
import edge_tts
import requests   # 👈 for downloading from Dropbox

# ---------- CONFIG ----------
OUTPUT = "final_story.mp4"
VOICE = "ur-PK-AsadNeural"
MUSIC_FILE = "horror_music.mp3"
SAMPLE_VIDEOS = ["1.mp4", "2.mp4", "3.mp4","4.mp4","5.mp4","6.mp4","7.mp4"]
FADE_SEC = 1.0
FPS = 30
WIDTH, HEIGHT = 1280, 720
# ----------------------------

# ---------- DROPBOX LINKS (Direct Download) ----------
VIDEO_LINKS = {
    "1.mp4": "https://www.dropbox.com/scl/fi/vixxw0ogp0y36f0a0gxha/1.mp4?rlkey=ggw8jn2wu5v8brnp8oe7e26lx&dl=1",
    "2.mp4": "https://www.dropbox.com/scl/fi/fc9liwnczpvjw6swzxn2g/2.mp4?rlkey=rlczfnq4m9rgsqslgp83v5xr8&dl=1",
    "3.mp4": "https://www.dropbox.com/scl/fi/rzv5yrisgewgbmczaztt8/3.mp4?rlkey=jysltglyarngpt7c3zelaatjq&dl=1",
    "4.mp4": "https://www.dropbox.com/scl/fi/dxi4o4qnnhavbc80hwbr6/4.mp4?rlkey=jv8n826m88fvadwzqoj2yao4h&dl=1",
    "5.mp4": "https://www.dropbox.com/scl/fi/8blkl2rgc8e208eps1qdo/5.mp4?rlkey=tbv1fatu7p33gref5w237oamj&dl=1",
    "6.mp4": "https://www.dropbox.com/scl/fi/9c2rkzqiuw3gl8v85ouvg/6.mp4?rlkey=tvsqz4n1wq5pwtdd6i82e8i8b&dl=1",
    "7.mp4": "https://www.dropbox.com/scl/fi/v071si0lw9jxs54wlt5kw/7.mp4?rlkey=4ao4pf9kso6jbaps554o5jgoe&dl=1",
}

MUSIC_LINK = "https://www.dropbox.com/scl/fi/1iaa76bkichlwvf2gfg03/horror_music.mp3?rlkey=013c0oiwszcl2sxca415xmsly&dl=1"

# ---------- AUTO DOWNLOAD ----------
def auto_download():
    # Videos
    for fname, url in VIDEO_LINKS.items():
        if not Path(fname).exists():
            print(f"⬇ Downloading {fname} from Dropbox…")
            try:
                res = requests.get(url, stream=True, timeout=60)
                res.raise_for_status()
                with open(fname, "wb") as f:
                    for chunk in res.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                print(f"✅ Downloaded {fname}")
            except Exception as e:
                print(f"❌ Failed to download {fname}: {e}")

    # Music
    if not Path(MUSIC_FILE).exists():
        print("⬇ Downloading horror_music.mp3 from Dropbox…")
        try:
            res = requests.get(MUSIC_LINK, stream=True, timeout=60)
            res.raise_for_status()
            with open(MUSIC_FILE, "wb") as f:
                for chunk in res.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            print("✅ Downloaded horror_music.mp3")
        except Exception as e:
            print(f"❌ Failed to download horror_music.mp3: {e}")

auto_download()
# ------------------------------------------------------

def run(cmd, **kwargs):
    print("RUN:", " ".join(str(c) for c in cmd))
    subprocess.run(cmd, check=True, **kwargs)

def ffprobe_duration(path):
    p = subprocess.run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        return float(p.stdout.strip())
    except:
        return 0.0

# 1) Get story from tokenapi.py
try:
    from tokenapi import generate_story
except Exception:
    raise RuntimeError("tokenapi.generate_story() not found.")

print("📖 Fetching story...")
story_original = generate_story()
if not story_original:
    raise RuntimeError("No story returned.")
print(story_original)

# 2) Prepare OpenAI client
client = None
try:
    import tokenapi
    if hasattr(tokenapi, "client"):
        client = tokenapi.client
    elif hasattr(tokenapi, "GITHUB_TOKEN") and hasattr(tokenapi, "endpoint"):
        client = OpenAI(base_url=tokenapi.endpoint, api_key=tokenapi.GITHUB_TOKEN)
except:
    pass

if client is None:
    OPENAI_KEY = os.getenv("OPENAI_API_KEY")
    if not OPENAI_KEY:
        raise RuntimeError("No OpenAI client available.")
    client = OpenAI(api_key=OPENAI_KEY)

# 3) Translate to Urdu
translate_prompt = f"Is roman/angrezi story ko bilkul asliyat ke saath Urdu (Arabic script) mein translate karo:\n\n{story_original}"
resp = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[
        {"role":"system","content":"You are a professional Urdu translator."},
        {"role":"user","content":translate_prompt}
    ],
    temperature=0.3,
    max_tokens=800
)
story_urdu = resp.choices[0].message.content.strip()
print(story_urdu)

# 4) Generate Urdu TTS
voice_file = "story_voice.mp3"
async def _save_tts(text, out_path):
    communicate = edge_tts.Communicate(text, VOICE)
    await communicate.save(out_path)
asyncio.run(_save_tts(story_urdu, voice_file))

# ---------- VIDEO PIPELINE ----------
norm_videos = []
for v in SAMPLE_VIDEOS:
    if not Path(v).exists():
        print(f"⚠️ Missing: {v}")
        continue
    out = f"norm_{Path(v).stem}.mp4"
    run([
        "ffmpeg", "-y",
        "-i", v,
        "-vf", f"scale={WIDTH}:{HEIGHT},fps={FPS},format=yuv420p,setsar=1",
        "-r", str(FPS),
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ac", "2", "-ar", "44100",
        out
    ])
    norm_videos.append(out)

if not norm_videos:
    raise RuntimeError("No sample videos available.")

# Build sequence
narration_dur = ffprobe_duration(voice_file)
sequence, acc, i = [], 0.0, 0
while acc < narration_dur + 0.5:
    clip = norm_videos[i % len(norm_videos)]
    d = ffprobe_duration(clip)
    if d < FADE_SEC + 0.5:
        pad_out = f"pad_{Path(clip).stem}.mp4"
        min_len = FADE_SEC + 0.5
        run([
            "ffmpeg", "-y",
            "-i", clip,
            "-vf", f"tpad=stop_mode=clone:stop_duration={min_len - d},format=yuv420p",
            "-r", str(FPS),
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ac", "2", "-ar", "44100",
            pad_out
        ])
        clip = pad_out
        d = ffprobe_duration(clip)
    sequence.append((clip, d))
    acc += d
    i += 1

# Apply transitions
inputs, filter_parts = [], []
for idx, (clip, _) in enumerate(sequence):
    inputs.extend(["-i", clip])
    filter_parts.append(
        f"[{idx}:v]fps={FPS},scale={WIDTH}:{HEIGHT},format=yuv420p,setsar=1,settb=1/{FPS}[v{idx}];"
        f"[{idx}:a]aresample=async=1:first_pts=0[a{idx}]"
    )

v_prev, a_prev = "v0", "a0"
offset = sequence[0][1] - FADE_SEC
for idx in range(1, len(sequence)):
    v_cur, a_cur = f"v{idx}", f"a{idx}"
    v_out, a_out = f"v{idx}_out", f"a{idx}_out"
    safe_offset = max(0.0, offset)
    filter_parts.append(
        f"[{v_prev}][{v_cur}]xfade=transition=fade:duration={FADE_SEC}:offset={safe_offset}[{v_out}]"
    )
    filter_parts.append(
        f"[{a_prev}][{a_cur}]acrossfade=d={FADE_SEC}[{a_out}]"
    )
    v_prev, a_prev = v_out, a_out
    offset = safe_offset + sequence[idx][1] - FADE_SEC

filter_complex = ";".join(filter_parts)
transitioned_video = "transitioned_video.mp4"
run([
    "ffmpeg", "-y", *inputs,
    "-filter_complex", filter_complex,
    "-map", f"[{v_prev}]", "-map", f"[{a_prev}]",
    "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-ac", "2", "-ar", "44100",
    transitioned_video
])

# Trim video to narration duration
trimmed_video = "trimmed_video.mp4"
run([
    "ffmpeg", "-y", "-i", transitioned_video, "-t", str(narration_dur),
    "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-ac", "2", "-ar", "44100",
    trimmed_video
])

# Mix audio
if not Path(MUSIC_FILE).exists():
    print("⚠️ Background music not found:", MUSIC_FILE)
    run([
        "ffmpeg", "-y", "-i", trimmed_video, "-i", voice_file,
        "-filter_complex",
        "[0:a]volume=0.3[a0];[1:a]volume=5.0[a1];[a0][a1]amix=inputs=2:duration=first[aout]",
        "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", OUTPUT
    ])
else:
    run([
        "ffmpeg", "-y", "-i", trimmed_video, "-i", voice_file, "-i", MUSIC_FILE,
        "-filter_complex",
        "[0:a]volume=1.0[a0];[1:a]volume=1.5[a1];[2:a]volume=0.25[a2];"
        "[a0][a1][a2]amix=inputs=3:duration=first[aout]",
        "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", OUTPUT
    ])

print("\n✅ Final video ready:", OUTPUT)

# Cleanup
temp_files = norm_videos + [f for f in os.listdir() if f.startswith("pad_") and f.endswith(".mp4")]
temp_files += ["transitioned_video.mp4", "trimmed_video.mp4", voice_file, "mixed_audio.mp3"]
for f in temp_files:
    try:
        if Path(f).exists() and Path(f) != Path(OUTPUT):
            os.remove(f)
            print(f"🗑️ Deleted temp file: {f}")
    except Exception as e:
        print(f"⚠️ Could not delete {f}: {e}")

# Upload to YouTube
print("📤 Uploading to YouTube...")
from googleapiclient.discovery import build
import pickle

TOKEN_PATH = "token.pickle"
VIDEO_TITLE = "Daily Horror Story"
VIDEO_TAGS = ["horror", "urdu", "story", "ai", "daily"]
VIDEO_PRIVACY = "public"

if not Path(TOKEN_PATH).exists():
    raise RuntimeError("❌ token.pickle not found. Cannot authenticate YouTube upload.")

with open(TOKEN_PATH, "rb") as f:
    creds = pickle.load(f)

youtube = build("youtube", "v3", credentials=creds)
body = {
    "snippet": {
        "title": VIDEO_TITLE,
        "description": story_urdu + "\n\nGenerated and uploaded automatically.",
        "tags": VIDEO_TAGS
    },
    "status": {"privacyStatus": VIDEO_PRIVACY}
}

try:
    request = youtube.videos().insert(
        part="snippet,status", body=body, media_body=OUTPUT
    )
    response = request.execute()
    print("✅ Upload successful. Video ID:", response.get("id"))
except Exception as e:
    print("❌ Upload failed:", e)

try:
    if Path(OUTPUT).exists():
        os.remove(OUTPUT)
        print(f"🧹 Deleted final video: {OUTPUT}")
except Exception as e:
    print(f"⚠️ Could not delete final video: {e}")
