"""Offline API contract tests. Do not read the developer's credentials."""

import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import inputs
import seed_audio as app
import seed_config as cfg
import transport as net

VIDEO = "tos://example/clip.mov"
URL = "https://cdn.example/a?signature=hidden"
CUE = "1\n00:00:00,000 --> 00:00:02,000\nHello\n"
GATE = "https://gw.example/route/api/v3"
ERR = cfg.SeedError


def args(*items):
    return app.cli().parse_args(list(items))


def body(*items):
    return app.build(args(*items))[0]


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = self.root / ".env"
        for ctx in (
            patch.dict(os.environ, {}, clear=True),
            patch.object(cfg, "openclaw_files", return_value=[self.env]),
            patch("inputs.shutil.which", return_value=None),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_direct(self):
        os.environ.update(
            MODEL_SPEECH_API_KEY="old", SEEDAUDIO_API_KEY="old", DOUBAO_TTS_API_KEY="old"
        )
        with self.assertRaises(ERR):
            cfg.resolve().headers()
        os.environ["ARK_API_KEY"] = "ark-secret"
        r = cfg.resolve()
        self.assertEqual(r.authority, "ark.cn-beijing.volces.com")
        self.assertEqual(r.prefix, "/api/v3/contents/generations")
        self.assertEqual(r.headers(), {"Authorization": "Bearer ark-secret"})
        self.assertNotIn("ark-secret", str(app.run(args("doctor"))) + repr(r))

    def test_openclaw(self):
        self.env.write_text(
            f"export {cfg.BASE}='{GATE}'\n{cfg.TOKEN}=secret # test\n{cfg.KEY}=unused"
        )
        r = cfg.resolve()
        self.assertEqual(r.prefix, "/route/api/v3/contents/generations")
        self.assertEqual(r.headers(), {"Authorization": "Bearer secret"})
        self.assertNotIn("gw.example", str(r.describe()))
        os.environ["ARK_API_KEY"] = "direct"
        self.assertFalse(cfg.resolve().custom)
        os.environ[cfg.BASE] = GATE
        with self.assertRaises(ERR):
            cfg.resolve().headers()

    def test_legacy_gateway(self):
        base, token, key = cfg.LEGACY
        os.environ.update({base: GATE + "/text-to-speech", key: "old"})
        self.assertEqual(cfg.resolve().headers(), {"X-Api-Key": "old"})
        os.environ[token] = "gateway"
        self.assertEqual(cfg.resolve().prefix, "/route/api/v3/contents/generations")
        self.assertEqual(cfg.resolve().headers(), {"Authorization": "Bearer gateway"})

    def test_fail_closed(self):
        os.environ[cfg.TOKEN] = "secret"
        for base in (
            "",
            "https://ark.cn-beijing.volces.com",
            "https://u:p@a",
            "https://host?a=b",
            "https://voice.cn-beijing.volces.com",
        ):
            with self.subTest(base=base), self.assertRaises(ERR):
                os.environ[cfg.BASE] = base
                cfg.resolve()

    def test_narration(self):
        p = self.root / "text.txt"
        p.write_text("台词原文。")
        r = body(
            "synthesize",
            "--text-file",
            str(p),
            "--reference",
            "speaker://abc",
            "--speech-rate",
            "-10",
            "--subtitles",
            "both",
        )
        self.assertEqual(r["model"], "doubao-seed-audio-1-5-261128")
        self.assertTrue(r["content"][0]["text"].endswith("台词原文。"))
        self.assertIn("@音频1", r["content"][0]["text"])
        self.assertEqual(r["audio_config"], {"sample_rate": 44100, "speech_rate": -10})
        self.assertEqual(r["include"], ["subtitles.srt", "subtitles.jsonl"])

    def test_voiceover(self):
        p = self.root / "voice.wav"
        p.write_bytes(b"test")
        r = body(
            "voiceover",
            "--video",
            VIDEO,
            "--reference",
            str(p),
            "--reference",
            "file://file-v-abc",
            "--prompt",
            "@音频1 说你好，@音频2 回答你好。",
            "--with-video",
        )
        self.assertEqual(r["content"][1]["audio_url"]["url"], "data:audio/wav;base64,dGVzdA==")
        self.assertEqual(
            r["content"][-1],
            {"video_url": {"url": VIDEO}, "role": "reference_video", "type": "video_url"},
        )
        self.assertEqual(r["include"], ["video_url"])

    def test_translate(self):
        r = body(
            "dub",
            "--video",
            VIDEO,
            "--target",
            "pt-BR",
            "--enhance",
            "medium",
            "--source-subtitles",
            "both",
            "--subtitles",
            "srt",
        )
        self.assertEqual(
            r["content"],
            [{"video_url": {"url": VIDEO}, "role": "dubbing_video", "type": "video_url"}],
        )
        self.assertEqual(
            r["dubbing_config"], {"target_language": "pt-BR", "dialogue_enhancement": "medium"}
        )
        self.assertEqual(
            r["include"], ["subtitles.srt", "subtitles_source.srt", "subtitles_source.jsonl"]
        )
        self.assertEqual(len(app.LANGUAGES), 30)

    def test_custom_srt(self):
        r = body("dub", "--video", VIDEO, "--target", "en", "--srt", URL)
        self.assertEqual(r["dubbing_config"]["custom_subtitle"], {"format": "srt", "url": URL})
        self.assertNotIn("include", r)
        self.assertEqual(r["audio_config"], {"sample_rate": 44100})

    def test_preflight(self):
        p = self.root / "clip.mp4"
        p.write_bytes(b"test")
        srt = self.root / "en.srt"
        srt.write_text(CUE)
        a = args(
            "dub",
            "--video",
            str(p),
            "--srt",
            str(srt),
            "--target",
            "en",
            "--tos-prefix",
            "tos://example/stage",
            "--dry-run",
        )
        with patch("inputs.upload") as upload, patch("transport.generate") as generate:
            self.assertEqual(app.run(a)["uploads"], 2)
            upload.assert_not_called()
            generate.assert_not_called()
        with (
            patch("inputs.shutil.which", return_value="tosutil"),
            patch("inputs.subprocess.run", return_value=MagicMock(returncode=0)) as call,
        ):
            inputs.upload([(p, VIDEO)])
            self.assertEqual(call.call_args.args[0], ["tosutil", "cp", str(p), VIDEO])

    def test_srt_windows(self):
        p = self.root / "en.srt"
        p.write_text(CUE)
        self.assertEqual(inputs.check_srt(p, 2)["end_ms"], 2000)
        with self.assertRaises(ERR):
            inputs.check_srt(p, 1)
        for invalid in (
            "",
            CUE.replace("02,000", "15,001"),
            CUE + "\n2" + CUE[1:],
            CUE.replace("02,000", "00,000"),
        ):
            p.write_text(invalid)
            with self.assertRaises(ERR):
                inputs.check_srt(p)

    def test_invalid_combinations(self):
        for items in [
            ("voiceover", "--video", VIDEO, "--with-video", "--text", "x", "--speech-rate", "1"),
            ("dub", "--video", VIDEO, "--target", "en", "--srt", URL, "--subtitles", "srt"),
            ("separate", "--audio", "speaker://a"),
            ("synthesize", "--text", "x", "--pitch-rate", "13"),
            ("synthesize", "--prompt", "x" * 10001),
            ("synthesize", "--text", "x", "--format", "ogg_opus", "--sample-rate", "16000"),
            ("synthesize", "--text", "x", *(["--reference", URL] * 7)),
        ]:
            with self.subTest(mode=items[0]), self.assertRaises(ERR):
                body(*items)

    def test_split_tracks(self):
        r = body("separate", "--audio", URL, "--format", "ogg_opus")
        self.assertEqual(r["content"][1]["role"], "separate_audio")
        self.assertEqual(r["audio_config"], {"sample_rate": 48000})
        data = {
            "content": {
                "audios": [{"type": t, "url": URL} for t in ("speaker", "speaker", "composite")]
            }
        }
        self.assertEqual(
            [name for name, _ in net.artifacts(data, r, "")],
            ["01-speaker.ogg", "02-speaker.ogg", "03-composite.ogg"],
        )

    def test_dry_run_private(self):
        result = app.run(args("voiceover", "--video", URL, "--text", "hidden", "--dry-run"))
        self.assertNotIn("hidden", json.dumps(result))

    def test_mock_roundtrip(self):
        os.environ.update({cfg.BASE: GATE, cfg.TOKEN: "test-token"})
        dest = self.root / "export"
        a = args(
            "dub",
            "--video",
            VIDEO,
            "--target",
            "en",
            "--subtitles",
            "srt",
            "--source-subtitles",
            "jsonl",
            "--with-video",
            "--out",
            str(dest),
        )
        data = {
            "content": {
                "audios": [{"url": URL}],
                "video_url": URL,
                "subtitles": [{"format": "srt", "url": URL}],
                "subtitles_source": [{"format": "jsonl", "url": URL}],
            }
        }
        with patch("transport.http.HTTPSConnection") as api, patch("transport.PublicHTTPS") as cdn:
            resp = api.return_value.getresponse.return_value
            resp.status = 200
            resp.read.return_value = json.dumps(data).encode()

            def asset():
                response = io.BytesIO(b"download")
                response.status = 200
                response.getheader = lambda key, default: default
                return response

            cdn.return_value.getresponse.side_effect = asset
            report = app.run(a)
            self.assertEqual(
                report["files"],
                ["01-audio.wav", "video.mov", "subtitles.srt", "subtitles_source.jsonl"],
            )
            self.assertNotIn("hidden", (dest / "result.json").read_text())
            for name in report["files"]:
                self.assertEqual((dest / name).read_bytes(), b"download")
            req = api.return_value.request.call_args
            self.assertEqual(req.args, ("POST", "/route/api/v3/contents/generations"))
            self.assertEqual(req.kwargs["headers"]["Authorization"], "Bearer test-token")
            self.assertEqual(json.loads(req.kwargs["body"])["model"], app.MODEL)
            for call in cdn.return_value.request.call_args_list:
                self.assertEqual(call.args, ("GET", "/a?signature=hidden"))
                self.assertFalse(call.kwargs)
            with self.assertRaises(FileExistsError):
                app.run(a)
            api.return_value.request.assert_called_once()

    def test_no_retry(self):
        os.environ["ARK_API_KEY"] = "test"
        with patch("transport.http.HTTPSConnection") as api, self.assertRaises(ERR):
            api.return_value.getresponse.return_value.status = 401
            net.generate(cfg.resolve(), b"{}", 100)
        api.return_value.request.assert_called_once()

    def test_reject_unsafe_download(self):
        for url in ["file:///tmp/file", "http://example.com/x", "https://127.0.0.1/test"]:
            with self.assertRaises(ERR):
                net.download(url, self.root / "audio.wav")

    def test_missing_output(self):
        with patch("transport.download", side_effect=ERR("missing")):
            report = net.save(
                {"content": {"audios": [{"url": URL}]}},
                body("synthesize", "--text", "ok", "--subtitles", "srt"),
                "",
                self.root,
            )
        self.assertEqual(report["missing"], ["01-audio.wav", "subtitles.srt"])

    def test_probe_for_dubbing(self):
        video = dict(codec_type="video", width=1280, height=720, avg_frame_rate="30/1")
        info = dict(streams=[video], format={"duration": "5.00"})
        with (
            patch("inputs.shutil.which", return_value="ffprobe"),
            patch("inputs.subprocess.run") as proc,
        ):
            proc.return_value.stdout = json.dumps(info)
            self.assertEqual(inputs.probe("demo.mp4", True, 360), 5)
            with self.assertRaises(ERR):
                inputs.probe("demo.mp4", True, 360, True)
            info["streams"].append({"codec_type": "audio"})
            proc.return_value.stdout = json.dumps(info)
            self.assertEqual(inputs.probe("demo.mp4", True, 360, True), 5)

    def test_simple_text_and_watermark(self):
        item = body("synthesize", "--text", "Hello", "--watermark")
        self.assertTrue(item["watermark"])
        self.assertEqual(len(item["content"]), 1)
        self.assertEqual(item["content"][0]["type"], "text")
