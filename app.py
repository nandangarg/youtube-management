from flask import Flask, render_template, request, jsonify, Response
import yt_dlp
import os
import re
import json
import queue
import threading
from youtube_transcript_api import YouTubeTranscriptApi

app = Flask(__name__)

DOWNLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

ytt_api = YouTubeTranscriptApi()


def extract_video_id(url):
    """Extract video ID from a YouTube URL."""
    patterns = [
        r'(?:v=|/v/|youtu\.be/)([a-zA-Z0-9_-]{11})',
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/download-audio", methods=["POST"])
def download_audio():
    data = request.json
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "URL is required"}), 400

    msg_queue = queue.Queue()

    def progress_hook(d):
        if d["status"] == "downloading":
            percent = d.get("_percent_str", "").strip()
            speed = d.get("_speed_str", "").strip()
            eta = d.get("_eta_str", "").strip()
            msg_queue.put({"type": "progress", "message": f"Downloading: {percent} at {speed} (ETA: {eta})"})
        elif d["status"] == "finished":
            msg_queue.put({"type": "progress", "message": "Download complete. Converting to MP3..."})

    def run_download():
        ydl_opts = {
            "format": "bestaudio/best",
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
            "outtmpl": os.path.join(DOWNLOAD_DIR, "%(title)s.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "noprogress": False,
            "cookiesfrombrowser": ("chrome",),
            "progress_hooks": [progress_hook],
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                msg_queue.put({"type": "progress", "message": "Extracting video info..."})
                info = ydl.extract_info(url, download=True)
                title = info.get("title", "Unknown")
            msg_queue.put({"type": "done", "title": title})
        except Exception as e:
            msg_queue.put({"type": "error", "message": str(e)})

    def generate():
        thread = threading.Thread(target=run_download)
        thread.start()
        while True:
            try:
                msg = msg_queue.get(timeout=30)
            except queue.Empty:
                msg = {"type": "error", "message": "Download timed out"}
            yield f"data: {json.dumps(msg)}\n\n"
            if msg["type"] in ("done", "error"):
                break
        thread.join()

    return Response(generate(), mimetype="text/event-stream")


@app.route("/api/transcript/languages", methods=["POST"])
def list_languages():
    data = request.json
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "URL is required"}), 400

    video_id = extract_video_id(url)
    if not video_id:
        return jsonify({"error": "Invalid YouTube URL"}), 400

    try:
        transcript_list = ytt_api.list(video_id)
        languages = []
        for t in transcript_list:
            languages.append({
                "code": t.language_code,
                "name": t.language,
                "is_generated": t.is_generated,
            })
        return jsonify({"languages": languages, "video_id": video_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/download-transcript", methods=["POST"])
def download_transcript():
    data = request.json
    url = data.get("url", "").strip()
    language = data.get("language", "en")
    if not url:
        return jsonify({"error": "URL is required"}), 400

    video_id = extract_video_id(url)
    if not video_id:
        return jsonify({"error": "Invalid YouTube URL"}), 400

    try:
        transcript = ytt_api.fetch(video_id, languages=[language])
        text = "\n".join(snippet.text for snippet in transcript)

        # Get video title
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "cookiesfrombrowser": ("chrome",)}) as ydl:
            info = ydl.extract_info(url, download=False)
            title = info.get("title", video_id)

        # Save transcript
        safe_title = re.sub(r'[^\w\s-]', '', title).strip()
        filename = f"{safe_title} [{video_id}].{language}.txt"
        filepath = os.path.join(DOWNLOAD_DIR, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(text)

        return jsonify({"success": True, "title": title, "filename": filename})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
