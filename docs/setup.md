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

## Keep yt-dlp updated

YouTube frequently changes its API. Update yt-dlp regularly to avoid download failures:

```bash
pip install -U yt-dlp
```
