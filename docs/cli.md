# CLI Usage

`download_audio.py` downloads audio from a YouTube URL and saves it as an MP3 file.

## Basic usage

```bash
python3 download_audio.py "<youtube-url>"
```

## Options

| Flag | Description | Default |
|------|-------------|---------|
| `-o`, `--output` | Directory to save the MP3 | `downloads/` |

## Examples

Download to the default `downloads/` directory:
```bash
python3 download_audio.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
```

Download to a custom directory:
```bash
python3 download_audio.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -o my_music
```

## Output

- Files are named after the video title: `<video title>.mp3`
- Audio is extracted at 192 kbps

## Troubleshooting

**HTTP Error 403: Forbidden** — YouTube requires a JS runtime. Install Deno:
```bash
brew install deno
```

**Download fails / outdated format** — Update yt-dlp:
```bash
pip install -U yt-dlp
```
