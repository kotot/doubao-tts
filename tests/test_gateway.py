"""Offline route and credential tests. Never read actual OpenClaw settings."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tts
import tts_config as cfg
import transport


class Gateway(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "root.env"
        self.home = Path(tmp.name) / "home.env"
        for mock in (
            patch.dict(os.environ, {}, clear=True),
            patch.object(cfg, "openclaw_files", return_value=(self.root, self.home)),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def test_dotenv_allowlist(self):
        self.home.write_text(
            "# comment\nexport DOUBAO_TTS_API_KEY = 'x=y#z' # placeholder\n"
            'DOUBAO_TTS_API_BASE_URL="https://gw.invalid/p/"\n'
            "API_KEY=unrelated\nOTHER=$(echo ignored)\n",
            encoding="utf-8",
        )
        route = cfg.resolve()
        self.assertEqual(route.source, "openclaw-home")
        self.assertEqual(route.headers(), {"X-Api-Key": "x=y#z"})
        self.assertEqual(route.path("a/b"), "/p/api/v3/text-to-speech/a%2Fb/streaming")
        self.assertEqual(set(cfg.dotenv(self.home)), {cfg.KEY, cfg.BASE})
        self.assertFalse(os.environ)

    def test_precedence(self):
        self.home.write_text(f"{cfg.KEY}=home")
        self.root.write_text(f"{cfg.KEY}=root")
        self.assertEqual(cfg.resolve().secret, "root")
        os.environ[cfg.KEY] = "process"
        self.assertEqual(cfg.resolve().secret, "process")
        self.assertEqual(cfg.resolve().source, "environment")

    def test_isolation(self):
        self.home.write_text(f"{cfg.BASE}=https://gw.invalid\n{cfg.TOKEN}=proxy")
        os.environ[cfg.KEY] = "direct"
        self.assertEqual(cfg.resolve().authority, cfg.OFFICIAL_HOST)
        os.environ.clear()
        os.environ[cfg.BASE] = "https://elsewhere.invalid"
        os.environ["MODEL_SPEECH_API_KEY"] = "direct"
        with self.assertRaises(cfg.TTSError):
            cfg.resolve().headers()

    def test_legacy_direct(self):
        for name in cfg.ALIASES:
            with patch.dict(os.environ, {name: "old"}):
                route = cfg.resolve()
                self.assertEqual(route.headers(), {"X-Api-Key": "old"})
                self.assertEqual(route.authority, cfg.OFFICIAL_HOST)

    def test_no_token_to_official(self):
        os.environ[cfg.TOKEN] = "proxy"
        for base in ("", "https://voice.cn-beijing.volces.com/"):
            os.environ[cfg.BASE] = base
            with self.assertRaises(cfg.TTSError):
                cfg.resolve()

    def test_bad_urls(self):
        for url in (
            "ftp://foo",
            "https://x:99999",
            "https://user:pass@x",
            "https://x?a=b",
            "https://x#v",
            "https://x/\nfoo",
            "https://",
            "https://x\\y",
        ):
            with self.subTest(url=url), self.assertRaises(cfg.TTSError):
                cfg.endpoint(url)

    def test_paths(self):
        for tail in ("", "/", "/api/v3/", "/api/v3/text-to-speech"):
            os.environ[cfg.BASE] = "https://gw.invalid:8443/route" + tail
            self.assertEqual(
                cfg.resolve().websocket_url("x"),
                "wss://gw.invalid:8443/route/api/v3/text-to-speech/x/streaming-input",
            )

    def test_diagnostics(self):
        os.environ.update({cfg.BASE: "https://gw.invalid/private-path", cfg.TOKEN: "private-token"})
        for args in (["doctor"], ["synth", "-t", "hi", "-o", "x.mp3", "--show-request"]):
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(tts.cli(args), 0)
            self.assertNotIn("private-", stream.getvalue() + repr(cfg.resolve()))
            self.assertEqual(json.loads(stream.getvalue())["key_source"], cfg.TOKEN)

    def test_bearer_http(self):
        self.home.write_text(
            f"{cfg.BASE}=http://127.0.0.1:8765/route\n{cfg.TOKEN}=temporary\n{cfg.KEY}=unused"
        )
        with patch.object(transport.http.client, "HTTPConnection") as client:
            response = io.BytesIO(
                b'{"event":"ready"}\n{"event":"audio","audio":"AAA="}\n'
                b'{"event":"final","is_final":true,"reason":"TTS_STREAM_FINAL_REASON_CLOSED"}\n'
            )
            response.status = 200
            client.return_value.getresponse.return_value = response
            transport.request("voice", {}, cfg.resolve(), False, 3, lambda _: None)
            client.assert_called_once_with("127.0.0.1:8765", timeout=3)
            _, path, _, headers = client.return_value.request.call_args.args
            self.assertEqual(path, "/route/api/v3/text-to-speech/voice/streaming")
            self.assertEqual(headers["Authorization"], "Bearer temporary")
            self.assertNotIn("X-Api-Key", headers)

    def test_error_redaction(self):
        os.environ.update({cfg.BASE: "https://gw.invalid", cfg.TOKEN: "hidden-token"})
        with patch.object(transport.http.client, "HTTPSConnection") as client:
            response = io.BytesIO(b'{"error":{"code":"hidden-token","message":"hidden-token"}}')
            response.status = 401
            client.return_value.getresponse.return_value = response
            with self.assertRaises(cfg.TTSError) as e:
                transport.request("voice", {}, cfg.resolve(), False, 3, lambda _: None)
            self.assertNotIn("hidden-token", str(e.exception))
            self.assertEqual(client.return_value.request.call_count, 1)


if __name__ == "__main__":
    unittest.main()
