# Web App

`app.py` is a Flask web application providing a browser UI for downloading audio and transcripts from YouTube.

## Starting the server

```bash
python3 app.py
```

The server runs on `http://localhost:5000`.

## Features

### Audio Download

Paste a YouTube URL into the audio tab and click Download. Progress is streamed in real time (percent complete, speed, ETA). The MP3 is saved to the `downloads/` directory.

- Format: MP3 at 192 kbps
- Cookies are read from Chrome to handle age-restricted or sign-in-required videos

### Transcript Download & Hindi Translation

Paste a YouTube URL into the transcript tab to:
1. Fetch available caption languages and preview video information (title, thumbnail, total duration).
2. Select a language and download the transcript as a `.txt` file (a timestamped `.segments.json` sidecar is also saved alongside it for range slicing).
3. **Translate to Hindi (.docx)**: Generate a structured Word document formatted for spiritual lecture translators.

#### Time-Ranged Multi-Day Translation

Translators typically translate a lecture across multiple days:
- **Start Time (`HH:MM:SS`)**: Where to start translating (default `00:00:00`).
- **Duration (minutes)**: Length of the segment to translate (e.g. `20`). Leave blank to translate through the end of the lecture; if `start + duration` exceeds the lecture duration, it stops at the end.
- **Sentence-boundary snapping**: Start and end points snap to the nearest sentence boundary (or natural pause gap when auto-captions lack punctuation) so sentences are not cut mid-thought.

#### AI Translation Settings

Configure AI translation options in the collapsible **AI Settings** panel:
- **Gemini (Google — Default)**: Low token usage and fast Devanagari translation using `gemini-3.5-flash-lite` (recommended default), `gemini-3.1-flash-lite` (fastest/lowest tokens), `gemini-3.5-flash`, or `gemini-3.8-flash`.
- **Claude (Anthropic)**: High-quality translation using Claude models (e.g. `claude-sonnet-4-6`, `claude-haiku-4-5`, `claude-opus-4-7`).
- **GPT (OpenAI)**: Fast & cost-effective translation using models such as `gpt-4o` or `gpt-4o-mini`.
- **LM Studio (Local)**: Free, offline, and private translation using local models (e.g., Qwen 2.5 72B) via custom base URL (`http://localhost:1234/v1`).

API keys can be entered directly in the UI or loaded from `.env` (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`).

The panel also displays the active `SYNONYM_LIBERALITY` value (`0.0` = strict, `1.0` = very liberal, default `0.6`), which can be adjusted in `.env` without restarting the server.

#### Bilingual DOCX Output

Translations produce formatted Word documents (`.docx`) named with the snapped time range (e.g., `Lecture [id] (28m27s-48m35s)_hindi.docx`) so multiple days do not overwrite each other:
- **Section 1 — Hindi Summary** *(Day 2+ only, omitted when starting at `00:00:00`)*: A full-width bulleted list of 7–8 Hindi bullet points condensing the essential teachings covered prior to the start timestamp.
- **Section 2 — Two-Column Translation Table**:
  - Column 1: `English (Original Transcript)` — original unedited transcript text (timestamps stripped).
  - Column 2: `Hindi Translation` — cleaned, refined, devotional Hindi grouped 3–4 sentences per row, with Sanskrit terms preserved and parenthetical Hindi synonyms for difficult/philosophical words.
- **Resume Marker**: Displays the exact time range at the top and a `Translated up to: HH:MM:SS` note at the bottom so the next translator knows where to resume.

#### Show in Finder / Download Links

After saving an audio, video, trimmed clip, transcript, Whisper output, or Hindi `.docx` file, the success banner includes direct download links and a **Show in Finder** button that reveals and selects the file in macOS Finder (or the platform file manager).

### Whisper Audio-to-Text Fallback

When a YouTube video has no captions or subtitles available (or when you want a cleaner custom transcription):
1. The web app automatically offers **Whisper AI Audio Transcription**.
2. **Engines Supported**:
   - **Local (`faster-whisper`)**: Runs 100% on device with `int8` CPU quantization. Model choices include `base` (fast default), `small`, `tiny`, `medium`, and `large-v3-turbo`.
   - **OpenAI Whisper API (`whisper-1`)**: Cloud transcription using `OPENAI_API_KEY`.
3. **Domain Vocabulary / Initial Prompt**:
   - Pre-configured with Vaishnava terms (*Krishna, Prabhupada, Chaitanya, Bhagavad Gita, Bhagavatam, Bhakti, etc.*) to ensure high-accuracy spelling on spiritual lectures. Editable directly in the UI.
4. **Dual Output & Translation**:
   - Generates both `.txt` (clean text) and `.srt` (timestamped subtitles).
   - One-click button to immediately translate the resulting transcript to Hindi (`.docx`).

## Notes

- The `downloads/` directory is created automatically on first run.
- Audio downloads, Whisper transcription, and AI translations use Server-Sent Events (SSE) for live streaming progress.
