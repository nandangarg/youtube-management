import argparse
import json
import os
import re
import shutil
import subprocess
import uuid
import yt_dlp


def ensure_tool_paths():
    """Ensure common Homebrew/local bin directories are on PATH for deno/ffmpeg."""
    extra_dirs = ["/opt/homebrew/bin", "/usr/local/bin"]
    current_path = os.environ.get("PATH", "")
    parts = current_path.split(os.pathsep) if current_path else []
    added = False
    for d in extra_dirs:
        if os.path.isdir(d) and d not in parts:
            parts.insert(0, d)
            added = True
    if added:
        os.environ["PATH"] = os.pathsep.join(parts)


def find_binary(name):
    """Find an executable on PATH or in standard macOS Homebrew locations."""
    ensure_tool_paths()
    found = shutil.which(name)
    if found:
        return found
    for candidate in (f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def find_ffmpeg():
    """Return path to ffmpeg binary or raise a clear error."""
    path = find_binary("ffmpeg")
    if not path:
        raise RuntimeError("FFmpeg not found. Install it with: brew install ffmpeg")
    return path


def find_ffprobe():
    """Return path to ffprobe binary or raise a clear error."""
    path = find_binary("ffprobe")
    if not path:
        raise RuntimeError("FFprobe not found. Install FFmpeg with: brew install ffmpeg")
    return path


def sanitize_filename(name):
    """Make a title safe for filenames while preserving readable characters."""
    cleaned = re.sub(r'[\\/:*?"<>|]+', "", name or "video")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "video"


def parse_time_to_seconds(value):
    """
    Parse a time string or number into non-negative seconds (float).

    Accepted formats:
      - seconds: "90", "12.5", 45
      - MM:SS:   "01:30", "1:05.5"
      - HH:MM:SS: "01:02:03", "0:05:10.25"
    """
    if value is None:
        raise ValueError("Time value cannot be empty")
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError("Time value cannot be negative")
        return float(value)

    text = str(value).strip()
    if not text:
        raise ValueError("Time value cannot be empty")

    if ":" not in text:
        try:
            secs = float(text)
        except ValueError as exc:
            raise ValueError(f"Invalid time format '{text}'. Use SS, MM:SS, or HH:MM:SS.") from exc
        if secs < 0:
            raise ValueError("Time value cannot be negative")
        return secs

    parts = text.split(":")
    if len(parts) not in (2, 3):
        raise ValueError(f"Invalid time format '{text}'. Use MM:SS or HH:MM:SS.")

    try:
        nums = [float(p) for p in parts]
    except ValueError as exc:
        raise ValueError(f"Invalid time format '{text}'. Use numeric MM:SS or HH:MM:SS.") from exc

    if any(n < 0 for n in nums):
        raise ValueError("Time components cannot be negative")

    if len(parts) == 2:
        minutes, seconds = nums
        if seconds >= 60:
            raise ValueError(f"Seconds must be < 60 in '{text}'")
        return minutes * 60.0 + seconds

    hours, minutes, seconds = nums
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"Minutes and seconds must be < 60 in '{text}'")
    return hours * 3600.0 + minutes * 60.0 + seconds


def format_duration(seconds):
    """Format seconds as MM:SS or HH:MM:SS."""
    if seconds is None:
        return "00:00"
    total = max(0, int(round(float(seconds))))
    hours = total // 3600
    minutes = (total % 3600) // 60
    secs = total % 60
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_filename_timestamp(seconds):
    """Format seconds cleanly for filenames without colons."""
    total = max(0, int(round(float(seconds))))
    hours = total // 3600
    minutes = (total % 3600) // 60
    secs = total % 60
    if hours > 0:
        return f"{hours:02d}h{minutes:02d}m{secs:02d}s"
    return f"{minutes:02d}m{secs:02d}s"


def format_bytes(num_bytes):
    """Format byte count into human-readable string."""
    if not num_bytes or num_bytes <= 0:
        return None
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return None


def resolve_trim_range(start_time=None, end_time=None, length=None, total_duration=None):
    """
    Validate and compute (start_sec, end_sec, duration_sec).

    Supports either:
      - start_time + end_time
      - start_time + length
      - start_time only (if total_duration is known -> trims from start_time to end)
    """
    start_str = "" if start_time is None else str(start_time).strip()
    end_str = "" if end_time is None else str(end_time).strip()
    length_str = "" if length is None else str(length).strip()

    if end_str and length_str:
        raise ValueError("Specify either End Time or Length, not both.")

    start_sec = parse_time_to_seconds(start_str) if start_str else 0.0

    if total_duration is not None and total_duration > 0 and start_sec >= total_duration:
        raise ValueError(
            f"Start time ({format_duration(start_sec)}) must be less than video duration ({format_duration(total_duration)})."
        )

    if length_str:
        duration_sec = parse_time_to_seconds(length_str)
        if duration_sec <= 0:
            raise ValueError("Length must be greater than 0.")
        end_sec = start_sec + duration_sec
    elif end_str:
        end_sec = parse_time_to_seconds(end_str)
        if end_sec <= start_sec:
            raise ValueError(
                f"End time ({format_duration(end_sec)}) must be greater than start time ({format_duration(start_sec)})."
            )
        duration_sec = end_sec - start_sec
    else:
        if total_duration is not None and total_duration > 0:
            end_sec = float(total_duration)
            duration_sec = end_sec - start_sec
            if duration_sec <= 0:
                raise ValueError("Trim duration must be greater than 0.")
        else:
            raise ValueError("Please specify an End Time or Length.")

    if total_duration is not None and total_duration > 0 and end_sec > total_duration:
        end_sec = float(total_duration)
        duration_sec = end_sec - start_sec
        if duration_sec <= 0:
            raise ValueError("Trim duration must be greater than 0.")

    return round(start_sec, 3), round(end_sec, 3), round(duration_sec, 3)


def _resolution_label(height, fps=None):
    tags = {
        2160: "4K",
        1440: "2K",
        1080: "Full HD",
        720: "HD",
    }
    base = f"{height}p"
    if fps and fps >= 50:
        base = f"{height}p{int(round(fps))}"
    tag = tags.get(height)
    return f"{base} ({tag})" if tag else base


def build_format_selector(quality="best"):
    """Build a yt-dlp format selector string that guarantees video + audio."""
    q = str(quality or "best").strip().lower()
    if q in ("", "best", "auto"):
        return "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio[ext=m4a]/bestvideo+bestaudio/best"

    match = re.match(r"^(\d+)p?$", q)
    if not match:
        raise ValueError(f"Invalid quality value: '{quality}'")

    height = int(match.group(1))
    return (
        f"bestvideo[height={height}][ext=mp4]+bestaudio[ext=m4a]/"
        f"bestvideo[height={height}]+bestaudio[ext=m4a]/"
        f"bestvideo[height={height}]+bestaudio/"
        f"best[height={height}]/"
        f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
        f"bestvideo[height<={height}]+bestaudio/"
        f"best[height<={height}]"
    )


def extract_video_qualities(info):
    """Extract deduplicated video quality options sorted highest-to-lowest."""
    formats = info.get("formats") or []
    duration = info.get("duration") or 0

    best_audio_bytes = 0
    for fmt in formats:
        if fmt.get("vcodec") == "none" and fmt.get("acodec") not in (None, "none"):
            size = fmt.get("filesize") or fmt.get("filesize_approx") or 0
            if not size and fmt.get("abr") and duration:
                size = int(fmt["abr"] * 1000 / 8 * duration)
            if fmt.get("ext") == "m4a" and size > 0:
                best_audio_bytes = max(best_audio_bytes, size)
            elif best_audio_bytes == 0 and size > 0:
                best_audio_bytes = size

    by_height = {}
    for fmt in formats:
        vcodec = fmt.get("vcodec")
        height = fmt.get("height")
        ext = fmt.get("ext")
        if not vcodec or vcodec == "none" or not height or ext == "mhtml":
            continue
        height = int(height)
        fps = fmt.get("fps") or 0
        size = fmt.get("filesize") or fmt.get("filesize_approx") or 0
        if not size and fmt.get("vbr") and duration:
            size = int(fmt["vbr"] * 1000 / 8 * duration)
        elif not size and fmt.get("tbr") and duration:
            size = int(fmt["tbr"] * 1000 / 8 * duration)

        has_audio = fmt.get("acodec") not in (None, "none")
        total_est = size if (has_audio or size == 0) else (size + best_audio_bytes)

        existing = by_height.get(height)
        if not existing:
            by_height[height] = {
                "height": height,
                "fps": fps,
                "filesize_bytes": total_est or None,
                "has_mp4": ext == "mp4",
            }
        else:
            existing["fps"] = max(existing["fps"], fps)
            existing["has_mp4"] = existing["has_mp4"] or (ext == "mp4")
            if total_est and (not existing["filesize_bytes"] or ext == "mp4"):
                existing["filesize_bytes"] = total_est

    qualities = []
    for height in sorted(by_height.keys(), reverse=True):
        entry = by_height[height]
        size_human = format_bytes(entry["filesize_bytes"])
        label = _resolution_label(height, entry["fps"])
        if size_human:
            label = f"{label} — ~{size_human}"
        qualities.append({
            "value": str(height),
            "height": height,
            "fps": entry["fps"],
            "label": label,
            "filesize_bytes": entry["filesize_bytes"],
            "filesize_human": size_human,
            "format_selector": build_format_selector(height),
        })

    return qualities


def extract_ytdlp_info(url):
    """Extract metadata from a YouTube URL with Chrome cookies fallback."""
    ensure_tool_paths()
    base_opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    last_err = None
    for use_cookies in (True, False):
        opts = dict(base_opts)
        if use_cookies:
            opts["cookiesfrombrowser"] = ("chrome",)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False)
        except Exception as exc:
            last_err = exc
    raise last_err or RuntimeError("Failed to extract video info")


def probe_video_info(filepath):
    """Inspect a local video file with ffprobe and return duration & stream flags."""
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Video file not found: {filepath}")

    ffprobe = find_ffprobe()
    cmd = [
        ffprobe,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        filepath,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"Failed to inspect video file: {result.stderr.strip() or 'ffprobe error'}")

    data = json.loads(result.stdout or "{}")
    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = None
    if fmt.get("duration") is not None:
        duration = float(fmt["duration"])
    elif video_stream and video_stream.get("duration") is not None:
        duration = float(video_stream["duration"])

    return {
        "duration": duration,
        "duration_formatted": format_duration(duration) if duration is not None else None,
        "has_video": video_stream is not None,
        "has_audio": audio_stream is not None,
        "width": video_stream.get("width") if video_stream else None,
        "height": video_stream.get("height") if video_stream else None,
        "video_codec": video_stream.get("codec_name") if video_stream else None,
        "audio_codec": audio_stream.get("codec_name") if audio_stream else None,
        "filesize": int(fmt["size"]) if fmt.get("size") else os.path.getsize(filepath),
    }


def trim_video(input_path, output_path, start_sec, duration_sec, progress_callback=None):
    """
    Trim a video from start_sec for duration_sec seconds using FFmpeg.
    Preserves the audio track when present and outputs an MP4 (H.264 + AAC).
    """
    ffmpeg = find_ffmpeg()
    info = probe_video_info(input_path)
    if not info["has_video"]:
        raise ValueError("Input file does not contain a video stream.")

    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    cmd = [
        ffmpeg,
        "-y",
        "-ss", f"{start_sec:.3f}",
        "-i", input_path,
        "-t", f"{duration_sec:.3f}",
        "-map", "0:v:0",
    ]
    if info["has_audio"]:
        cmd += ["-map", "0:a:0"]

    cmd += [
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
    ]
    if info["has_audio"]:
        cmd += ["-c:a", "aac", "-b:a", "192k"]

    cmd += [
        "-movflags", "+faststart",
        "-progress", "pipe:1",
        "-nostats",
        "-loglevel", "error",
        output_path,
    ]

    with subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    ) as proc:
        last_pct = -1.0
        if proc.stdout:
            for line in proc.stdout:
                line = line.strip()
                if not line or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                if key == "out_time_us" and progress_callback and duration_sec > 0:
                    try:
                        elapsed = int(val) / 1_000_000.0
                        pct = min(99.0, max(0.0, round((elapsed / duration_sec) * 100.0, 1)))
                        if pct - last_pct >= 1.0 or last_pct < 0:
                            last_pct = pct
                            progress_callback(pct, elapsed, duration_sec)
                    except ValueError:
                        pass
                elif key == "progress" and val == "end" and progress_callback:
                    progress_callback(100.0, duration_sec, duration_sec)

        stderr_output = proc.stderr.read() if proc.stderr else ""
        returncode = proc.wait()
        if returncode != 0:
            raise RuntimeError(f"FFmpeg trim failed: {stderr_output.strip() or f'exit code {returncode}'}")

    return output_path


def download_youtube_video(
    url,
    output_dir="downloads",
    quality="best",
    start_time=None,
    end_time=None,
    length=None,
    progress_hook=None,
    trim_progress_callback=None,
    status_callback=None,
):
    """
    Download a YouTube video (with audio) in the selected quality,
    and optionally trim it to [start_time, end_time] or [start_time, start_time + length].

    Returns dict with keys: filename, filepath, title, video_id, trimmed, duration.
    """
    ensure_tool_paths()
    ffmpeg_path = find_ffmpeg()
    os.makedirs(output_dir, exist_ok=True)

    wants_trim = any(
        val is not None and str(val).strip() != ""
        for val in (start_time, end_time, length)
    )
    if wants_trim:
        # Validate syntax early before downloading anything
        resolve_trim_range(start_time=start_time, end_time=end_time, length=length)

    format_selector = build_format_selector(quality)

    def _run_ytdlp(outtmpl, use_cookies=True):
        hooks = [progress_hook] if progress_hook else []
        opts = {
            "format": format_selector,
            "merge_output_format": "mp4",
            "ffmpeg_location": os.path.dirname(ffmpeg_path),
            "outtmpl": outtmpl,
            "quiet": True,
            "no_warnings": True,
            "noprogress": False,
            "progress_hooks": hooks,
        }
        if use_cookies:
            opts["cookiesfrombrowser"] = ("chrome",)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            prepared = ydl.prepare_filename(info)
            return info, prepared

    temp_token = uuid.uuid4().hex[:8]
    if wants_trim:
        outtmpl = os.path.join(output_dir, f".__tmp_{temp_token}_%(id)s.%(ext)s")
    else:
        outtmpl = os.path.join(output_dir, "%(title)s [%(id)s].%(ext)s")

    info = None
    prepared_path = None
    last_err = None
    for use_cookies in (True, False):
        try:
            info, prepared_path = _run_ytdlp(outtmpl, use_cookies=use_cookies)
            break
        except Exception as exc:
            last_err = exc

    if not info:
        raise last_err or RuntimeError("Failed to download video")

    title = info.get("title", "Video")
    video_id = info.get("id", "video")
    safe_title = sanitize_filename(title)

    # Locate the merged .mp4 output created by yt-dlp
    base, _ = os.path.splitext(prepared_path)
    downloaded_path = base + ".mp4" if os.path.exists(base + ".mp4") else prepared_path
    if not os.path.exists(downloaded_path):
        # Fallback: locate matching file in output_dir
        for candidate in os.listdir(output_dir):
            if wants_trim and candidate.startswith(f".__tmp_{temp_token}_{video_id}"):
                downloaded_path = os.path.join(output_dir, candidate)
                break
            if not wants_trim and f"[{video_id}]" in candidate and candidate.endswith((".mp4", ".mkv", ".webm")):
                downloaded_path = os.path.join(output_dir, candidate)
                break

    if not wants_trim:
        final_filename = os.path.basename(downloaded_path)
        return {
            "filename": final_filename,
            "filepath": downloaded_path,
            "title": title,
            "video_id": video_id,
            "trimmed": False,
            "duration": info.get("duration"),
        }

    # Perform accurate trim with audio preserved
    try:
        probed = probe_video_info(downloaded_path)
        total_dur = probed.get("duration") or info.get("duration")
        start_sec, end_sec, duration_sec = resolve_trim_range(
            start_time=start_time,
            end_time=end_time,
            length=length,
            total_duration=total_dur,
        )
        start_tag = format_filename_timestamp(start_sec)
        end_tag = format_filename_timestamp(end_sec)
        final_filename = f"{safe_title} [{video_id}] ({start_tag}-{end_tag}).mp4"
        final_path = os.path.join(output_dir, final_filename)

        if status_callback:
            status_callback(
                f"Trimming video ({format_duration(start_sec)} -> {format_duration(end_sec)}, {format_duration(duration_sec)})..."
            )

        trim_video(
            downloaded_path,
            final_path,
            start_sec,
            duration_sec,
            progress_callback=trim_progress_callback,
        )

        return {
            "filename": final_filename,
            "filepath": final_path,
            "title": title,
            "video_id": video_id,
            "trimmed": True,
            "start_sec": start_sec,
            "end_sec": end_sec,
            "duration": duration_sec,
        }
    finally:
        if downloaded_path and os.path.exists(downloaded_path) and os.path.basename(downloaded_path).startswith(f".__tmp_{temp_token}_"):
            try:
                os.remove(downloaded_path)
            except OSError:
                pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download YouTube video (with audio) and optionally trim it.")
    parser.add_argument("url", help="URL of the YouTube video")
    parser.add_argument("-o", "--output", default="downloads", help="Output directory (default: 'downloads')")
    parser.add_argument("-q", "--quality", default="best", help="Video quality height (e.g. 1080, 720, 480) or 'best'")
    parser.add_argument("--start", default=None, help="Trim start time (SS, MM:SS, or HH:MM:SS)")
    parser.add_argument("--end", default=None, help="Trim end time (SS, MM:SS, or HH:MM:SS)")
    parser.add_argument("--length", default=None, help="Trim length/duration (SS, MM:SS, or HH:MM:SS)")

    args = parser.parse_args()
    result = download_youtube_video(
        args.url,
        output_dir=args.output,
        quality=args.quality,
        start_time=args.start,
        end_time=args.end,
        length=args.length,
        status_callback=print,
    )
    print(f"\nSaved: {result['filepath']}")
