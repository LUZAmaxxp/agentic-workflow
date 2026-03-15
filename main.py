import os
import subprocess
import uuid
import json
from flask import Flask, request, jsonify, send_from_directory
import whisper

app = Flask(__name__)
OUTPUT_DIR = "/tmp/output"
os.makedirs(OUTPUT_DIR, exist_ok=True)

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})

@app.route("/process", methods=["POST"])
def process():
    data = request.json
    job_id = str(uuid.uuid4())[:8]
    search_query = data.get("clip_search_query")
    subway_url = data.get("subway_surfer_url")
    width = data.get("video_width", 1080)
    half_height = data.get("half_height", 960)
    fontsize = data.get("subtitle_fontsize", 20)
    subtitle_color = data.get("subtitle_color", "&HFFFFFF&")
    outline_color = data.get("subtitle_outline_color", "&H000000&")

    main_clip = f"{OUTPUT_DIR}/{job_id}_main.mp4"
    subway_clip = f"{OUTPUT_DIR}/{job_id}_subway.mp4"
    subway_trimmed = f"{OUTPUT_DIR}/{job_id}_subway_trimmed.mp4"
    srt_file = f"{OUTPUT_DIR}/{job_id}_main.srt"
    final_video = f"{OUTPUT_DIR}/{job_id}_final.mp4"

    try:
        # Step 1: Download main clip
        subprocess.run([
            "yt-dlp",
            f"ytsearch1:{search_query}",
            "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/mp4",
            "--match-filter", "duration < 600",
            "-o", main_clip
        ], check=True)

        # Step 2: Download Subway Surfer clip
        subprocess.run([
            "yt-dlp",
            subway_url,
            "-f", "best[ext=mp4]",
            "-o", subway_clip
        ], check=True)

        # Step 3: Get main clip duration
        result = subprocess.run([
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            main_clip
        ], capture_output=True, text=True, check=True)
        duration = result.stdout.strip()

        # Step 4: Trim Subway Surfer to match duration
        subprocess.run([
            "ffmpeg", "-ss", "0", "-i", subway_clip,
            "-t", duration, "-c:v", "libx264", "-c:a", "aac",
            "-y", subway_trimmed
        ], check=True)

        # Step 5: Transcribe with Whisper
        model = whisper.load_model("base")
        transcript = model.transcribe(main_clip)
        transcript_preview = transcript["text"][:200]

        # Write SRT file manually
        with open(srt_file, "w") as f:
            for i, segment in enumerate(transcript["segments"]):
                start = format_timestamp(segment["start"])
                end = format_timestamp(segment["end"])
                text = segment["text"].strip()
                f.write(f"{i+1}\n{start} --> {end}\n{text}\n\n")

        # Step 6: Compose final video with FFmpeg
        subtitle_style = (
            f"Alignment=2,MarginV={half_height},"
            f"Fontsize={fontsize},"
            f"PrimaryColour={subtitle_color},"
            f"OutlineColour={outline_color},"
            f"BorderStyle=3,Bold=1"
        )
        filter_complex = (
            f"[0:v]scale={width}:{half_height}[top];"
            f"[1:v]scale={width}:{half_height}[bot];"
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

        # Generate suggested title from transcript
        words = transcript["text"].strip().split()
        suggested_title = " ".join(words[:10]) + "..." if len(words) > 10 else transcript["text"]

        base_url = request.host_url.rstrip("/")
        return jsonify({
            "final_video_url": f"{base_url}/output/{job_id}_final.mp4",
            "suggested_title": suggested_title,
            "transcript_preview": transcript_preview
        })

    except subprocess.CalledProcessError as e:
        return jsonify({"error": str(e)}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/output/<filename>", methods=["GET"])
def serve_output(filename):
    return send_from_directory(OUTPUT_DIR, filename)

def format_timestamp(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
