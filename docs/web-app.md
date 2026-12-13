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
1. Fetch available caption languages and preview video information (title, thumbnail).
2. Select a language and download the transcript as a `.txt` file.
3. **Translate to Hindi (.docx)**: Clean and translate raw transcripts into refined Hindi using AI.

#### AI Translation Settings

Configure AI translation options in the collapsible **AI Settings** panel:
- **Claude (Anthropic)**: High-quality translation using Claude models (e.g. `claude-sonnet-4-6`, `claude-haiku-4-5`, `claude-opus-4-7`).
- **GPT (OpenAI)**: Fast & cost-effective translation using models such as `gpt-4o` or `gpt-4o-mini`.
- **LM Studio (Local)**: Free, offline, and private translation using local models (e.g., Qwen 2.5 72B) via custom base URL (`http://localhost:1234/v1`).

API keys can be entered directly in the UI or loaded from `.env` (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`).

#### Bilingual DOCX Output

Translations produce formatted Word documents (`.docx`) containing a side-by-side bilingual comparison table with original English and refined Hindi translation.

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
