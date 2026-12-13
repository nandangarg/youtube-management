# YouTube Audio Downloader

Download audio and transcripts from YouTube videos. Includes a CLI tool and a browser-based web UI.

## Quick start

1. Install system dependencies (FFmpeg + Deno):
   ```bash
   brew install ffmpeg deno
   ```

2. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Run the web app:
   ```bash
   source .venv/bin/activate
   python3 app.py
   ```
   Then open `http://localhost:5000`.

   Or use the CLI directly:
   ```bash
   python3 download_audio.py "<youtube-url>"
   ```

## Documentation

- [Setup](docs/setup.md) — full installation instructions
- [CLI](docs/cli.md) — command-line usage and options
- [Web App](docs/web-app.md) — browser UI features
- [API](docs/api.md) — REST API reference
