import os
import subprocess
import whisper
import requests
import json

OUTPUT_DIR = "/tmp/output"
os.makedirs(OUTPUT_DIR, exist_ok=True)

SEARCH_QUERY = os.environ["SEARCH_QUERY"]
SUBWAY_SURFER_URL = os.environ["SUBWAY_SURFER_URL"]
CHANNEL_1_TOKEN = os.environ["CHANNEL_1_TOKEN"]
CHANNEL_2_TOKEN = os.environ["CHANNEL_2_TOKEN"]
CHANNEL_1_NICHE = os.environ["CHANNEL_1_NICHE"]
CHANNEL_2_NICHE = os.environ["CHANNEL_2_NICHE"]
GROQ_API_KEY = os.environ["GROQ_API_KEY"]

main_clip = f"{OUTPUT_DIR}/main_clip.mp4"
subway_clip = f"{OUTPUT_DIR}/subway_clip.mp4"
subway_trimmed = f"{OUTPUT_DIR}/subway_trimmed.mp4"
srt_file = f"{OUTPUT_DIR}/main_clip.srt"
final_video = f"{OUTPUT_DIR}/final_video.mp4"

def format_timestamp(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def generate_metadata(transcript_preview, source, niche, style):
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    prompt = (
        f"You are a YouTube metadata writer for a {niche} channel. "
        f"Based on this transcript preview: '{transcript_preview}' from '{source}', "
        f"write a {style} YouTube title under 80 characters, a 2-sentence description "
        f"with hashtags, and 10 tags. Return only JSON with keys: title, description, tags."
    )
    body = {
        "model": "llama3-8b-8192",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7
    }
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers=headers,
        json=body
    )
    content = response.json()["choices"][0]["message"]["content"]
    content = content.replace("```json", "").replace("```", "").strip()
    return json.loads(content)

def upload_to_youtube(token, title, description, tags, video_path):
    headers = {"Authorization": f"Bearer {token}"}
    metadata = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "22"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }
    init_response = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos"
        "?uploadType=resumable&part=snippet,status",
        headers={**headers, "Content-Type": "application/json"},
        json=metadata
    )
    upload_url = init_response.headers["Location"]
    with open(video_path, "rb") as f:
        upload_response = requests.put(
            upload_url,
            headers={"Content-Type": "video/mp4"},
            data=f
        )
    return upload_response.json().get("id", "unknown")

# Step 1: Download main clip
print("Downloading main clip...")
subprocess.run([
    "yt-dlp",
    f"ytsearch1:{SEARCH_QUERY}",
    "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/mp4",
    "--match-filter", "duration < 600",
    "-o", main_clip
], check=True)

# Step 2: Download Subway Surfer clip
print("Downloading Subway Surfer clip...")
subprocess.run([
    "yt-dlp",
    SUBWAY_SURFER_URL,
    "-f", "best[ext=mp4]",
    "-o", subway_clip
], check=True)

# Step 3: Get main clip duration
print("Getting duration...")
result = subprocess.run([
    "ffprobe", "-v", "error",
    "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1",
    main_clip
], capture_output=True, text=True, check=True)
duration = result.stdout.strip()

# Step 4: Trim Subway Surfer clip
print("Trimming Subway Surfer clip...")
subprocess.run([
    "ffmpeg", "-ss", "0", "-i", subway_clip,
    "-t", duration, "-c:v", "libx264", "-c:a", "aac",
    "-y", subway_trimmed
], check=True)

# Step 5: Transcribe with Whisper
print("Transcribing audio...")
model = whisper.load_model("base")
transcript = model.transcribe(main_clip)
transcript_preview = transcript["text"][:200]
suggested_title = " ".join(transcript["text"].strip().split()[:10]) + "..."

with open(srt_file, "w") as f:
    for i, segment in enumerate(transcript["segments"]):
        start = format_timestamp(segment["start"])
        end = format_timestamp(segment["end"])
        text = segment["text"].strip()
        f.write(f"{i+1}\n{start} --> {end}\n{text}\n\n")

# Step 6: Compose final video
print("Composing final video...")
subtitle_style = (
    "Alignment=2,MarginV=960,"
    "Fontsize=20,"
    "PrimaryColour=&HFFFFFF&,"
    "OutlineColour=&H000000&,"
    "BorderStyle=3,Bold=1"
)
filter_complex = (
    f"[0:v]scale=1080:960[top];"
    f"[1:v]scale=1080:960[bot];"
    f"[top][bot]vstack=inputs=2[stacked];"
    f"[stacked]subtitles={srt_file}:force_style='{subtitle_style}'[out]"
)
subprocess.run([
    "ffmpeg",
    "-i", main_clip,
    "-i", subway_trimmed,
    "-filter_complex", filter_complex,
    "-map", "[out]", "-map", "0:a",
    "-c:v", "libx264", "-c:a", "aac",
    "-preset", "fast", "-crf", "23",
    "-shortest", "-y", final_video
], check=True)

# Step 7: Generate metadata
print("Generating metadata...")
ch1_meta = generate_metadata(transcript_preview, SEARCH_QUERY, CHANNEL_1_NICHE, "energetic and motivational")
ch2_meta = generate_metadata(transcript_preview, SEARCH_QUERY, CHANNEL_2_NICHE, "casual and funny")

# Step 8: Upload to both YouTube channels
print("Uploading to Channel 1...")
vid1 = upload_to_youtube(
    CHANNEL_1_TOKEN,
    ch1_meta["title"],
    ch1_meta["description"],
    ch1_meta["tags"],
    final_video
)
print(f"Channel 1 video ID: {vid1}")

print("Uploading to Channel 2...")
vid2 = upload_to_youtube(
    CHANNEL_2_TOKEN,
    ch2_meta["title"],
    ch2_meta["description"],
    ch2_meta["tags"],
    final_video
)
print(f"Channel 2 video ID: {vid2}")

print("Done! Both videos uploaded successfully.")



