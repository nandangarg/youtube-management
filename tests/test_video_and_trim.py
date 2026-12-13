import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import app as flask_app
import download_video


def _create_synthetic_video(path, duration=6):
    """Create a real MP4 video with both video and sine-wave audio using ffmpeg."""
    ffmpeg = download_video.find_ffmpeg()
    cmd = [
        ffmpeg,
        "-y",
        "-f", "lavfi", "-i", f"testsrc=duration={duration}:size=320x240:rate=30",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest",
        path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to generate test video: {res.stderr}")


class TestTimeAndQualityHelpers(unittest.TestCase):
    def test_parse_time_to_seconds(self):
        self.assertEqual(download_video.parse_time_to_seconds("45"), 45.0)
        self.assertEqual(download_video.parse_time_to_seconds("12.5"), 12.5)
        self.assertEqual(download_video.parse_time_to_seconds("01:30"), 90.0)
        self.assertEqual(download_video.parse_time_to_seconds("1:05.5"), 65.5)
        self.assertEqual(download_video.parse_time_to_seconds("01:02:03"), 3723.0)

        for bad in ("", "   ", "-5", "1:65", "01:60:00", "1:2:3:4", "abc"):
            with self.assertRaises(ValueError):
                download_video.parse_time_to_seconds(bad)

    def test_resolve_trim_range_end_and_length(self):
        self.assertEqual(
            download_video.resolve_trim_range("00:10", end_time="00:40", total_duration=120),
            (10.0, 40.0, 30.0),
        )
        self.assertEqual(
            download_video.resolve_trim_range("00:15", length="25", total_duration=120),
            (15.0, 40.0, 25.0),
        )
        # Clamps end to total_duration when slightly over
        self.assertEqual(
            download_video.resolve_trim_range("00:50", length="30", total_duration=60),
            (50.0, 60.0, 10.0),
        )
        # Rejects invalid ranges
        with self.assertRaises(ValueError):
            download_video.resolve_trim_range("00:30", end_time="00:10")
        with self.assertRaises(ValueError):
            download_video.resolve_trim_range("00:10", end_time="00:20", length="10")
        with self.assertRaises(ValueError):
            download_video.resolve_trim_range("02:00", end_time="02:10", total_duration=60)
        with self.assertRaises(ValueError):
            download_video.resolve_trim_range("00:10", length="0")

    def test_extract_video_qualities(self):
        mock_info = {
            "duration": 100,
            "formats": [
                {"ext": "mhtml", "vcodec": "none", "acodec": "none"},
                {"ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "filesize": 1_600_000},
                {"ext": "webm", "vcodec": "vp9", "acodec": "none", "height": 1080, "fps": 60, "filesize": 20_000_000},
                {"ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 1080, "fps": 30, "filesize": 18_000_000},
                {"ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 720, "fps": 30, "filesize": 10_000_000},
                {"ext": "mp4", "vcodec": "avc1", "acodec": "mp4a.40.2", "height": 360, "fps": 30, "filesize": 5_000_000},
            ],
        }
        qualities = download_video.extract_video_qualities(mock_info)
        heights = [q["height"] for q in qualities]
        self.assertEqual(heights, [1080, 720, 360])
        self.assertIn("1080p60 (Full HD)", qualities[0]["label"])
        self.assertIn("720p (HD)", qualities[1]["label"])
        self.assertEqual(qualities[2]["label"].startswith("360p"), True)


class TestFFmpegTrimAndFlaskRoutes(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="yt_trim_test_")
        self.orig_download_dir = flask_app.DOWNLOAD_DIR
        flask_app.DOWNLOAD_DIR = self.temp_dir
        flask_app.app.config["TESTING"] = True
        self.client = flask_app.app.test_client()

        self.sample_name = "sample_video.mp4"
        self.sample_path = os.path.join(self.temp_dir, self.sample_name)
        _create_synthetic_video(self.sample_path, duration=6)

    def tearDown(self):
        flask_app.DOWNLOAD_DIR = self.orig_download_dir
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_trim_preserves_audio_and_exact_duration(self):
        out_path = os.path.join(self.temp_dir, "trimmed.mp4")
        progress_updates = []
        download_video.trim_video(
            self.sample_path,
            out_path,
            start_sec=1.0,
            duration_sec=3.0,
            progress_callback=lambda pct, elapsed, total: progress_updates.append(pct),
        )
        self.assertTrue(os.path.exists(out_path))
        info = download_video.probe_video_info(out_path)
        self.assertTrue(info["has_video"])
        self.assertTrue(info["has_audio"])
        self.assertAlmostEqual(info["duration"], 3.0, delta=0.25)
        self.assertTrue(len(progress_updates) > 0)

    def test_index_renders_video_and_trim_pages(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn('data-page="video"', html)
        self.assertIn('data-page="trim"', html)
        self.assertIn('id="video-quality"', html)
        self.assertIn('id="trim-video-player"', html)

    @patch("app.extract_ytdlp_info")
    def test_api_video_formats(self, mock_extract):
        mock_extract.return_value = {
            "id": "dQw4w9WgXcQ",
            "title": "Sample Video",
            "thumbnail": "https://example.com/thumb.jpg",
            "duration": 185,
            "formats": [
                {"ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "filesize": 2_000_000},
                {"ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 1080, "fps": 30, "filesize": 25_000_000},
                {"ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 720, "fps": 30, "filesize": 12_000_000},
            ],
        }
        res = self.client.post("/api/video/formats", json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["duration_formatted"], "03:05")
        self.assertEqual([q["value"] for q in data["qualities"]], ["1080", "720"])

    def test_api_videos_probe_trim_and_download(self):
        # List videos
        list_res = self.client.get("/api/videos")
        self.assertEqual(list_res.status_code, 200)
        files = [f["filename"] for f in list_res.get_json()["files"]]
        self.assertIn(self.sample_name, files)

        # Probe video
        probe_res = self.client.post("/api/video/probe", json={"filename": self.sample_name})
        self.assertEqual(probe_res.status_code, 200)
        probe_data = probe_res.get_json()
        self.assertTrue(probe_data["has_audio"])
        self.assertEqual(probe_data["width"], 320)

        # Trim video by start + length over SSE
        trim_res = self.client.post(
            "/api/trim-video",
            json={"filename": self.sample_name, "start_time": "00:01", "length": "2.5"},
        )
        self.assertEqual(trim_res.status_code, 200)
        raw_sse = trim_res.get_data(as_text=True)
        events = [
            json.loads(line[6:])
            for line in raw_sse.splitlines()
            if line.startswith("data: ")
        ]
        done_event = next((e for e in events if e["type"] == "done"), None)
        self.assertIsNotNone(done_event, f"Expected done event, got: {events}")
        self.assertTrue(done_event["has_audio"])

        trimmed_name = done_event["filename"]
        with self.client.get(f"/api/download-file/{trimmed_name}") as dl_res:
            self.assertEqual(dl_res.status_code, 200)
            self.assertGreater(len(dl_res.data), 1000)

        with self.client.get(f"/api/stream-file/{trimmed_name}") as stream_res:
            self.assertEqual(stream_res.status_code, 200)

    def test_api_trim_rejects_invalid_range(self):
        res = self.client.post(
            "/api/trim-video",
            json={"filename": self.sample_name, "start_time": "00:05", "end_time": "00:02"},
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("error", res.get_json())

    def test_api_video_upload_and_reject_invalid_ext(self):
        with open(self.sample_path, "rb") as f:
            data = {"file": (io.BytesIO(f.read()), "uploaded_clip.mp4")}
        res = self.client.post("/api/video/upload", data=data, content_type="multipart/form-data")
        self.assertEqual(res.status_code, 200)
        payload = res.get_json()
        self.assertEqual(payload["filename"], "uploaded_clip.mp4")
        self.assertTrue(payload["has_audio"])

        bad_res = self.client.post(
            "/api/video/upload",
            data={"file": (io.BytesIO(b"hello"), "notes.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_res.status_code, 400)

    @patch("app.download_youtube_video")
    def test_api_download_video_sse(self, mock_dl):
        mock_dl.return_value = {
            "filename": "Sample [abc12345678] (00m01s-00m04s).mp4",
            "filepath": os.path.join(self.temp_dir, "Sample [abc12345678] (00m01s-00m04s).mp4"),
            "title": "Sample",
            "video_id": "abc12345678",
            "trimmed": True,
            "duration": 3.0,
        }
        res = self.client.post(
            "/api/download-video",
            json={
                "url": "https://www.youtube.com/watch?v=abc12345678",
                "quality": "720",
                "trim": True,
                "start_time": "00:01",
                "end_time": "00:04",
            },
        )
        self.assertEqual(res.status_code, 200)
        events = [
            json.loads(line[6:])
            for line in res.get_data(as_text=True).splitlines()
            if line.startswith("data: ")
        ]
        done_event = next((e for e in events if e["type"] == "done"), None)
        self.assertIsNotNone(done_event)
        self.assertTrue(done_event["trimmed"])
        mock_dl.assert_called_once()
        _, kwargs = mock_dl.call_args
        self.assertEqual(kwargs["quality"], "720")
        self.assertEqual(kwargs["start_time"], "00:01")
        self.assertEqual(kwargs["end_time"], "00:04")

    def test_path_traversal_blocked(self):
        for route in (
            "/api/download-file/../app.py",
            "/api/stream-file/../app.py",
        ):
            res = self.client.get(route)
            self.assertEqual(res.status_code, 404)

        res_probe = self.client.post("/api/video/probe", json={"filename": "../app.py"})
        self.assertEqual(res_probe.status_code, 404)


if __name__ == "__main__":
    unittest.main()
