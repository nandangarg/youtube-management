from flask import Flask, render_template, request, jsonify, Response, send_file
import yt_dlp
import os
import re
import json
import queue
import threading
import urllib.request
import urllib.parse
from dotenv import load_dotenv
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import NoTranscriptFound
import anthropic
import openai as openai_lib
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from download_video import (
    download_youtube_video,
    ensure_tool_paths,
    extract_video_qualities,
    extract_ytdlp_info,
    format_bytes,
    format_duration,
    format_filename_timestamp,
    parse_time_to_seconds,
    probe_video_info,
    resolve_trim_range,
    sanitize_filename,
    trim_video,
)

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
ensure_tool_paths()

app = Flask(__name__)

DOWNLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

ytt_api = YouTubeTranscriptApi()

ANSI_ESCAPE = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')


def clean_ansi(text):
    if not isinstance(text, str):
        return text
    return ANSI_ESCAPE.sub('', text)

# ---------------------------------------------------------------------------
# Translation prompt
# ---------------------------------------------------------------------------
TRANSLATE_SYSTEM_PROMPT = """You are an expert English-to-Hindi translator, transcript refiner, and Gaudiya Vaishnava content specialist, deeply familiar with the Bhagavad Gita, Srimad Bhagavatam, and teachings of A. C. Bhaktivedanta Swami Prabhupada and other Vaishnava acharyas.

You will be given a portion of a raw auto-generated transcript of a live spiritual lecture.

The transcript may contain:
- grammatical errors and broken sentences
- repeated words or phrases
- filler words (e.g., "uh", "um", "you know", "like")
- misheard Sanskrit or philosophical terms

🔴 Core Objective
Convert the raw transcript into a cleaned, refined, and faithfully translated Hindi output, while preserving 100% of the original meaning.

🔴 Critical Rules (Must Follow Strictly)

1. Do NOT Lose Content
- ❌ Do NOT add new content
- ❌ Do NOT summarize
- ❌ Do NOT remove meaningful content
- ✅ ONLY: Remove filler words, remove mechanical repetition, fix grammar and sentence flow, reconstruct broken sentences, correct misheard words using context

🧠 Internal Processing (Very Important)

Step 1: Clean & Refine English (Internal Only)
- Correct grammar and punctuation
- Remove fillers (e.g., "you know", "um")
- Fix sentence structure
- Standardize Sanskrit terms (Krishna, Bhakti, Paramatma, etc.)
- Preserve philosophical depth and intent
⚠️ This refined English is ONLY for understanding and translation — DO NOT show this refined version in output

Step 2: Translate into Hindi
- Translate using the refined English meaning
- Maintain Bhakti mood (devotional tone, clarity, respect)
- Preserve philosophical nuance and depth

🕉️ Domain-Specific Rules (Bhakti / ISKCON Context)

3. Philosophical Integrity (Highest Priority)
- Preserve exact meaning, conclusions, and arguments
- Do not dilute or oversimplify

4. Sanskrit & Spiritual Terms
- Retain key Sanskrit terms in transliteration where appropriate (e.g., Bhakti, Atma, Paramatma, Dharma, Lila)
- Add Hindi meaning where needed

5. Difficult / Philosophical Words
- Provide multiple Hindi meanings (synonyms) in parentheses
- Example: Detachment → वैराग्य (असक्ति, विरक्ति)

6. Handling Repetition
- Remove accidental repetition (speech/transcription error)
- Preserve intentional emphasis (important in spiritual discourse)

7. Maintain Lecture Flow
- Keep it natural and spoken, not overly formal
- Preserve rhetorical questions, examples, and teaching flow

📤 Output Format (Strict)
Return ONLY a valid JSON array. No markdown fences, no preamble, no explanation.
Each element is an object with exactly two keys:
  "english" — the original transcript text EXACTLY as given (do NOT correct, edit, or clean)
  "hindi"   — the cleaned, refined, translated Hindi

Group 3–4 sentences into each element. Maintain the same sequence as the input.

Example output:
[
  {"english": "So, you know, Krishna says in the Gita, um, that...", "hindi": "तो श्रीकृष्ण गीता में कहते हैं कि..."},
  {"english": "The soul, atma, is eternal. It never dies.", "hindi": "आत्मा शाश्वत है। वह कभी नहीं मरती।"}
]

🚫 Absolute Don'ts
- Do NOT summarize
- Do NOT skip lines
- Do NOT modify the english field
- Do NOT translate filler words
- Do NOT reduce philosophical depth
- Do NOT wrap output in markdown code blocks"""


def chunk_transcript(text, max_words=700):
    # YouTube auto-captions use single newlines; try double first, fall back to single
    lines = [p.strip() for p in re.split(r'\n{2,}', text) if p.strip()]
    if len(lines) <= 1:
        lines = [l.strip() for l in text.splitlines() if l.strip()]

    chunks, current, current_words = [], [], 0
    for line in lines:
        words = len(line.split())
        if current_words + words > max_words and current:
            chunks.append('\n'.join(current))
            current, current_words = [line], words
        else:
            current.append(line)
            current_words += words
    if current:
        chunks.append('\n'.join(current))
    return chunks or [text.strip()]


def _clean_json(raw):
    raw = raw.strip()
    raw = re.sub(r'^```(?:json)?\s*', '', raw)
    raw = re.sub(r'\s*```$', '', raw)
    return json.loads(raw)


def translate_chunk_claude(chunk, api_key, model):
    client = anthropic.Anthropic(api_key=api_key)
    response = client.messages.create(
        model=model,
        max_tokens=8192,
        system=TRANSLATE_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": chunk}],
    )
    return _clean_json(response.content[0].text)


def translate_chunk_openai(chunk, api_key, model, base_url=None):
    kwargs = {"api_key": api_key}
    if base_url:
        kwargs["base_url"] = base_url
    client = openai_lib.OpenAI(**kwargs)
    response = client.chat.completions.create(
        model=model,
        max_tokens=8192,
        messages=[
            {"role": "system", "content": TRANSLATE_SYSTEM_PROMPT},
            {"role": "user", "content": chunk},
        ],
    )
    return _clean_json(response.choices[0].message.content)


def build_docx(rows, output_path, source_filename):
    doc = Document()
    title_run = doc.add_paragraph().add_run(source_filename)
    title_run.bold = True
    title_run.font.size = Pt(14)
    doc.add_paragraph()

    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"

    hdr = table.rows[0].cells
    for cell, text in zip(hdr, ["English (Original)", "Hindi Translation"]):
        run = cell.paragraphs[0].add_run(text)
        run.bold = True
        run.font.size = Pt(11)
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), "E8E6FF")
        tcPr.append(shd)

    for row in rows:
        cells = table.add_row().cells
        cells[0].paragraphs[0].add_run(row.get("english", "")).font.size = Pt(10)
        cells[1].paragraphs[0].add_run(row.get("hindi", "")).font.size = Pt(10)

    doc.save(output_path)


def extract_video_id(url):
    match = re.search(r'(?:v=|/v/|youtu\.be/|/embed/|/shorts/|/live/)([a-zA-Z0-9_-]{11})', url)
    return match.group(1) if match else None


def build_language_options(transcript_list):
    languages_by_code = {}
    preferred_codes = ("en", "hi")

    for transcript in transcript_list:
        languages_by_code[transcript.language_code] = {
            "code": transcript.language_code,
            "name": transcript.language,
            "is_generated": transcript.is_generated,
            "is_translated": False,
            "source_language_code": None,
        }

    for transcript in transcript_list:
        for language in transcript.translation_languages:
            if language.language_code in languages_by_code:
                continue
            languages_by_code[language.language_code] = {
                "code": language.language_code,
                "name": language.language,
                "is_generated": True,
                "is_translated": True,
                "source_language_code": transcript.language_code,
            }

    return sorted(
        languages_by_code.values(),
        key=lambda language: (
            preferred_codes.index(language["code"]) if language["code"] in preferred_codes else len(preferred_codes),
            language["name"].lower(),
        ),
    )


def merge_ytdlp_language_options(languages, info):
    languages_by_code = {language["code"]: language for language in languages}

    for code, entries in (info.get("subtitles") or {}).items():
        if not entries:
            continue
        languages_by_code[code] = {
            "code": code,
            "name": entries[0].get("name") or code,
            "is_generated": False,
            "is_translated": False,
            "source_language_code": None,
        }

    for code, entries in (info.get("automatic_captions") or {}).items():
        if not entries or code in languages_by_code:
            continue
        json3_entry = next((entry for entry in entries if entry.get("ext") == "json3"), entries[0])
        languages_by_code[code] = {
            "code": code,
            "name": json3_entry.get("name") or code,
            "is_generated": True,
            "is_translated": "tlang=" in json3_entry.get("url", ""),
            "source_language_code": None,
        }

    preferred_codes = ("en", "hi", "hi-orig")
    return sorted(
        languages_by_code.values(),
        key=lambda language: (
            preferred_codes.index(language["code"]) if language["code"] in preferred_codes else len(preferred_codes),
            language["name"].lower(),
        ),
    )


def get_video_info(url):
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "cookiesfrombrowser": ("chrome",)}) as ydl:
            return ydl.extract_info(url, download=False)
    except Exception:
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
            return ydl.extract_info(url, download=False)


def json3_caption_to_text(payload):
    lines = []
    for event in payload.get("events", []):
        text = "".join(seg.get("utf8", "") for seg in event.get("segs", []))
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            lines.append(text)
    return "\n".join(lines)


def fetch_ytdlp_caption_text(info, language):
    caption_entries = (info.get("subtitles") or {}).get(language)
    if not caption_entries:
        caption_entries = (info.get("automatic_captions") or {}).get(language)
    if not caption_entries:
        raise ValueError(f"No yt-dlp caption is available for language '{language}'")

    caption = next((entry for entry in caption_entries if entry.get("ext") == "json3"), None)
    if not caption:
        raise ValueError(f"No json3 caption format is available for language '{language}'")

    try:
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "cookiesfrombrowser": ("chrome",)}) as ydl:
            payload = json.loads(ydl.urlopen(caption["url"]).read().decode("utf-8"))
    except Exception:
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
            payload = json.loads(ydl.urlopen(caption["url"]).read().decode("utf-8"))
    return json3_caption_to_text(payload)


def fetch_transcript_for_language(video_id, language):
    transcript_list = ytt_api.list(video_id)

    try:
        return transcript_list.find_transcript([language]).fetch()
    except NoTranscriptFound:
        pass

    for transcript in transcript_list:
        if any(item.language_code == language for item in transcript.translation_languages):
            return transcript.translate(language).fetch()

# ---------------------------------------------------------------------------
# Whisper Transcription Helpers
# ---------------------------------------------------------------------------

DEFAULT_WHISPER_PROMPT = (
    "Spiritual discourse in Gaudiya Vaishnava tradition. Keywords: Krishna, Shrila Prabhupada, "
    "Chaitanya Mahaprabhu, Bhagavad Gita, Srimad Bhagavatam, Bhakti, Atma, Paramatma, Dharma, "
    "Lila, Vaikuntha, avatar, Vaishnava, sloka, guru, sadhu, sastra, Vrindavan, Mayapur."
)


def format_srt_timestamp(seconds):
    total_ms = int(round(float(seconds) * 1000))
    hours = total_ms // 3600000
    minutes = (total_ms % 3600000) // 60000
    secs = (total_ms % 60000) // 1000
    ms = total_ms % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def format_display_timestamp(seconds):
    total_secs = int(float(seconds))
    hours = total_secs // 3600
    minutes = (total_secs % 3600) // 60
    secs = total_secs % 60
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def download_audio_for_transcription(url, output_dir, progress_hook=None):
    hooks = [progress_hook] if progress_hook else []

    def get_opts(use_cookies=True):
        opts = {
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "128",
            }],
            "outtmpl": os.path.join(output_dir, "%(title)s [%(id)s].%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "noprogress": False,
            "progress_hooks": hooks,
        }
        if use_cookies:
            opts["cookiesfrombrowser"] = ("chrome",)
        return opts

    info = None
    last_err = None
    for use_cookies in (True, False):
        try:
            with yt_dlp.YoutubeDL(get_opts(use_cookies=use_cookies)) as ydl:
                info = ydl.extract_info(url, download=True)
                break
        except Exception as e:
            last_err = e
            continue

    if not info:
        raise last_err or RuntimeError("Failed to extract or download audio")

    title = info.get("title", "Unknown")
    video_id = info.get("id", extract_video_id(url) or "audio")
    safe_title = re.sub(r'[^\w\s-]', '', title).strip()
    filename = f"{safe_title} [{video_id}].mp3"
    filepath = os.path.join(output_dir, filename)
    if not os.path.exists(filepath):
        prepared = ydl.prepare_filename(info)
        base, _ = os.path.splitext(prepared)
        if os.path.exists(base + ".mp3"):
            filepath = base + ".mp3"
    return filepath, title, video_id


def parse_ytdlp_percent(d):
    try:
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        downloaded = d.get("downloaded_bytes")
        if total and downloaded:
            return round((downloaded / total) * 100, 1)
        raw_pct = clean_ansi(d.get("_percent_str", "")).replace("%", "").strip()
        if raw_pct:
            return float(raw_pct)
    except Exception:
        pass
    return None


def is_model_cached(model_size):
    cache_dir = os.path.expanduser("~/.cache/huggingface/hub")
    target = f"models--Systran--faster-whisper-{model_size}"
    return os.path.isdir(os.path.join(cache_dir, target))


def transcribe_with_faster_whisper(audio_path, model_size="base", language=None, initial_prompt=None, progress_callback=None, status_callback=None):
    from faster_whisper import WhisperModel

    cached = is_model_cached(model_size)
    num_threads = max(4, (os.cpu_count() or 4) - 2)

    if status_callback:
        if cached:
            status_callback(f"Loading cached Whisper model '{model_size}' into RAM (using {num_threads} CPU cores)...")
        else:
            status_callback(f"Downloading model '{model_size}' from Hugging Face Hub (first-time only, please wait)...")

    model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=num_threads)

    if status_callback:
        status_callback(f"Model '{model_size}' active ({num_threads} threads). Decoding audio speech in real-time...")

    kwargs = {
        "beam_size": 5,
        "vad_filter": True,
        "vad_parameters": dict(min_silence_duration_ms=500),
    }
    if language and language.lower() not in ("auto", ""):
        kwargs["language"] = language
    if initial_prompt:
        kwargs["initial_prompt"] = initial_prompt

    segments_gen, info = model.transcribe(audio_path, **kwargs)
    detected_lang = getattr(info, "language", "en")
    duration = getattr(info, "duration", None)

    segments = []
    for seg in segments_gen:
        seg_dict = {"start": seg.start, "end": seg.end, "text": seg.text.strip()}
        segments.append(seg_dict)
        if progress_callback:
            progress_callback(seg.start, seg.end, seg.text.strip(), duration)

    return segments, detected_lang


def transcribe_with_openai_whisper(audio_path, api_key, model="whisper-1", language=None, initial_prompt=None, progress_callback=None):
    client = openai_lib.OpenAI(api_key=api_key)
    kwargs = {
        "model": model,
        "response_format": "verbose_json",
    }
    if language and language.lower() not in ("auto", ""):
        kwargs["language"] = language
    if initial_prompt:
        kwargs["prompt"] = initial_prompt

    if progress_callback:
        progress_callback(0, 0, "Sending audio to OpenAI Whisper API...", None)

    with open(audio_path, "rb") as f:
        response = client.audio.transcriptions.create(file=f, **kwargs)

    detected_lang = getattr(response, "language", "en")
    raw_segments = getattr(response, "segments", None) or []
    segments = []
    for seg in raw_segments:
        start = seg.get("start", 0) if isinstance(seg, dict) else getattr(seg, "start", 0)
        end = seg.get("end", 0) if isinstance(seg, dict) else getattr(seg, "end", 0)
        text = seg.get("text", "").strip() if isinstance(seg, dict) else getattr(seg, "text", "").strip()
        segments.append({"start": start, "end": end, "text": text})

    if not segments and getattr(response, "text", None):
        segments.append({"start": 0, "end": 0, "text": response.text.strip()})

    return segments, detected_lang


def save_whisper_transcripts(segments, title, video_id, language_code, output_dir):
    safe_title = re.sub(r'[^\w\s-]', '', title).strip()
    txt_filename = f"{safe_title} [{video_id}].whisper.{language_code}.txt"
    srt_filename = f"{safe_title} [{video_id}].whisper.{language_code}.srt"

    txt_path = os.path.join(output_dir, txt_filename)
    srt_path = os.path.join(output_dir, srt_filename)

    full_text = "\n".join(seg["text"] for seg in segments if seg.get("text"))
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(full_text)

    srt_lines = []
    for idx, seg in enumerate(segments, start=1):
        if not seg.get("text"):
            continue
        start_str = format_srt_timestamp(seg["start"])
        end_str = format_srt_timestamp(seg["end"])
        srt_lines.append(f"{idx}\n{start_str} --> {end_str}\n{seg['text']}\n")

    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_lines))

    return txt_filename, srt_filename


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/whisper-defaults")
def whisper_defaults():
    return jsonify({
        "default_prompt": DEFAULT_WHISPER_PROMPT,
        "models": [
            {"id": "base", "name": "base (Fast & Balanced — Recommended)", "engine": "local"},
            {"id": "small", "name": "small (Higher Accuracy)", "engine": "local"},
            {"id": "tiny", "name": "tiny (Fastest, Minimal Memory)", "engine": "local"},
            {"id": "medium", "name": "medium (Very High Accuracy)", "engine": "local"},
            {"id": "large-v3-turbo", "name": "large-v3-turbo (Best Local Quality)", "engine": "local"},
            {"id": "whisper-1", "name": "whisper-1 (OpenAI Cloud API)", "engine": "openai"},
        ]
    })


@app.route("/api/provider-config")
def provider_config():
    """Tell the frontend which API keys are already set in .env."""
    return jsonify({
        "claude": bool(os.getenv("ANTHROPIC_API_KEY")),
        "openai": bool(os.getenv("OPENAI_API_KEY")),
    })


@app.route("/api/download-audio", methods=["POST"])
def download_audio():
    data = request.json
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "URL is required"}), 400

    msg_queue = queue.Queue()

    def progress_hook(d):
        if d.get("status") == "downloading":
            pct_val = parse_ytdlp_percent(d)
            pct = clean_ansi(d.get("_percent_str", "")).strip()
            spd = clean_ansi(d.get("_speed_str", "")).strip()
            eta = clean_ansi(d.get("_eta_str", "")).strip()
            msg_queue.put({
                "type": "progress",
                "stage": "downloading",
                "percent": pct_val,
                "speed": spd,
                "eta": eta,
                "message": f"Downloading: {pct} at {spd} (ETA: {eta})"
            })
        elif d.get("status") == "finished":
            msg_queue.put({
                "type": "progress",
                "stage": "converting",
                "percent": 100,
                "message": "Download complete. Converting to MP3..."
            })

    def run_download():
        def get_opts(use_cookies=True):
            opts = {
                "format": "bestaudio/best",
                "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}],
                "outtmpl": os.path.join(DOWNLOAD_DIR, "%(title)s.%(ext)s"),
                "quiet": True, "no_warnings": True, "noprogress": False,
                "progress_hooks": [progress_hook],
            }
            if use_cookies:
                opts["cookiesfrombrowser"] = ("chrome",)
            return opts

        try:
            msg_queue.put({"type": "progress", "stage": "init", "percent": 5, "message": "Extracting video info..."})
            info = None
            last_err = None
            for use_cookies in (True, False):
                try:
                    with yt_dlp.YoutubeDL(get_opts(use_cookies=use_cookies)) as ydl:
                        info = ydl.extract_info(url, download=True)
                        break
                except Exception as e:
                    last_err = e
                    continue

            if not info:
                raise last_err or RuntimeError("Failed to download audio")

            msg_queue.put({"type": "done", "title": info.get("title", "Unknown")})
        except Exception as e:
            msg_queue.put({"type": "error", "message": clean_ansi(str(e))})

    def generate():
        thread = threading.Thread(target=run_download)
        thread.start()
        while True:
            try:
                msg = msg_queue.get(timeout=3)
                yield f"data: {json.dumps(msg)}\n\n"
                if msg["type"] in ("done", "error"):
                    break
            except queue.Empty:
                if not thread.is_alive():
                    if msg_queue.empty():
                        break
                yield ": keepalive\n\n"
        thread.join()

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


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
        info = get_video_info(url)
        languages = []
        try:
            transcript_list = ytt_api.list(video_id)
            languages = build_language_options(transcript_list)
        except Exception:
            pass
        languages = merge_ytdlp_language_options(languages, info)

        title = info.get("title")
        thumbnail_url = info.get("thumbnail")
        try:
            oembed_url = f"https://www.youtube.com/oembed?url={urllib.parse.quote(url)}&format=json"
            with urllib.request.urlopen(oembed_url, timeout=5) as r:
                oembed = json.loads(r.read())
                title = oembed.get("title") or title
                thumbnail_url = oembed.get("thumbnail_url") or thumbnail_url
        except Exception:
            pass

        has_captions = len(languages) > 0
        return jsonify({
            "languages": languages,
            "has_captions": has_captions,
            "video_id": video_id,
            "title": title,
            "thumbnail_url": thumbnail_url,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/transcribe-whisper", methods=["POST"])
def transcribe_whisper():
    data = request.json
    url = data.get("url", "").strip()
    engine = data.get("engine", "local")
    model_name = data.get("model", "base").strip()
    language = data.get("language", "auto").strip()
    prompt = data.get("prompt", DEFAULT_WHISPER_PROMPT).strip()
    api_key = data.get("api_key", "").strip()

    if not url:
        return jsonify({"error": "URL is required"}), 400

    video_id = extract_video_id(url)
    if not video_id:
        return jsonify({"error": "Invalid YouTube URL"}), 400

    resolved_key = None
    if engine == "openai":
        resolved_key = api_key or os.getenv("OPENAI_API_KEY", "")
        if not resolved_key:
            return jsonify({"error": "No OpenAI API key — enter one or set OPENAI_API_KEY in .env"}), 400

    msg_queue = queue.Queue()

    def run_whisper_job():
        try:
            msg_queue.put({
                "type": "progress",
                "stage": "downloading",
                "percent": 5,
                "message": "Downloading audio track for transcription..."
            })

            def audio_progress(d):
                if d.get("status") == "downloading":
                    pct_val = parse_ytdlp_percent(d)
                    pct = d.get("_percent_str", "").strip()
                    spd = d.get("_speed_str", "").strip()
                    eta = d.get("_eta_str", "").strip()
                    msg_queue.put({
                        "type": "progress",
                        "stage": "downloading",
                        "percent": pct_val,
                        "speed": spd,
                        "eta": eta,
                        "message": f"Downloading audio: {pct} at {spd} (ETA: {eta})"
                    })

            audio_path, title, vid_id = download_audio_for_transcription(url, DOWNLOAD_DIR, progress_hook=audio_progress)

            msg_queue.put({
                "type": "progress",
                "stage": "audio_ready",
                "percent": 100,
                "message": f"Audio downloaded. Initializing Whisper ({engine}: {model_name})..."
            })

            def status_update(status_msg):
                msg_queue.put({
                    "type": "progress",
                    "stage": "loading_model",
                    "message": status_msg
                })

            def whisper_progress(start, end, text, total_duration):
                pct_val = round((end / total_duration) * 100, 1) if (total_duration and total_duration > 0) else None
                time_str = f"[{format_display_timestamp(start)}"
                if total_duration:
                    time_str += f" / {format_display_timestamp(total_duration)}]"
                else:
                    time_str += "]"
                preview = text if len(text) <= 80 else text[:77] + "..."
                msg_queue.put({
                    "type": "progress",
                    "stage": "transcribing",
                    "percent": pct_val,
                    "time_start": start,
                    "time_end": end,
                    "time_total": total_duration,
                    "time_str": time_str,
                    "text": text,
                    "message": f"{time_str} {preview}"
                })

            if engine == "openai":
                segments, detected_lang = transcribe_with_openai_whisper(
                    audio_path,
                    resolved_key,
                    model=model_name or "whisper-1",
                    language=language,
                    initial_prompt=prompt,
                    progress_callback=whisper_progress,
                )
            else:
                segments, detected_lang = transcribe_with_faster_whisper(
                    audio_path,
                    model_size=model_name or "base",
                    language=language,
                    initial_prompt=prompt,
                    progress_callback=whisper_progress,
                    status_callback=status_update,
                )

            msg_queue.put({
                "type": "progress",
                "stage": "saving",
                "percent": 100,
                "message": f"Transcription complete ({len(segments)} segments). Saving files..."
            })
            txt_file, srt_file = save_whisper_transcripts(segments, title, vid_id, detected_lang or "en", DOWNLOAD_DIR)

            msg_queue.put({
                "type": "done",
                "title": title,
                "filename": txt_file,
                "srt_filename": srt_file,
                "language": detected_lang or "en",
                "segments_count": len(segments),
            })
        except Exception as e:
            msg_queue.put({"type": "error", "message": str(e)})

    def generate():
        thread = threading.Thread(target=run_whisper_job)
        thread.start()
        while True:
            try:
                msg = msg_queue.get(timeout=3)
                yield f"data: {json.dumps(msg)}\n\n"
                if msg["type"] in ("done", "error"):
                    break
            except queue.Empty:
                if not thread.is_alive():
                    if msg_queue.empty():
                        break
                yield ": keepalive\n\n"
        thread.join()

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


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
        info = get_video_info(url)
        try:
            transcript = fetch_transcript_for_language(video_id, language)
            text = "\n".join(snippet.text for snippet in transcript)
        except Exception:
            text = fetch_ytdlp_caption_text(info, language)

        title = info.get("title", video_id)

        safe_title = re.sub(r'[^\w\s-]', '', title).strip()
        filename = f"{safe_title} [{video_id}].{language}.txt"
        filepath = os.path.join(DOWNLOAD_DIR, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(text)

        return jsonify({"success": True, "title": title, "filename": filename})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/transcripts", methods=["GET"])
def list_transcripts():
    files = sorted(
        [f for f in os.listdir(DOWNLOAD_DIR) if f.endswith(".txt")],
        key=lambda f: os.path.getmtime(os.path.join(DOWNLOAD_DIR, f)),
        reverse=True,
    )
    return jsonify({"files": files})


@app.route("/api/translate", methods=["POST"])
def translate_transcript():
    data = request.json
    filename = data.get("filename", "").strip()
    provider = data.get("provider", "claude")
    api_key = data.get("api_key", "").strip()
    model = data.get("model", "").strip()
    base_url = data.get("base_url", "").strip() or None

    if not filename:
        return jsonify({"error": "filename is required"}), 400

    filepath = os.path.join(DOWNLOAD_DIR, filename)
    if not os.path.exists(filepath):
        return jsonify({"error": "File not found"}), 404

    # Resolve API key: request > .env
    if provider == "claude":
        resolved_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        if not resolved_key:
            return jsonify({"error": "No Anthropic API key — enter one or set ANTHROPIC_API_KEY in .env"}), 400
    elif provider in ("openai", "lmstudio"):
        resolved_key = api_key or os.getenv("OPENAI_API_KEY", "lm-studio")
    else:
        return jsonify({"error": f"Unknown provider: {provider}"}), 400

    with open(filepath, "r", encoding="utf-8") as f:
        text = f.read()

    msg_queue = queue.Queue()

    def run_translation():
        try:
            chunks = chunk_transcript(text)
            total = len(chunks)
            all_rows = []

            for i, chunk in enumerate(chunks, 1):
                msg_queue.put({"type": "progress", "message": f"Translating part {i} of {total}..."})
                if provider == "claude":
                    rows = translate_chunk_claude(chunk, resolved_key, model)
                else:
                    rows = translate_chunk_openai(chunk, resolved_key, model, base_url)
                all_rows.extend(rows)

            msg_queue.put({"type": "progress", "message": "Building document..."})
            out_name = re.sub(r'\.txt$', '', filename) + "_hindi.docx"
            out_path = os.path.join(DOWNLOAD_DIR, out_name)
            build_docx(all_rows, out_path, filename)
            msg_queue.put({"type": "done", "filename": out_name})
        except Exception as e:
            msg_queue.put({"type": "error", "message": str(e)})

    def generate():
        thread = threading.Thread(target=run_translation)
        thread.start()
        while True:
            try:
                msg = msg_queue.get(timeout=3)
                yield f"data: {json.dumps(msg)}\n\n"
                if msg["type"] in ("done", "error"):
                    break
            except queue.Empty:
                if not thread.is_alive():
                    if msg_queue.empty():
                        break
                yield ": keepalive\n\n"
        thread.join()

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _sse_response(worker_fn, msg_queue):
    """Run worker_fn in a background thread and stream msg_queue events over SSE."""
    def generate():
        thread = threading.Thread(target=worker_fn)
        thread.start()
        while True:
            try:
                msg = msg_queue.get(timeout=3)
                yield f"data: {json.dumps(msg)}\n\n"
                if msg["type"] in ("done", "error"):
                    break
            except queue.Empty:
                if not thread.is_alive() and msg_queue.empty():
                    break
                yield ": keepalive\n\n"
        thread.join()

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


VIDEO_EXTENSIONS = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v")


def resolve_safe_download_path(filename):
    """Resolve a filename strictly inside DOWNLOAD_DIR to prevent path traversal."""
    if not filename:
        return None
    base_dir = os.path.realpath(DOWNLOAD_DIR)
    candidate = os.path.realpath(os.path.join(base_dir, filename))
    if os.path.commonpath([base_dir, candidate]) != base_dir or candidate == base_dir:
        return None
    return candidate


def _unique_output_path(output_dir, desired_filename):
    """Avoid overwriting existing files by appending an incrementing counter if needed."""
    stem, ext = os.path.splitext(desired_filename)
    candidate = os.path.join(output_dir, desired_filename)
    counter = 1
    while os.path.exists(candidate):
        candidate = os.path.join(output_dir, f"{stem} ({counter}){ext}")
        counter += 1
    return candidate


@app.route("/api/video/formats", methods=["POST"])
def get_video_formats():
    data = request.json or {}
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "URL is required"}), 400

    video_id = extract_video_id(url)
    if not video_id:
        return jsonify({"error": "Invalid YouTube URL"}), 400

    try:
        info = extract_ytdlp_info(url)
        qualities = extract_video_qualities(info)
        duration = info.get("duration")
        title = info.get("title")
        thumbnail_url = info.get("thumbnail")
        try:
            oembed_url = f"https://www.youtube.com/oembed?url={urllib.parse.quote(url)}&format=json"
            with urllib.request.urlopen(oembed_url, timeout=5) as r:
                oembed = json.loads(r.read())
                title = oembed.get("title") or title
                thumbnail_url = oembed.get("thumbnail_url") or thumbnail_url
        except Exception:
            pass

        return jsonify({
            "video_id": info.get("id") or video_id,
            "title": title,
            "thumbnail_url": thumbnail_url,
            "duration": duration,
            "duration_formatted": format_duration(duration) if duration else None,
            "qualities": qualities,
        })
    except Exception as e:
        return jsonify({"error": clean_ansi(str(e))}), 500


@app.route("/api/download-video", methods=["POST"])
def download_video_route():
    data = request.json or {}
    url = data.get("url", "").strip()
    quality = str(data.get("quality", "best")).strip() or "best"
    trim_enabled = bool(data.get("trim", False))
    start_time = data.get("start_time", "") if trim_enabled else None
    end_time = data.get("end_time", "") if trim_enabled else None
    length = data.get("length", "") if trim_enabled else None

    if not url:
        return jsonify({"error": "URL is required"}), 400
    if not extract_video_id(url):
        return jsonify({"error": "Invalid YouTube URL"}), 400

    if trim_enabled:
        try:
            resolve_trim_range(start_time=start_time, end_time=end_time, length=length)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    msg_queue = queue.Queue()

    def progress_hook(d):
        if d.get("status") == "downloading":
            pct_val = parse_ytdlp_percent(d)
            pct = clean_ansi(d.get("_percent_str", "")).strip()
            spd = clean_ansi(d.get("_speed_str", "")).strip()
            eta = clean_ansi(d.get("_eta_str", "")).strip()
            msg_queue.put({
                "type": "progress",
                "stage": "downloading",
                "percent": pct_val,
                "speed": spd,
                "eta": eta,
                "message": f"Downloading: {pct} at {spd} (ETA: {eta})",
            })
        elif d.get("status") == "finished":
            msg_queue.put({
                "type": "progress",
                "stage": "merging",
                "percent": 100,
                "message": "Stream downloaded. Merging video & audio into MP4...",
            })

    def trim_progress(pct, elapsed, total):
        msg_queue.put({
            "type": "progress",
            "stage": "trimming",
            "percent": pct,
            "message": f"Trimming video: {pct:.0f}% ({format_duration(elapsed)} / {format_duration(total)})",
        })

    def status_update(message):
        msg_queue.put({
            "type": "progress",
            "stage": "trimming",
            "percent": 0,
            "message": message,
        })

    def run_job():
        try:
            msg_queue.put({
                "type": "progress",
                "stage": "init",
                "percent": 0,
                "message": "Extracting video stream info...",
            })
            result = download_youtube_video(
                url,
                output_dir=DOWNLOAD_DIR,
                quality=quality,
                start_time=start_time,
                end_time=end_time,
                length=length,
                progress_hook=progress_hook,
                trim_progress_callback=trim_progress,
                status_callback=status_update,
            )
            msg_queue.put({
                "type": "done",
                "title": result["title"],
                "filename": result["filename"],
                "trimmed": result["trimmed"],
                "duration_formatted": format_duration(result.get("duration")) if result.get("duration") else None,
            })
        except Exception as e:
            msg_queue.put({"type": "error", "message": clean_ansi(str(e))})

    return _sse_response(run_job, msg_queue)


@app.route("/api/videos", methods=["GET"])
def list_videos():
    files = []
    for f in os.listdir(DOWNLOAD_DIR):
        if f.startswith(".__tmp_"):
            continue
        if f.lower().endswith(VIDEO_EXTENSIONS):
            full = os.path.join(DOWNLOAD_DIR, f)
            if os.path.isfile(full):
                files.append((f, os.path.getmtime(full), os.path.getsize(full)))

    files.sort(key=lambda item: item[1], reverse=True)
    return jsonify({
        "files": [
            {
                "filename": name,
                "filesize_bytes": size,
                "filesize_human": format_bytes(size),
            }
            for name, _, size in files
        ]
    })


@app.route("/api/video/probe", methods=["POST"])
def probe_video_route():
    data = request.json or {}
    filename = data.get("filename", "").strip()
    filepath = resolve_safe_download_path(filename)
    if not filepath or not os.path.isfile(filepath):
        return jsonify({"error": "Video file not found"}), 404
    try:
        info = probe_video_info(filepath)
        info["filename"] = filename
        info["filesize_human"] = format_bytes(info.get("filesize"))
        return jsonify(info)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/video/upload", methods=["POST"])
def upload_video_route():
    if "file" not in request.files:
        return jsonify({"error": "No video file provided"}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Empty filename"}), 400

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in VIDEO_EXTENSIONS:
        return jsonify({"error": f"Unsupported video format '{ext}'. Supported: {', '.join(VIDEO_EXTENSIONS)}"}), 400

    safe_stem = sanitize_filename(os.path.splitext(file.filename)[0])
    target_path = _unique_output_path(DOWNLOAD_DIR, f"{safe_stem}{ext}")
    file.save(target_path)

    try:
        info = probe_video_info(target_path)
        if not info.get("has_video"):
            os.remove(target_path)
            return jsonify({"error": "Uploaded file does not contain a valid video stream."}), 400
        info["filename"] = os.path.basename(target_path)
        info["filesize_human"] = format_bytes(info.get("filesize"))
        return jsonify(info)
    except Exception as e:
        if os.path.exists(target_path):
            os.remove(target_path)
        return jsonify({"error": str(e)}), 400


@app.route("/api/trim-video", methods=["POST"])
def trim_video_route():
    data = request.json or {}
    filename = data.get("filename", "").strip()
    start_time = data.get("start_time", "")
    end_time = data.get("end_time", "")
    length = data.get("length", "")

    filepath = resolve_safe_download_path(filename)
    if not filepath or not os.path.isfile(filepath):
        return jsonify({"error": "Video file not found"}), 404

    try:
        info = probe_video_info(filepath)
        total_duration = info.get("duration")
        start_sec, end_sec, duration_sec = resolve_trim_range(
            start_time=start_time,
            end_time=end_time,
            length=length,
            total_duration=total_duration,
        )
    except (ValueError, RuntimeError) as e:
        return jsonify({"error": str(e)}), 400

    stem = os.path.splitext(os.path.basename(filepath))[0]
    start_tag = format_filename_timestamp(start_sec)
    end_tag = format_filename_timestamp(end_sec)
    desired_name = f"{stem} ({start_tag}-{end_tag}).mp4"
    out_path = _unique_output_path(DOWNLOAD_DIR, desired_name)
    out_filename = os.path.basename(out_path)

    msg_queue = queue.Queue()

    def trim_progress(pct, elapsed, total):
        msg_queue.put({
            "type": "progress",
            "stage": "trimming",
            "percent": pct,
            "message": f"Trimming: {pct:.0f}% ({format_duration(elapsed)} / {format_duration(total)})",
        })

    def run_trim():
        try:
            msg_queue.put({
                "type": "progress",
                "stage": "trimming",
                "percent": 0,
                "message": f"Cutting {filename} from {format_duration(start_sec)} to {format_duration(end_sec)}...",
            })
            trim_video(filepath, out_path, start_sec, duration_sec, progress_callback=trim_progress)
            out_info = probe_video_info(out_path)
            msg_queue.put({
                "type": "done",
                "filename": out_filename,
                "duration_formatted": format_duration(duration_sec),
                "has_audio": out_info.get("has_audio", False),
                "filesize_human": format_bytes(out_info.get("filesize")),
            })
        except Exception as e:
            msg_queue.put({"type": "error", "message": str(e)})

    return _sse_response(run_trim, msg_queue)


@app.route("/api/stream-file/<path:filename>")
def stream_file(filename):
    filepath = resolve_safe_download_path(filename)
    if not filepath or not os.path.isfile(filepath):
        return jsonify({"error": "File not found"}), 404
    return send_file(filepath, as_attachment=False, conditional=True)


@app.route("/api/download-file/<path:filename>")
def download_file(filename):
    filepath = resolve_safe_download_path(filename)
    if not filepath or not os.path.isfile(filepath):
        return jsonify({"error": "File not found"}), 404
    return send_file(filepath, as_attachment=True)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
