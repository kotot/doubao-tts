"""Regression tests use generated PCM and fake service replies only."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import direction
import quality
import seed_audio as app
import transport
from seed_config import SeedError


def args(*items):
    return app.cli().parse_args([str(t) for t in items])


class Production(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.audio = self.root / "test.wav"
        self.srt = self.root / "test.srt"
        self.srt.write_text("1\n00:00:00,000 --> 00:00:01,500\n到了吗？\n")
        self.script = self.root / "takes.json"
        self.rows = [
            dict(speaker="甲", text="到了吗？", start=0, end=1.5, delivery="轻问", reference=1),
            dict(speaker="乙", text="你看窗外。", start=1.8, end=4, reference=2),
        ]
        self.script.write_text(json.dumps(self.rows))
        self.ref = [
            "--script",
            self.script,
            "--reference",
            "speaker://a",
            "--reference",
            "speaker://b",
        ]
        self.write_wav(1024)

    def write_wav(self, peak):
        with wave.open(str(self.audio), "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", ""))
            w.writeframes((peak.to_bytes(2, "little") + b"\x00\x00") * 8000)

    def test_direct_offline(self):
        with (
            patch.object(app, "resolve", side_effect=AssertionError),
            patch("inputs.audio", side_effect=AssertionError),
        ):
            r = app.run(args("direct", *self.ref, "--for-video"))
        b, _ = app.build(args("voiceover", *self.ref, "--video", "tos://demo/a.mp4"))
        self.assertEqual(r["prompt"], b["content"][0]["text"])
        self.assertIn("@音频1", r["prompt"])
        self.assertIn("[1.8s:4s]", r["prompt"])
        self.assertEqual(r["prompt"].count("到了吗？"), 1)
        self.assertEqual(r["plan"]["speakers"], 2)
        self.assertNotIn("speaker://", r["prompt"])

    def test_verbatim(self):
        copy = "真的？真的？\nA/B，3.14%，OpenClaw。"
        for preset in direction.PRESETS:
            r = app.run(args("direct", "--text", copy, "--preset", preset))
            self.assertTrue(r["prompt"].endswith(copy))
            self.assertIn(direction.PRESETS[preset], r["prompt"])
        b, _ = app.build(args("synthesize", "--prompt", copy))
        self.assertEqual(b["content"][0]["text"], copy)

    def test_timing_and_privacy(self):
        self.rows[0]["end"] = 0.2
        self.script.write_text(json.dumps(self.rows))
        with patch.object(app, "resolve") as resolve:
            resolve.return_value.describe.return_value = {}
            r = app.run(args("synthesize", *self.ref, "--dry-run"))
        self.assertIn("第 1 句", r["plan"]["warnings"][0])
        self.assertNotIn("到了吗", str(r))
        self.assertNotIn("speaker://", str(r))
        self.assertNotIn("轻问", str(r))
        self.assertIsNone(direction.estimate("안녕하세요"))

    def test_invalid_script(self):
        for change in [
            {"start": 1.4},
            {"end": 361},
            {"speaker": "甲"},
            {"reference": 0},
            {"reference": True},
            {"delivery": 42},
            {"extra": "x"},
            {"start": None},
            {"text": " "},
        ]:
            with self.subTest(change=change), self.assertRaises(SeedError):
                self.script.write_text(json.dumps([self.rows[0], {**self.rows[1], **change}]))
                app.run(args("direct", *self.ref))

    def test_limits(self):
        for items in [
            ("direct", *self.ref, "--duration", "3"),
            ("direct", "--text", "demo", "--duration", "nan"),
            ("direct", "--text", "x" * 10000),
            ("synthesize", "--prompt", "@音频10", "--reference", "speaker://a"),
        ]:
            with self.assertRaises(SeedError):
                if items[0] == "direct":
                    app.run(args(*items))
                else:
                    app.build(args(*items))

    def test_glossary(self):
        dub = ["dub", "--video", "tos://demo/a.mp4", "--target", "en", "--glossary", "方舟=Ark"]
        body, _ = app.build(args(*dub, "--glossary", "OpenClaw=OpenClaw"))
        self.assertEqual(
            body["dubbing_config"]["glossaries"],
            [dict(source="方舟", target="Ark"), dict(source="OpenClaw", target="OpenClaw")],
        )
        for extra in [
            ["--srt", "tos://demo/sub.srt"],
            ["--glossary", "=test"],
            ["--glossary", "a=b c d e f g"],
            ["--glossary", "a=" + "z" * 51],
            ["--glossary", "a=b"] * 20,
        ]:
            with self.assertRaises(SeedError):
                app.build(args(*dub, *extra))

    def test_local_review(self):
        text = self.root / "copy.txt"
        text.write_text("到了吗。")
        with patch.object(app, "resolve", side_effect=AssertionError):
            r = app.run(
                args("review", self.audio, "--text-file", text, "--srt", self.srt, "--duration", 2)
            )
        self.assertEqual(r["status"], "checked")
        self.assertEqual(r["listening"], "required")
        self.assertTrue(r["subtitles"]["normalized_text_match"])
        self.assertEqual(r["audio"]["duration_s"], 2)
        self.assertNotIn("到了吗", str(r))

    def test_text_and_duration_drift(self):
        r = quality.review(self.audio, srt=self.srt, expected="到了呀", duration=1)
        self.assertEqual(r["status"], "review")
        self.assertEqual(r["subtitles"]["first_difference_1based"], 3)
        self.assertGreaterEqual(len(r["issues"]), 3)

    def test_sample_levels(self):
        for peak, word in [(0, "静音"), (1, "音量"), (32767, "削波")]:
            self.write_wav(peak)
            self.assertIn(word, str(quality.review(self.audio)["issues"]))

    def test_subtitle_overlap_and_density(self):
        self.srt.write_text("1\n00:00:00,000 --> 00:00:00,100\n非常非常非常挤。\n")
        self.assertEqual(quality.review(self.audio, srt=self.srt)["subtitles"]["dense_cues"], [1])
        self.srt.write_text(self.srt.read_text() + "\n2\n00:00:00,050 --> 00:00:01,000\n重叠\n")
        self.assertEqual(quality.review(self.audio, srt=self.srt)["status"], "review")

    def test_video_checks(self):
        movie = self.root / "video.mp4"
        movie.write_bytes(b"mock")
        with patch("quality.shutil.which", return_value=None):
            self.assertEqual(quality.review(self.audio, movie)["status"], "partial")
        with (
            patch("quality.shutil.which", return_value="ffprobe"),
            patch("quality.subprocess.run") as probe,
        ):
            data = {
                "format": {"duration": "3"},
                "streams": [
                    dict(codec_type="video", duration="3"),
                    dict(codec_type="audio", duration="2"),
                ],
            }
            probe.return_value.stdout = json.dumps(data)
            r = quality.review(self.audio, movie)
            self.assertEqual(r["video"]["av_delta_s"], -1)
            self.assertEqual(r["status"], "review")
            data["streams"].pop()
            probe.return_value.stdout = json.dumps(data)
            self.assertIn("缺少 audio 流", quality.review(self.audio, movie)["issues"])

    def test_downloaded_checks(self):
        reply = {
            "content": {
                "audios": [{"url": "secret.wav"}],
                "subtitles": [{"format": "srt", "url": "secret.srt"}],
            },
            "usage": {"duration_ms": 2010, "final_duration_ms": 2000, "private": "secret"},
        }

        def download(url, dest):
            dest.write_bytes((self.srt if url.endswith(".srt") else self.audio).read_bytes())

        body = {"model": app.MODEL, "output_format": "wav", "include": ["subtitles.srt"]}
        with patch("transport.download", side_effect=download):
            report = transport.save(reply, body, "", self.root, {"expected": "到了吗？"})
        data = (self.root / "result.json").read_text()
        self.assertEqual(json.loads(data), report)
        self.assertEqual(report["quality"]["01-audio.wav"]["status"], "checked")
        self.assertEqual(report["usage"], {"duration_ms": 2010, "final_duration_ms": 2000})
        self.assertNotIn("secret", data)
        self.assertNotIn("到了吗", data)

    def test_protect_numbers_and_symbols(self):
        for text, other in [
            ("3.14", "314"),
            ("30%", "30"),
            ("2:30", "230"),
            ("A/B", "AB"),
            ("A-1", "A1"),
        ]:
            self.assertNotEqual(quality.normalize(text), quality.normalize(other))
        self.assertEqual(quality.normalize("喂，你好！"), quality.normalize("喂 你好。"))

    def test_local_custom_srt_review(self):
        (self.root / "01-audio.wav").write_bytes(self.audio.read_bytes())
        report = quality.generated(self.root, ["01-audio.wav"], local_srt=self.srt)
        self.assertEqual(report["01-audio.wav"]["subtitles"]["cues"], 1)
