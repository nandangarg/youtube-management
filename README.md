# YouTube Audio Downloader

A simple Python script to download audio from YouTube videos and convert them to MP3 format using `yt-dlp`.

## Prerequisites

- Python 3.x
- `ffmpeg` installed on your system (required for audio extraction)
- `yt-dlp` Python package

## Installation

1. Install the required Python package:
   ```bash
   pip install -r requirements.txt
   ```

2. Ensure `ffmpeg` is installed:
   - **macOS**: `brew install ffmpeg`
   - **Ubuntu/Debian**: `sudo apt update && sudo apt install ffmpeg`
   - **Windows**: Download from [ffmpeg.org](https://ffmpeg.org/download.html) and add to PATH.

## Usage

To download audio from a YouTube video:

```bash
python3 download_audio.py "YOUTUBE_VIDEO_URL"
```

By default, the audio will be saved in the `downloads` directory. You can specify a different directory using the `-o` or `--output` flag:

```bash
python3 download_audio.py "YOUTUBE_VIDEO_URL" -o "my_music"
```

## Features
- Extracts the best quality audio.
- Automatically converts to MP3 (192kbps).
- Uses the video title as the filename.
