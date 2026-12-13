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
| `done` | `title` | Download finished; `title` is the video title |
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
  "languages": [
    { "code": "en", "name": "English", "is_generated": false },
    { "code": "es", "name": "Spanish", "is_generated": true }
  ]
}
```

---

## `POST /api/download-transcript`

Downloads a transcript for a YouTube video in the specified language and saves it to `downloads/`.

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
  "filename": "Video Title [dQw4w9WgXcQ].en.txt"
}
```

---

## `GET /api/provider-config`

Checks which AI provider API keys are configured in the server's `.env` environment variables.

**Response**
```json
{
  "claude": true,
  "openai": false
}
```

---

## `POST /api/translate`

Translates a downloaded transcript `.txt` file into Hindi using the selected AI provider, creating a `.docx` document with a side-by-side bilingual table. Returns a Server-Sent Events stream with progress updates.

**Request body**
```json
{
  "filename": "Video Title [dQw4w9WgXcQ].en.txt",
  "provider": "claude",
  "api_key": "sk-...",
  "model": "claude-sonnet-4-6",
  "base_url": "http://localhost:1234/v1"
}
```

- `filename` (required): Name of the text file in `downloads/`.
- `provider` (optional): `"claude"`, `"openai"`, or `"lmstudio"`. Defaults to `"claude"`.
- `api_key` (optional): API key. Falls back to server environment variables if omitted.
- `model` (optional): Model identifier string.
- `base_url` (optional): Custom endpoint URL (used for local LM Studio / OpenAI-compatible servers).

**Event stream messages**

| `type` | Fields | Description |
|--------|--------|-------------|
| `progress` | `message` | Progress update (e.g. `Translating part 1 of 4...`, `Building document...`) |
| `done` | `filename` | Translation complete; returns output filename (e.g. `Video Title [dQw4w9WgXcQ].en_hindi.docx`) |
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
