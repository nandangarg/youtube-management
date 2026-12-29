import json
import os
import tempfile
import unittest
from unittest.mock import patch

from docx import Document

import app as web_app


class TranslatorHelpersTest(unittest.TestCase):
    def test_synonym_liberality_descriptions(self):
        self.assertIn("Very strict", web_app.describe_synonym_liberality(0.0))
        self.assertIn("Conservative", web_app.describe_synonym_liberality(0.3))
        self.assertIn("Moderate", web_app.describe_synonym_liberality(0.6))
        self.assertIn("Liberal", web_app.describe_synonym_liberality(0.8))
        self.assertIn("Very liberal", web_app.describe_synonym_liberality(1.0))

    def test_get_synonym_liberality_reads_and_clamps_env(self):
        with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as tf:
            tf.write("SYNONYM_LIBERALITY=1.7\n")
            env_path = tf.name
        try:
            with patch.object(web_app, "ENV_PATH", env_path):
                self.assertEqual(web_app.get_synonym_liberality(), 1.0)
            with open(env_path, "w") as f:
                f.write("SYNONYM_LIBERALITY=-0.5\n")
            with patch.object(web_app, "ENV_PATH", env_path):
                self.assertEqual(web_app.get_synonym_liberality(), 0.0)
            with open(env_path, "w") as f:
                f.write("SYNONYM_LIBERALITY=0.45\n")
            with patch.object(web_app, "ENV_PATH", env_path):
                self.assertAlmostEqual(web_app.get_synonym_liberality(), 0.45)
        finally:
            os.remove(env_path)

    def test_parse_start_time_and_duration(self):
        self.assertEqual(web_app.parse_start_time_seconds(""), 0.0)
        self.assertEqual(web_app.parse_start_time_seconds("00:28:27"), 28 * 60 + 27)
        self.assertEqual(web_app.parse_start_time_seconds("01:02:03"), 3723.0)
        self.assertEqual(web_app.parse_duration_minutes(""), None)
        self.assertEqual(web_app.parse_duration_minutes("20"), 20.0)
        with self.assertRaises(ValueError):
            web_app.parse_duration_minutes("0")
        with self.assertRaises(ValueError):
            web_app.parse_duration_minutes("abc")

    def test_json3_caption_to_segments(self):
        payload = {
            "events": [
                {"tStartMs": 0, "dDurationMs": 2500, "segs": [{"utf8": "Hare "}, {"utf8": "Krishna."}]},
                {"tStartMs": 2500, "dDurationMs": 0, "segs": [{"utf8": "Welcome everyone."}]},
                {"tStartMs": 5000, "dDurationMs": 3000, "segs": [{"utf8": "Let us begin."}]},
            ]
        }
        segs = web_app.json3_caption_to_segments(payload)
        self.assertEqual(len(segs), 3)
        self.assertEqual(segs[0]["text"], "Hare Krishna.")
        self.assertEqual(segs[1]["end"], 5.0)
        self.assertEqual(segs[2]["end"], 8.0)

    def test_slice_segments_day1_no_summary(self):
        segs = [
            {"start": 0, "end": 10, "text": "First sentence."},
            {"start": 10, "end": 20, "text": "Second sentence."},
            {"start": 20, "end": 30, "text": "Third sentence."},
        ]
        res = web_app.slice_segments_by_time(segs, start_sec=0, duration_minutes=None)
        self.assertEqual(res["summary_segments"], [])
        self.assertEqual(len(res["translate_segments"]), 3)
        self.assertEqual(res["actual_start_sec"], 0)
        self.assertEqual(res["actual_end_sec"], 30)

    def test_slice_segments_snaps_to_sentence_boundaries(self):
        segs = [
            {"start": 0, "end": 10, "text": "Intro line one"},
            {"start": 10, "end": 20, "text": "intro finishes here."},
            {"start": 20, "end": 30, "text": "Next topic begins here"},
            {"start": 30, "end": 40, "text": "continues talking about bhakti"},
            {"start": 40, "end": 50, "text": "and finishes this thought."},
            {"start": 50, "end": 60, "text": "Later topic starts."},
        ]
        # Request 23s with duration ~0.35min (21s -> 44s): should snap to 20s..50s
        res = web_app.slice_segments_by_time(segs, start_sec=23, duration_minutes=21 / 60.0)
        self.assertEqual([s["start"] for s in res["summary_segments"]], [0, 10])
        self.assertEqual([s["start"] for s in res["translate_segments"]], [20, 30, 40])
        self.assertEqual(res["actual_start_sec"], 20)
        self.assertEqual(res["actual_end_sec"], 50)

    def test_slice_segments_clamps_to_end_and_rejects_overflow_start(self):
        segs = [
            {"start": 0, "end": 60, "text": "Part one."},
            {"start": 60, "end": 120, "text": "Part two."},
        ]
        res = web_app.slice_segments_by_time(segs, start_sec=60, duration_minutes=20)
        self.assertEqual(res["actual_end_sec"], 120)
        with self.assertRaises(ValueError):
            web_app.slice_segments_by_time(segs, start_sec=180, duration_minutes=10)

    def test_build_docx_day2_and_day1(self):
        rows = [{"english": "Detachment is essential.", "hindi": "वैराग्य (अनासक्ति, विरक्ति) अत्यंत आवश्यक है।"}]
        bullets = ["पहले भाग में भक्ति की महिमा बताई गई।", "दूसरा बिंदु करुणा और विनम्रता पर था।"]

        with tempfile.TemporaryDirectory() as tmp:
            day2_path = os.path.join(tmp, "day2.docx")
            web_app.build_docx(
                rows,
                day2_path,
                "Lecture [abc12345678].en.txt",
                summary_bullets=bullets,
                range_start_sec=1707,
                range_end_sec=2907,
                total_duration_sec=3600,
            )
            doc = Document(day2_path)
            texts = [p.text for p in doc.paragraphs if p.text.strip()]
            self.assertTrue(any("Section 1:" in t and "00:28:27" in t for t in texts))
            self.assertTrue(any(b in texts for b in bullets))
            self.assertTrue(any("Section 2:" in t and "00:48:27" in t for t in texts))
            self.assertTrue(any("Translated up to: 00:48:27" in t for t in texts))
            self.assertEqual(len(doc.tables), 1)
            self.assertEqual(doc.tables[0].rows[0].cells[0].text, "English (Original Transcript)")
            self.assertEqual(doc.tables[0].rows[0].cells[1].text, "Hindi Translation")

            day1_path = os.path.join(tmp, "day1.docx")
            web_app.build_docx(
                rows,
                day1_path,
                "Lecture [abc12345678].en.txt",
                summary_bullets=None,
                range_start_sec=0,
                range_end_sec=1200,
                total_duration_sec=3600,
            )
            doc1 = Document(day1_path)
            texts1 = [p.text for p in doc1.paragraphs if p.text.strip()]
            self.assertFalse(any("Section 1:" in t for t in texts1))
            self.assertTrue(any("Translated up to: 00:20:00" in t for t in texts1))

    def test_provider_config_and_translate_endpoint(self):
        client = web_app.app.test_client()
        resp = client.get("/api/provider-config")
        self.assertEqual(resp.status_code, 200)
        cfg = resp.get_json()
        self.assertEqual(cfg["default_provider"], "gemini")
        self.assertIn("gemini", cfg)
        self.assertIn("synonym_liberality", cfg)

        with tempfile.TemporaryDirectory() as tmp:
            txt_path = os.path.join(tmp, "Sample Lecture [abcdefghijk].en.txt")
            sidecar_path = web_app.segments_sidecar_path(txt_path)
            segs = [
                {"start": 0, "end": 120, "text": "Intro teaching about surrender."},
                {"start": 120, "end": 240, "text": "Second teaching about compassion."},
            ]
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("\n".join(s["text"] for s in segs))
            with open(sidecar_path, "w", encoding="utf-8") as f:
                json.dump({"segments": segs, "duration": 240}, f)

            with (
                patch.object(web_app, "DOWNLOAD_DIR", tmp),
                patch.object(web_app, "summarize_transcript_hindi", return_value=["सारांश बिंदु 1।"]),
                patch.object(
                    web_app,
                    "translate_chunk_gemini",
                    return_value=[{"english": "Second teaching about compassion.", "hindi": "करुणा (दया, संवेदना) पर दूसरी शिक्षा।"}],
                ),
                patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            ):
                r = client.post(
                    "/api/translate",
                    json={
                        "filename": os.path.basename(txt_path),
                        "provider": "gemini",
                        "start_time": "00:02:00",
                        "duration_minutes": "2",
                    },
                )
                self.assertEqual(r.status_code, 200)
                body = r.get_data(as_text=True)
                self.assertIn('"type": "done"', body)
                self.assertIn('"has_summary": true', body)
                self.assertIn("(02m00s-04m00s)_hindi.docx", body)

    def test_reveal_file_endpoint(self):
        client = web_app.app.test_client()
        # Path traversal blocked
        r = client.post("/api/reveal-file", json={"filename": "../app.py"})
        self.assertEqual(r.status_code, 404)
        # Missing file
        r = client.post("/api/reveal-file", json={"filename": "does-not-exist.txt"})
        self.assertEqual(r.status_code, 404)

        with tempfile.TemporaryDirectory() as tmp:
            sample = os.path.join(tmp, "sample.txt")
            with open(sample, "w", encoding="utf-8") as f:
                f.write("hello")
            with (
                patch.object(web_app, "DOWNLOAD_DIR", tmp),
                patch.object(web_app.sys, "platform", "darwin"),
                patch.object(web_app.subprocess, "Popen") as mock_popen,
            ):
                r = client.post("/api/reveal-file", json={"filename": "sample.txt"})
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.get_json()["success"])
                mock_popen.assert_called_once_with(["open", "-R", os.path.realpath(sample)])


if __name__ == "__main__":
    unittest.main()
