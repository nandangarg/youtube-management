from flask import Flask, render_template, request, jsonify, Response, send_file
import yt_dlp
import os
import re
import json
import queue
import subprocess
import sys
import threading
import urllib.request
import urllib.parse
from dotenv import load_dotenv, dotenv_values
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import NoTranscriptFound
import anthropic
import openai as openai_lib
from google import genai
from google.genai import types as genai_types
from docx import Document
from docx.shared import Pt, RGBColor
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

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(ENV_PATH)
ensure_tool_paths()

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_SYNONYM_LIBERALITY = 0.6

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
def get_synonym_liberality():
    """Read SYNONYM_LIBERALITY (0.0 to 1.0) from .env (live) or environment."""
    raw = None
    if os.path.isfile(ENV_PATH):
        raw = dotenv_values(ENV_PATH).get("SYNONYM_LIBERALITY")
    if raw is None or str(raw).strip() == "":
        raw = os.getenv("SYNONYM_LIBERALITY", str(DEFAULT_SYNONYM_LIBERALITY))
    try:
        val = float(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_SYNONYM_LIBERALITY
    return max(0.0, min(1.0, val))


def describe_synonym_liberality(liberality):
    """Translate a 0.0-1.0 liberality score into concrete prompt guidance."""
    if liberality <= 0.20:
        return (
            f"Liberality level: {liberality:.2f} / 1.00 (Very strict). "
            "Add 2-3 Hindi synonyms in parentheses ONLY for rare, highly technical Sanskrit or deep philosophical terms."
        )
    if liberality <= 0.40:
        return (
            f"Liberality level: {liberality:.2f} / 1.00 (Conservative). "
            "Add 2-3 Hindi synonyms in parentheses for clearly philosophical, spiritual, or literary English words "
            "(e.g., detachment, surrender, renunciation, austerity)."
        )
    if liberality <= 0.65:
        return (
            f"Liberality level: {liberality:.2f} / 1.00 (Moderate / Balanced — do not be overly restrictive). "
            "Add 2-3 Hindi synonyms in parentheses for philosophical, spiritual, emotional, abstract, and moderately uncommon words "
            "where extra nuance helps a Hindi speaker explain the lecture clearly "
            "(e.g., detachment, surrender, compassion, harshness, humility, forbearance, attachment, integrity, transformation, reflection, grace, resilience)."
        )
    if liberality <= 0.85:
        return (
            f"Liberality level: {liberality:.2f} / 1.00 (Liberal). "
            "Include 2-3 Hindi synonyms in parentheses for all philosophical/abstract terms AND any nuanced verbs, adjectives, "
            "or expressive nouns where alternative Hindi words add clarity "
            "(e.g., struggle, appreciate, genuine, bitter, fragile, shelter, realize, overcome, tender, cultivate)."
        )
    return (
        f"Liberality level: {liberality:.2f} / 1.00 (Very liberal). "
        "Provide 2-3 natural Hindi synonyms in parentheses for almost every non-trivial content word "
        "(skip only basic pronouns, articles, auxiliaries, prepositions, and very simple everyday words)."
    )


def build_translate_system_prompt(liberality=None):
    """Build the Gaudiya Vaishnava translation prompt aligned with 'Prompt for translators.docx'."""
    if liberality is None:
        liberality = get_synonym_liberality()
    liberality_instruction = describe_synonym_liberality(liberality)
    return f"""You are an expert English-to-Hindi translator, transcript refiner, and Gaudiya Vaishnava content specialist, deeply familiar with the Bhagavad Gita, Srimad Bhagavatam, and teachings of A. C. Bhaktivedanta Swami Prabhupada and other Vaishnava acharyas.

You will be given a portion of a raw auto-generated transcript of a live spiritual lecture.

The transcript may contain:
- timestamps (e.g., "30:36", "30 minutes, 36 seconds")
- grammatical errors and broken sentences
- repeated words or phrases
- filler words (e.g., "uh", "um", "you know", "like")
- misheard Sanskrit or philosophical terms

🔴 Core Objective
Convert the raw transcript into a cleaned, refined, and faithfully translated Hindi output, while preserving 100% of the original meaning.

🔴 Critical Rules (Must Follow Strictly)

1. Remove Timestamps Completely
- Delete ALL timestamps
- Leave no trace or formatting artifacts

2. Do NOT Lose Content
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

5. Difficult / Philosophical Words (Parenthetical Hindi Synonyms)
- Provide multiple Hindi meanings (synonyms) in parentheses
- {liberality_instruction}
- Examples:
  - Detachment → वैराग्य (असक्ति, विरक्ति)
  - Surrender → समर्पण (शरणागति, आत्म-निवेदन)
  - Compassion → करुणा (दया, सहानुभूति, संवेदना)

6. Handling Repetition
- Remove accidental repetition (speech/transcription error)
- Preserve intentional emphasis (important in spiritual discourse)

7. Maintain Lecture Flow
- Keep it natural and spoken, not overly formal
- Preserve rhetorical questions, examples, and teaching flow

📤 Output Format (Strict)
Return ONLY a valid JSON array. No markdown fences, no preamble, no explanation.
Each element is an object with exactly two keys:
  "english" — the original transcript text EXACTLY as given (do NOT correct, edit, clean, or remove fillers/repetitions here; omit any raw timestamp markers)
  "hindi"   — the cleaned, refined, translated Hindi based on internally refined English

Group 3–4 sentences logically into each element. Maintain the same sequence and continuity as the input.

Example output:
[
  {{"english": "So, you know, Krishna says in the Gita, um, that...", "hindi": "तो श्रीकृष्ण गीता में कहते हैं कि..."}},
  {{"english": "The soul, atma, is eternal. It never dies.", "hindi": "आत्मा शाश्वत है। वह कभी नहीं मरती।"}}
]

🚫 Absolute Don'ts
- Do NOT summarize
- Do NOT skip lines
- Do NOT modify the english field
- Do NOT translate filler words
- Do NOT reduce philosophical depth
- Do NOT wrap output in markdown code blocks"""


SUMMARY_SYSTEM_PROMPT = """You are an expert Gaudiya Vaishnava lecture assistant and Hindi translator, deeply familiar with the Bhagavad Gita, Srimad Bhagavatam, and teachings of A. C. Bhaktivedanta Swami Prabhupada and other Vaishnava acharyas.

You will be given the earlier portion of a raw auto-generated English transcript of a live spiritual lecture (up to the point where the previous day's translator stopped).

Task:
Write a concise recap summary in HINDI of the most essential parts, teachings, arguments, examples, and conclusions of this lecture segment, so that the next day's translator can briefly recap what was already covered before continuing the translation.

Rules:
- Write 7 to 8 clear, well-structured bullet points in natural, respectful, spoken Hindi (Bhakti mood).
- Retain key Sanskrit terms in Devanagari or standard transliteration where appropriate (e.g., भक्ति, आत्मा, परमात्मा, धर्म, लीला, कृष्ण).
- Ignore filler words, transcription errors, and accidental repetitions.
- Do NOT include English text (except unavoidable Sanskrit/proper names if needed).
- Do NOT include timestamps.
- Do NOT add outside teachings or content not present in the transcript.

Output Format (Strict):
Return ONLY a valid JSON array of 7 to 8 Hindi strings (each string is one bullet point, without leading bullet symbols like "•" or "-"). No markdown fences, no preamble, no explanation.

Example:
[
  "इस प्रवचन के आरंभ में महाराज ने बताया कि...",
  "आगे समझाया गया कि..."
]"""


# Keep default constant for backwards compatibility
TRANSLATE_SYSTEM_PROMPT = build_translate_system_prompt(DEFAULT_SYNONYM_LIBERALITY)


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
    raw = (raw or "").strip()
    raw = re.sub(r'^```(?:json)?\s*', '', raw)
    raw = re.sub(r'\s*```$', '', raw)
    return json.loads(raw)


def call_llm_json(provider, system_prompt, user_content, api_key, model, base_url=None):
    """Call Gemini, Claude, OpenAI, or LM Studio and parse the JSON response."""
    if provider == "gemini":
        client = genai.Client(api_key=api_key)
        config = genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            max_output_tokens=16384,
            temperature=0.2,
        )
        response = client.models.generate_content(
            model=model or DEFAULT_GEMINI_MODEL,
            contents=user_content,
            config=config,
        )
        return _clean_json(response.text)
    if provider == "claude":
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=model,
            max_tokens=8192,
            system=system_prompt,
            messages=[{"role": "user", "content": user_content}],
        )
        return _clean_json(response.content[0].text)
    # openai or lmstudio
    kwargs = {"api_key": api_key}
    if base_url:
        kwargs["base_url"] = base_url
    client = openai_lib.OpenAI(**kwargs)
    response = client.chat.completions.create(
        model=model,
        max_tokens=8192,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    )
    return _clean_json(response.choices[0].message.content)


def translate_chunk_gemini(chunk, api_key, model, system_prompt=None):
    return call_llm_json(
        "gemini",
        system_prompt or build_translate_system_prompt(),
        chunk,
        api_key,
        model or DEFAULT_GEMINI_MODEL,
    )


def translate_chunk_claude(chunk, api_key, model, system_prompt=None):
    return call_llm_json(
        "claude",
        system_prompt or build_translate_system_prompt(),
        chunk,
        api_key,
        model,
    )


def translate_chunk_openai(chunk, api_key, model, base_url=None, system_prompt=None):
    return call_llm_json(
        "openai",
        system_prompt or build_translate_system_prompt(),
        chunk,
        api_key,
        model,
        base_url=base_url,
    )


def summarize_transcript_hindi(text, provider, api_key, model, base_url=None):
    """Generate 7-8 Hindi bullet points summarizing the pre-start portion of the lecture."""
    cleaned = text.strip()
    if not cleaned:
        return []

    word_count = len(cleaned.split())
    # For very long lectures on local LM Studio models, map-reduce in chunks
    if provider == "lmstudio" and word_count > 4000:
        sub_chunks = chunk_transcript(cleaned, max_words=3000)
        partials = []
        for idx, sub in enumerate(sub_chunks, 1):
            sub_prompt = (
                f"This is part {idx} of {len(sub_chunks)} of an earlier portion of a lecture.\n\n{sub}"
            )
            pts = call_llm_json(provider, SUMMARY_SYSTEM_PROMPT, sub_prompt, api_key, model, base_url=base_url)
            if isinstance(pts, list):
                partials.extend(str(p).strip() for p in pts if str(p).strip())
        if len(partials) <= 8:
            return partials
        reduce_input = "\n".join(f"- {p}" for p in partials)
        result = call_llm_json(
            provider,
            SUMMARY_SYSTEM_PROMPT,
            f"Condense these Hindi summary points from earlier parts of the lecture into 7-8 essential Hindi bullet points:\n\n{reduce_input}",
            api_key,
            model,
            base_url=base_url,
        )
    else:
        result = call_llm_json(provider, SUMMARY_SYSTEM_PROMPT, cleaned, api_key, model, base_url=base_url)

    if isinstance(result, dict):
        for k in ("bullets", "summary", "points", "items"):
            if isinstance(result.get(k), list):
                result = result[k]
                break
    if not isinstance(result, list):
        raise ValueError("Summary model did not return a JSON list of Hindi bullet points.")
    return [re.sub(r'^[•\-\*\d\.\)\s]+', '', str(item).strip()) for item in result if str(item).strip()]


def format_hms(seconds):
    """Format seconds strictly as HH:MM:SS."""
    if seconds is None:
        return "00:00:00"
    total = max(0, int(round(float(seconds))))
    hours = total // 3600
    minutes = (total % 3600) // 60
    secs = total % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def build_docx(
    rows,
    output_path,
    source_filename,
    summary_bullets=None,
    range_start_sec=None,
    range_end_sec=None,
    total_duration_sec=None,
):
    doc = Document()

    title_text = re.sub(r'\.txt$', '', source_filename)
    title_run = doc.add_paragraph().add_run(title_text)
    title_run.bold = True
    title_run.font.size = Pt(14)

    if range_start_sec is not None and range_end_sec is not None:
        meta_parts = [f"Translation Range: {format_hms(range_start_sec)} – {format_hms(range_end_sec)}"]
        if total_duration_sec is not None:
            meta_parts.append(f"Total Lecture Duration: {format_hms(total_duration_sec)}")
        meta_run = doc.add_paragraph().add_run("  |  ".join(meta_parts))
        meta_run.font.size = Pt(10)
        meta_run.font.color.rgb = RGBColor(0x55, 0x55, 0x66)

    # Section 1: Hindi Summary (only when starting after 00:00:00 / Day 2+)
    if summary_bullets:
        summary_heading_text = "Section 1: सारांश (पिछले भाग का मुख्य सार)"
        if range_start_sec is not None:
            summary_heading_text = f"Section 1: पिछले भाग का सारांश (00:00:00 – {format_hms(range_start_sec)})"
        sh = doc.add_paragraph().add_run(summary_heading_text)
        sh.bold = True
        sh.font.size = Pt(12)
        sh.font.color.rgb = RGBColor(0x2D, 0x26, 0x80)

        for bullet in summary_bullets:
            bp = doc.add_paragraph(style="List Bullet")
            run = bp.add_run(bullet)
            run.font.size = Pt(10.5)

        doc.add_paragraph()

    # Section 2: Two-column translation table
    if summary_bullets or (range_start_sec is not None and range_end_sec is not None):
        sec_label = "Section 2: हिंदी अनुवाद"
        if range_start_sec is not None and range_end_sec is not None:
            sec_label += f" ({format_hms(range_start_sec)} – {format_hms(range_end_sec)})"
        th = doc.add_paragraph().add_run(sec_label)
        th.bold = True
        th.font.size = Pt(12)
        th.font.color.rgb = RGBColor(0x2D, 0x26, 0x80)
    else:
        doc.add_paragraph()

    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"

    hdr = table.rows[0].cells
    for cell, text in zip(hdr, ["English (Original Transcript)", "Hindi Translation"]):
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

    # End marker so the next translator knows where to resume
    if range_end_sec is not None:
        doc.add_paragraph()
        end_p = doc.add_paragraph()
        end_run = end_p.add_run(f"अनुवाद समाप्त / Translated up to: {format_hms(range_end_sec)}")
        end_run.bold = True
        end_run.font.size = Pt(10.5)
        end_run.font.color.rgb = RGBColor(0x2D, 0x26, 0x80)
        if total_duration_sec is not None and range_end_sec < total_duration_sec - 2:
            next_p = doc.add_paragraph()
            next_run = next_p.add_run(
                f"Next translator resume timestamp (Start Time): {format_hms(range_end_sec)}"
            )
            next_run.italic = True
            next_run.font.size = Pt(9.5)
            next_run.font.color.rgb = RGBColor(0x55, 0x55, 0x66)
        elif total_duration_sec is not None:
            done_p = doc.add_paragraph()
            done_run = done_p.add_run("End of lecture reached.")
            done_run.italic = True
            done_run.font.size = Pt(9.5)
            done_run.font.color.rgb = RGBColor(0x55, 0x55, 0x66)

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


SENTENCE_END_RE = re.compile(r'[.?!।]["\')\]]*\s*$')


def json3_caption_to_segments(payload):
    segments = []
    for event in payload.get("events", []):
        text = "".join(seg.get("utf8", "") for seg in event.get("segs", []))
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        start = float(event.get("tStartMs", 0)) / 1000.0
        duration = float(event.get("dDurationMs", 0)) / 1000.0
        segments.append({"start": round(start, 3), "end": round(start + max(duration, 0.0), 3), "text": text})
    # Fill missing/zero end timestamps from next segment start
    for i, seg in enumerate(segments):
        if seg["end"] <= seg["start"] and i + 1 < len(segments):
            seg["end"] = segments[i + 1]["start"]
    return segments


def json3_caption_to_text(payload):
    return "\n".join(seg["text"] for seg in json3_caption_to_segments(payload))


def transcript_to_segments(transcript):
    """Normalize youtube_transcript_api snippets into [{start, end, text}, ...]."""
    segments = []
    for snippet in transcript:
        if isinstance(snippet, dict):
            text = snippet.get("text", "")
            start = float(snippet.get("start", 0.0))
            duration = float(snippet.get("duration", 0.0))
        else:
            text = getattr(snippet, "text", "")
            start = float(getattr(snippet, "start", 0.0))
            duration = float(getattr(snippet, "duration", 0.0))
        text = re.sub(r"\s+", " ", str(text)).strip()
        if not text:
            continue
        segments.append({
            "start": round(start, 3),
            "end": round(start + max(duration, 0.0), 3),
            "text": text,
        })
    return segments


def fetch_ytdlp_caption_segments(info, language):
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
    return json3_caption_to_segments(payload)


def fetch_ytdlp_caption_text(info, language):
    return "\n".join(seg["text"] for seg in fetch_ytdlp_caption_segments(info, language))


def fetch_timestamped_segments(video_id, language, info=None):
    """Fetch timestamped caption segments via youtube_transcript_api, falling back to yt-dlp json3."""
    try:
        transcript = fetch_transcript_for_language(video_id, language)
        segments = transcript_to_segments(transcript)
        if segments:
            return segments
    except Exception:
        pass
    if info is None:
        info = get_video_info(f"https://www.youtube.com/watch?v={video_id}")
    return fetch_ytdlp_caption_segments(info, language)


def segments_sidecar_path(txt_filepath):
    stem, _ = os.path.splitext(txt_filepath)
    return f"{stem}.segments.json"


def parse_start_time_seconds(raw):
    """Parse start time (HH:MM:SS preferred; also accepts MM:SS or SS). Blank -> 0.0."""
    if raw is None:
        return 0.0
    text = str(raw).strip()
    if not text:
        return 0.0
    return parse_time_to_seconds(text)


def parse_duration_minutes(raw):
    """Parse duration in minutes (positive float). Blank -> None (until end of lecture)."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        mins = float(text)
    except ValueError as exc:
        raise ValueError(f"Invalid duration '{text}'. Enter length in minutes (e.g. 20).") from exc
    if mins <= 0:
        raise ValueError("Duration must be greater than 0 minutes.")
    return mins


def _find_nearest_boundary(segments, idx, target_time, is_start=True, max_secs=20.0):
    """Snap a segment index to the nearest sentence boundary (or natural pause gap)."""
    n = len(segments)
    if n == 0:
        return 0

    best_punct_idx = None
    best_punct_score = None
    best_pause_idx = None
    best_pause_score = None

    for i in range(n):
        t = segments[i]["start"] if is_start else segments[i]["end"]
        dist = abs(t - target_time)
        if dist > max_secs:
            continue

        # Sentence-ending punctuation check
        if is_start:
            is_punct = i > 0 and bool(SENTENCE_END_RE.search(segments[i - 1]["text"]))
        else:
            is_punct = bool(SENTENCE_END_RE.search(segments[i]["text"]))

        if is_punct:
            # Slightly prefer completing the sentence at end boundary
            penalty = 0.0 if (not is_start and t >= target_time) else 1.5
            score = dist + penalty
            if best_punct_score is None or score < best_punct_score:
                best_punct_score = score
                best_punct_idx = i

        # Fallback: natural speech pause >= 0.8s (common in auto-generated captions without punctuation)
        if dist <= 15.0:
            if is_start and i > 0:
                gap = segments[i]["start"] - segments[i - 1]["end"]
            elif not is_start and i + 1 < n:
                gap = segments[i + 1]["start"] - segments[i]["end"]
            else:
                gap = 0.0
            if gap >= 0.8:
                if best_pause_score is None or dist < best_pause_score:
                    best_pause_score = dist
                    best_pause_idx = i

    if best_punct_idx is not None:
        return best_punct_idx
    if best_pause_idx is not None:
        return best_pause_idx
    return idx


def slice_segments_by_time(segments, start_sec=0.0, duration_minutes=None):
    """
    Slice timestamped transcript segments cleanly around [start_sec, start_sec + duration].
    Snaps boundaries to the nearest sentence boundary (or natural pause gap).
    """
    if not segments:
        raise ValueError("Transcript has no timestamped segments.")

    total_duration = max(float(s.get("end", 0.0)) for s in segments)
    start_sec = max(0.0, float(start_sec or 0.0))

    if total_duration > 0 and start_sec >= total_duration:
        raise ValueError(
            f"Start time ({format_hms(start_sec)}) must be less than lecture duration ({format_hms(total_duration)})."
        )

    if duration_minutes is not None:
        target_end_sec = min(total_duration, start_sec + float(duration_minutes) * 60.0)
    else:
        target_end_sec = total_duration

    if start_sec <= 0.0:
        start_idx = 0
    else:
        # Closest segment to target start
        raw_start_idx = min(range(len(segments)), key=lambda i: abs(segments[i]["start"] - start_sec))
        start_idx = _find_nearest_boundary(segments, raw_start_idx, start_sec, is_start=True)

    if target_end_sec >= total_duration - 1.0:
        end_idx = len(segments) - 1
    else:
        raw_end_idx = min(range(len(segments)), key=lambda i: abs(segments[i]["end"] - target_end_sec))
        end_idx = _find_nearest_boundary(segments, raw_end_idx, target_end_sec, is_start=False)

    if end_idx < start_idx:
        end_idx = start_idx

    summary_segments = segments[:start_idx] if start_idx > 0 else []
    translate_segments = segments[start_idx : end_idx + 1]

    return {
        "summary_segments": summary_segments,
        "translate_segments": translate_segments,
        "actual_start_sec": translate_segments[0]["start"],
        "actual_end_sec": translate_segments[-1]["end"],
        "total_duration_sec": total_duration,
        "requested_start_sec": start_sec,
        "requested_end_sec": target_end_sec,
    }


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
        "gemini": bool(os.getenv("GEMINI_API_KEY")),
        "claude": bool(os.getenv("ANTHROPIC_API_KEY")),
        "openai": bool(os.getenv("OPENAI_API_KEY")),
        "default_provider": "gemini",
        "default_gemini_model": DEFAULT_GEMINI_MODEL,
        "synonym_liberality": get_synonym_liberality(),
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
            prepared_path = None
            last_err = None
            for use_cookies in (True, False):
                try:
                    with yt_dlp.YoutubeDL(get_opts(use_cookies=use_cookies)) as ydl:
                        info = ydl.extract_info(url, download=True)
                        prepared_path = ydl.prepare_filename(info)
                        break
                except Exception as e:
                    last_err = e
                    continue

            if not info:
                raise last_err or RuntimeError("Failed to download audio")

            audio_filename = None
            if prepared_path:
                mp3_path = os.path.splitext(prepared_path)[0] + ".mp3"
                if os.path.isfile(mp3_path):
                    audio_filename = os.path.basename(mp3_path)
                elif os.path.isfile(prepared_path):
                    audio_filename = os.path.basename(prepared_path)

            msg_queue.put({"type": "done", "title": info.get("title", "Unknown"), "filename": audio_filename})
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
        duration = info.get("duration")
        return jsonify({
            "languages": languages,
            "has_captions": has_captions,
            "video_id": video_id,
            "title": title,
            "thumbnail_url": thumbnail_url,
            "duration": duration,
            "duration_formatted": format_hms(duration) if duration else None,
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
    data = request.json or {}
    url = data.get("url", "").strip()
    language = data.get("language", "en")
    if not url:
        return jsonify({"error": "URL is required"}), 400

    video_id = extract_video_id(url)
    if not video_id:
        return jsonify({"error": "Invalid YouTube URL"}), 400

    try:
        info = get_video_info(url)
        segments = fetch_timestamped_segments(video_id, language, info=info)
        text = "\n".join(seg["text"] for seg in segments)

        title = info.get("title", video_id)
        duration = info.get("duration") or (segments[-1]["end"] if segments else None)

        safe_title = re.sub(r'[^\w\s-]', '', title).strip()
        filename = f"{safe_title} [{video_id}].{language}.txt"
        filepath = os.path.join(DOWNLOAD_DIR, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(text)

        sidecar_path = segments_sidecar_path(filepath)
        with open(sidecar_path, "w", encoding="utf-8") as f:
            json.dump({
                "video_id": video_id,
                "title": title,
                "language": language,
                "duration": duration,
                "segments": segments,
            }, f, ensure_ascii=False)

        return jsonify({
            "success": True,
            "title": title,
            "filename": filename,
            "duration": duration,
            "duration_formatted": format_hms(duration) if duration else None,
            "segments_count": len(segments),
        })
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
    data = request.json or {}
    filename = data.get("filename", "").strip()
    provider = data.get("provider", "gemini").strip().lower() or "gemini"
    api_key = data.get("api_key", "").strip()
    model = data.get("model", "").strip()
    base_url = data.get("base_url", "").strip() or None
    start_time_raw = data.get("start_time", "")
    duration_minutes_raw = data.get("duration_minutes", "")
    url = data.get("url", "").strip()
    language = data.get("language", "en").strip() or "en"

    if not filename:
        return jsonify({"error": "filename is required"}), 400

    filepath = resolve_safe_download_path(filename)
    if not filepath or not os.path.exists(filepath):
        return jsonify({"error": "File not found"}), 404

    # Validate time range inputs eagerly
    try:
        start_sec = parse_start_time_seconds(start_time_raw)
        duration_minutes = parse_duration_minutes(duration_minutes_raw)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    # Resolve API key: request > .env
    if provider == "gemini":
        resolved_key = api_key or os.getenv("GEMINI_API_KEY", "")
        if not resolved_key:
            return jsonify({"error": "No Gemini API key — enter one or set GEMINI_API_KEY in .env"}), 400
        model = model or DEFAULT_GEMINI_MODEL
    elif provider == "claude":
        resolved_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        if not resolved_key:
            return jsonify({"error": "No Anthropic API key — enter one or set ANTHROPIC_API_KEY in .env"}), 400
    elif provider in ("openai", "lmstudio"):
        resolved_key = api_key or os.getenv("OPENAI_API_KEY", "lm-studio")
    else:
        return jsonify({"error": f"Unknown provider: {provider}"}), 400

    # Load timestamped segments sidecar if available
    segments = None
    sidecar = segments_sidecar_path(filepath)
    if os.path.isfile(sidecar):
        try:
            with open(sidecar, "r", encoding="utf-8") as f:
                sidecar_data = json.load(f)
                segments = sidecar_data.get("segments") or None
        except Exception:
            segments = None

    if segments is None and (start_sec > 0 or duration_minutes is not None) and url:
        video_id = extract_video_id(url)
        if video_id:
            try:
                segments = fetch_timestamped_segments(video_id, language)
            except Exception as e:
                return jsonify({"error": f"Could not fetch timestamped captions: {e}"}), 500

    slice_info = None
    if segments:
        try:
            slice_info = slice_segments_by_time(segments, start_sec=start_sec, duration_minutes=duration_minutes)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
    elif start_sec > 0 or duration_minutes is not None:
        return jsonify({
            "error": "No timestamp data found for this transcript. Re-fetch the YouTube transcript before slicing by time."
        }), 400

    with open(filepath, "r", encoding="utf-8") as f:
        full_text = f.read()

    liberality = get_synonym_liberality()
    system_prompt = build_translate_system_prompt(liberality)
    msg_queue = queue.Queue()

    def run_translation():
        try:
            summary_bullets = None
            range_start_sec = None
            range_end_sec = None
            total_duration_sec = None

            if slice_info:
                summary_text = "\n".join(seg["text"] for seg in slice_info["summary_segments"]).strip()
                target_text = "\n".join(seg["text"] for seg in slice_info["translate_segments"]).strip()
                range_start_sec = slice_info["actual_start_sec"]
                range_end_sec = slice_info["actual_end_sec"]
                total_duration_sec = slice_info["total_duration_sec"]

                msg_queue.put({
                    "type": "progress",
                    "message": (
                        f"Selected segment: {format_hms(range_start_sec)} – {format_hms(range_end_sec)} "
                        f"(sentence-snapped, synonym liberality: {liberality:.2f})"
                    ),
                })

                if summary_text:
                    msg_queue.put({
                        "type": "progress",
                        "message": f"Generating Hindi summary (00:00:00 – {format_hms(range_start_sec)})...",
                    })
                    summary_bullets = summarize_transcript_hindi(
                        summary_text, provider, resolved_key, model, base_url=base_url
                    )
                    msg_queue.put({
                        "type": "progress",
                        "message": f"Summary ready ({len(summary_bullets)} Hindi bullet points).",
                    })
            else:
                target_text = full_text

            chunks = chunk_transcript(target_text)
            total = len(chunks)
            all_rows = []

            for i, chunk in enumerate(chunks, 1):
                msg_queue.put({"type": "progress", "message": f"Translating part {i} of {total}..."})
                if provider == "gemini":
                    rows = translate_chunk_gemini(chunk, resolved_key, model, system_prompt=system_prompt)
                elif provider == "claude":
                    rows = translate_chunk_claude(chunk, resolved_key, model, system_prompt=system_prompt)
                else:
                    rows = translate_chunk_openai(chunk, resolved_key, model, base_url=base_url, system_prompt=system_prompt)
                if isinstance(rows, list):
                    all_rows.extend(rows)

            msg_queue.put({"type": "progress", "message": "Building document..."})
            stem = re.sub(r'\.txt$', '', filename)
            if range_start_sec is not None and range_end_sec is not None:
                start_tag = format_filename_timestamp(range_start_sec)
                end_tag = format_filename_timestamp(range_end_sec)
                out_name = f"{stem} ({start_tag}-{end_tag})_hindi.docx"
            else:
                out_name = f"{stem}_hindi.docx"
            out_path = os.path.join(DOWNLOAD_DIR, out_name)
            build_docx(
                all_rows,
                out_path,
                filename,
                summary_bullets=summary_bullets,
                range_start_sec=range_start_sec,
                range_end_sec=range_end_sec,
                total_duration_sec=total_duration_sec,
            )
            msg_queue.put({
                "type": "done",
                "filename": out_name,
                "range_start": format_hms(range_start_sec) if range_start_sec is not None else None,
                "range_end": format_hms(range_end_sec) if range_end_sec is not None else None,
                "total_duration": format_hms(total_duration_sec) if total_duration_sec is not None else None,
                "has_summary": bool(summary_bullets),
                "summary_count": len(summary_bullets) if summary_bullets else 0,
                "synonym_liberality": liberality,
            })
        except Exception as e:
            msg_queue.put({"type": "error", "message": str(e)})

    return _sse_response(run_translation, msg_queue)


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


@app.route("/api/reveal-file", methods=["POST"])
def reveal_file():
    """Reveal a downloaded file in Finder (macOS) or the OS file manager."""
    data = request.json or {}
    filename = data.get("filename", "").strip()
    filepath = resolve_safe_download_path(filename)
    if not filepath or not os.path.isfile(filepath):
        return jsonify({"error": "File not found"}), 404

    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", filepath])
        elif sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", filepath])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(filepath)])
        return jsonify({"success": True, "filename": filename})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
