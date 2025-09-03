import os
import subprocess
import asyncio
from pathlib import Path
from openai import OpenAI
import edge_tts

# ---------- CONFIG ----------
OUTPUT = "final_story.mp4"
VOICE = "ur-PK-AsadNeural"
MUSIC_FILE = "horror_music.mp3"
SAMPLE_VIDEOS = ["1.mp4", "2.mp4", "3.mp4","4.mp4","5.mp4","6.mp4","7.mp4"]
FADE_SEC = 1.0
FPS = 30
WIDTH, HEIGHT = 1280, 720
# ----------------------------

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

# 5) Normalize sample videos (AUDIO PRESERVED)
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

# 6) Build sequence
narration_dur = ffprobe_duration(voice_file)
sequence = []
acc = 0.0
i = 0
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

# 7) Apply crossfade transitions (VIDEO + AUDIO)
inputs = []
filter_parts = []
for idx, (clip, _) in enumerate(sequence):
    inputs.extend(["-i", clip])
    filter_parts.append(
        f"[{idx}:v]fps={FPS},scale={WIDTH}:{HEIGHT},format=yuv420p,setsar=1,settb=1/{FPS}[v{idx}];"
        f"[{idx}:a]aresample=async=1:first_pts=0[a{idx}]"
    )

v_prev = "v0"
a_prev = "a0"
offset = sequence[0][1] - FADE_SEC
for idx in range(1, len(sequence)):
    v_cur = f"v{idx}"
    a_cur = f"a{idx}"
    v_out = f"v{idx}_out"
    a_out = f"a{idx}_out"
    safe_offset = max(0.0, offset)
    filter_parts.append(
        f"[{v_prev}][{v_cur}]xfade=transition=fade:duration={FADE_SEC}:offset={safe_offset}[{v_out}]"
    )
    filter_parts.append(
        f"[{a_prev}][{a_cur}]acrossfade=d={FADE_SEC}[{a_out}]"
    )
    v_prev = v_out
    a_prev = a_out
    offset = safe_offset + sequence[idx][1] - FADE_SEC

filter_complex = ";".join(filter_parts)
transitioned_video = "transitioned_video.mp4"
run([
    "ffmpeg", "-y",
    *inputs,
    "-filter_complex", filter_complex,
    "-map", f"[{v_prev}]", "-map", f"[{a_prev}]",
    "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-ac", "2", "-ar", "44100",
    transitioned_video
])

# 8) Trim transitioned video to narration duration (audio preserved)
trimmed_video = "trimmed_video.mp4"
run([
    "ffmpeg", "-y", "-i", transitioned_video, "-t", str(narration_dur),
    "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-ac", "2", "-ar", "44100",
    trimmed_video
])

# 9) Mix original video audio + narration + background music (narration louder)
if not Path(MUSIC_FILE).exists():
    print("⚠️ Background music not found:", MUSIC_FILE)
    run([
        "ffmpeg", "-y",
        "-i", trimmed_video, "-i", voice_file,
        "-filter_complex",
        "[0:a]volume=0.3[a0];"
        "[1:a]volume=5.0[a1];"
        "[a0][a1]amix=inputs=2:duration=first[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", OUTPUT
    ])
else:
    run([
        "ffmpeg", "-y",
        "-i", trimmed_video, "-i", voice_file, "-i", MUSIC_FILE,
        "-filter_complex",
        "[0:a]volume=1.0[a0];"
        "[1:a]volume=1.5[a1];"
        "[2:a]volume=0.25[a2];"
        "[a0][a1][a2]amix=inputs=3:duration=first[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", OUTPUT
    ])

print("\n✅ Final video ready:", OUTPUT)

# 10) Cleanup - remove all temp files except final output
temp_files = []

# normalized and padded clips
temp_files.extend(norm_videos)
temp_files.extend([f for f in os.listdir() if f.startswith("pad_") and f.endswith(".mp4")])

# other intermediates
temp_files.extend([
    transitioned_video,
    trimmed_video,
    voice_file,
    "mixed_audio.mp3"
])

# delete them
for f in temp_files:
    try:
        if Path(f).exists() and Path(f) != Path(OUTPUT):
            os.remove(f)
            print(f"🗑️ Deleted temp file: {f}")
    except Exception as e:
        print(f"⚠️ Could not delete {f}: {e}")



# 11) Upload to YouTube using token.pickle
print("📤 Uploading to YouTube...")

from googleapiclient.discovery import build
import pickle

TOKEN_PATH = "token.pickle"
CLIENT_SECRET = "secret_client.json"
VIDEO_TITLE = "Daily Horror Story"
VIDEO_TAGS = ["horror", "urdu", "story", "ai", "daily"]
VIDEO_PRIVACY = "public"

if not Path(TOKEN_PATH).exists():
    raise RuntimeError("❌ token.pickle not found. Cannot authenticate YouTube upload.")

# Load credentials
with open(TOKEN_PATH, "rb") as f:
    creds = pickle.load(f)

youtube = build("youtube", "v3", credentials=creds)

# Prepare metadata
body = {
    "snippet": {
        "title": VIDEO_TITLE,
        "description": story_urdu + "\n\nGenerated and uploaded automatically.",
        "tags": VIDEO_TAGS
    },
    "status": {
        "privacyStatus": VIDEO_PRIVACY
    }
}

# Upload
try:
    with open(OUTPUT, "rb") as video_file:
        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=OUTPUT
        )
        response = request.execute()
        print("✅ Upload successful. Video ID:", response.get("id"))
except Exception as e:
    print("❌ Upload failed:", e)

# 12) Final cleanup — delete final_story.mp4 after upload
try:
    if Path(OUTPUT).exists():
        os.remove(OUTPUT)
        print(f"🧹 Deleted final video: {OUTPUT}")
except Exception as e:
    print(f"⚠️ Could not delete final video: {e}")