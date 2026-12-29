# Setup

## Requirements

- Python 3.x
- FFmpeg
- Deno (required by yt-dlp for YouTube extraction)

## Install system dependencies

**macOS**
```bash
brew install ffmpeg deno
```

**Ubuntu/Debian**
```bash
sudo apt update && sudo apt install ffmpeg
# Install deno: https://docs.deno.com/runtime/getting_started/installation/
```

**Windows**
- FFmpeg: download from [ffmpeg.org](https://ffmpeg.org/download.html) and add to PATH
- Deno: download from [deno.com](https://deno.com)

## Install Python dependencies

```bash
pip install -r requirements.txt
```

This installs:
- `yt-dlp` — YouTube download engine
- `flask` — web server for the browser UI
- `youtube-transcript-api` — transcript fetching
- `google-genai`, `anthropic`, `openai` — AI translation providers
- `python-docx` — Word (`.docx`) document generation
- `python-dotenv` — `.env` configuration loading
- `faster-whisper` — optional local audio transcription

## Environment configuration (`.env`)

Copy `.env.example` to `.env` to configure API keys and translation settings:

```bash
cp .env.example .env
```

- `GEMINI_API_KEY` — Google Gemini API key (default translation provider)
- `ANTHROPIC_API_KEY` — Anthropic Claude API key (optional)
- `OPENAI_API_KEY` — OpenAI API key (optional; also used for OpenAI Whisper API)
- `SYNONYM_LIBERALITY` — float between `0.0` and `1.0` (default `0.6`) controlling how liberally difficult/philosophical words receive multiple parenthetical Hindi synonyms during translation. Read live from `.env` on each translation.

## Keep yt-dlp updated

YouTube frequently changes its API. Update yt-dlp regularly to avoid download failures:

```bash
pip install -U yt-dlp
```
