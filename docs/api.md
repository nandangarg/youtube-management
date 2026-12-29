# API Reference

All endpoints accept and return JSON (except the SSE stream).

---

## `POST /api/download-audio`

Downloads audio from a YouTube URL and converts it to MP3. Returns a Server-Sent Events stream with progress updates.

**Request body**
```json
{ "url": "https://www.youtube.com/watch?v=..." }
```

**Event stream messages**

| `type` | Fields | Description |
|--------|--------|-------------|
| `progress` | `message` | Status text (percent, speed, ETA) |
| `done` | `title`, `filename` | Download finished; `title` is the video title and `filename` is the saved file in `downloads/` |
| `error` | `message` | Something went wrong |

**Example (curl)**
```bash
curl -N -X POST http://localhost:5000/api/download-audio \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}'
```

---

## `POST /api/transcript/languages`

Returns the list of available caption languages for a YouTube video.

**Request body**
```json
{ "url": "https://www.youtube.com/watch?v=..." }
```

**Response**
```json
{
  "video_id": "dQw4w9WgXcQ",
  "title": "Video Title",
  "thumbnail_url": "https://...",
  "duration": 3600,
  "duration_formatted": "01:00:00",
  "has_captions": true,
  "languages": [
    { "code": "en", "name": "English", "is_generated": false },
    { "code": "es", "name": "Spanish", "is_generated": true }
  ]
}
```

---

## `POST /api/download-transcript`

Downloads a transcript for a YouTube video in the specified language and saves both `<name>.txt` and a timestamped sidecar `<name>.segments.json` to `downloads/`.

**Request body**
```json
{
  "url": "https://www.youtube.com/watch?v=...",
  "language": "en"
}
```

`language` defaults to `"en"` if omitted.

**Response (success)**
```json
{
  "success": true,
  "title": "Video Title",
  "filename": "Video Title [dQw4w9WgXcQ].en.txt",
  "duration": 3600,
  "duration_formatted": "01:00:00",
  "segments_count": 842
}
```

---

## `GET /api/provider-config`

Checks which AI provider API keys are configured in the server's `.env` environment variables and returns defaults.

**Response**
```json
{
  "gemini": true,
  "claude": true,
  "openai": false,
  "default_provider": "gemini",
  "default_gemini_model": "gemini-3.5-flash-lite",
  "synonym_liberality": 0.6
}
```

---

## `POST /api/translate`

Translates a downloaded transcript `.txt` file (or a sentence-snapped time slice of its `.segments.json` sidecar) into Hindi using the selected AI provider, creating a `.docx` document with an optional Hindi summary (when `start_time > 00:00:00`) and a two-column bilingual table. Returns a Server-Sent Events stream with progress updates.

**Request body**
```json
{
  "filename": "Video Title [dQw4w9WgXcQ].en.txt",
  "provider": "gemini",
  "api_key": "AIza...",
  "model": "gemini-3.5-flash-lite",
  "base_url": "http://localhost:1234/v1",
  "start_time": "00:28:27",
  "duration_minutes": "20",
  "url": "https://www.youtube.com/watch?v=...",
  "language": "en"
}
```

- `filename` (required): Name of the text file in `downloads/`.
- `provider` (optional): `"gemini"`, `"claude"`, `"openai"`, or `"lmstudio"`. Defaults to `"gemini"`.
- `api_key` (optional): API key. Falls back to server environment variables if omitted.
- `model` (optional): Model identifier string. Defaults to `gemini-3.5-flash-lite` for Gemini.
- `base_url` (optional): Custom endpoint URL (used for local LM Studio / OpenAI-compatible servers).
- `start_time` (optional): Start offset in `HH:MM:SS` (default `00:00:00`). When `> 0`, Section 1 (7–8 Hindi summary bullets) is generated for the earlier portion.
- `duration_minutes` (optional): Segment length in minutes (e.g. `20`). Blank translates to the end of the lecture.
- `url`, `language` (optional): Used as a fallback to fetch timestamped captions if the `.segments.json` sidecar is missing.

**Event stream messages**

| `type` | Fields | Description |
|--------|--------|-------------|
| `progress` | `message` | Progress update (e.g. `Selected segment: ...`, `Generating Hindi summary...`, `Translating part 1 of 4...`, `Building document...`) |
| `done` | `filename`, `range_start`, `range_end`, `total_duration`, `has_summary`, `summary_count`, `synonym_liberality` | Translation complete; returns range-tagged output filename and metadata |
| `error` | `message` | Error details |

---

## `GET /api/transcripts`

Lists all `.txt` transcript files in `downloads/`, ordered by last modified date.

**Response**
```json
{
  "files": [
    "Video Title [dQw4w9WgXcQ].en.txt"
  ]
}
```

---

## `GET /api/whisper-defaults`

Returns the default domain initial prompt and list of supported Whisper models.

**Response**
```json
{
  "default_prompt": "Spiritual discourse in Gaudiya Vaishnava tradition...",
  "models": [
    { "id": "base", "name": "base (Fast & Balanced — Recommended)", "engine": "local" },
    { "id": "small", "name": "small (Higher Accuracy)", "engine": "local" },
    { "id": "whisper-1", "name": "whisper-1 (OpenAI Cloud API)", "engine": "openai" }
  ]
}
```

---

## `POST /api/transcribe-whisper`

Downloads audio from a YouTube URL and transcribes it into text using Whisper (`faster-whisper` locally or OpenAI Whisper API). Saves `.txt` and `.srt` files into `downloads/`. Returns a Server-Sent Events stream with progress updates.

**Request body**
```json
{
  "url": "https://www.youtube.com/watch?v=...",
  "engine": "local",
  "model": "base",
  "language": "auto",
  "prompt": "Spiritual discourse...",
  "api_key": "sk-..."
}
```

- `url` (required): YouTube video URL.
- `engine` (optional): `"local"` (default) or `"openai"`.
- `model` (optional): Model name (e.g. `"base"`, `"small"`, `"medium"`, `"large-v3-turbo"`, `"whisper-1"`).
- `language` (optional): Target audio language code (e.g. `"auto"`, `"en"`, `"hi"`). Defaults to `"auto"`.
- `prompt` (optional): Initial vocabulary context bias string.
- `api_key` (optional): OpenAI API key (required if `engine: "openai"` and not set in `.env`).

**Event stream messages**

| `type` | Fields | Description |
|--------|--------|-------------|
| `progress` | `message` | Audio download and transcription segment progress |
| `done` | `filename`, `srt_filename`, `title`, `segments_count` | Complete; returns generated filenames and metadata |
| `error` | `message` | Error details |

---

## `GET /api/download-file/<path:filename>`

Serves any file from the `downloads/` directory as a downloadable file attachment.

**Example**
```bash
curl -O http://localhost:5000/api/download-file/Video%20Title%20%5BdQw4w9WgXcQ%5D.en_hindi.docx
```

---

## `POST /api/reveal-file`

Reveals a file inside `downloads/` in macOS Finder (`open -R`), Windows Explorer, or the Linux file manager. Rejects paths outside `downloads/`.

**Request body**
```json
{ "filename": "Video Title [dQw4w9WgXcQ].en.txt" }
```

**Response (success)**
```json
{
  "success": true,
  "filename": "Video Title [dQw4w9WgXcQ].en.txt"
}
```
