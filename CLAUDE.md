# Download Music

YouTube audio downloader that extracts audio from YouTube videos and saves them as MP3 files.

## Usage

```
python3 download_audio.py "<youtube-url>"
python3 download_audio.py "<youtube-url>" -o <output-dir>
```

Downloads go to the `downloads/` directory by default.

## Dependencies

- **Python 3**
- **yt-dlp** - `pip3 install yt-dlp`
- **FFmpeg** - required by yt-dlp for audio extraction/conversion
- **deno** - JavaScript runtime required by yt-dlp for YouTube extraction (`brew install deno`)

## Known Issues

- YouTube requires a JS runtime (deno) for yt-dlp to extract download URLs. Without it, downloads fail with `HTTP Error 403: Forbidden`. Fix: `brew install deno`.
- Keep yt-dlp updated (`pip3 install -U yt-dlp`) as YouTube frequently changes its API.
