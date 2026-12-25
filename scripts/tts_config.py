"""Resolve one TTS route for the entire synthesis, without modifying the environment."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

OFFICIAL_HOST = "voice.cn-beijing.volces.com"
BASE = "DOUBAO_TTS_API_BASE_URL"
TOKEN = "DOUBAO_TTS_PROXY_TOKEN"
KEY = "DOUBAO_TTS_API_KEY"
ALIASES = ("MODEL_SPEECH_API_KEY", "SEEDAUDIO_API_KEY")
NAMES = (BASE, TOKEN, KEY, *ALIASES)
API_PATH = "/api/v3/text-to-speech"


class TTSError(Exception):
    pass


def openclaw_files():
    return dict.fromkeys((Path("/root/.openclaw/.env"), Path.home() / ".openclaw/.env"))


def dotenv(path):
    """Read only the TTS allowlist. Never expand variables or evaluate shell syntax."""
    values = {}
    try:
        with path.open(encoding="utf-8-sig") as lines:
            for line in lines:
                name, sep, raw = line.strip().removeprefix("export ").partition("=")
                name = name.strip()
                if not sep or name not in NAMES or name in values:
                    continue
                raw = raw.strip()
                if raw.startswith(("'", '"')):
                    value, close, tail = raw[1:].partition(raw[0])
                    if not close or (tail.strip() and not tail.strip().startswith("#")):
                        raise TTSError(f"OpenClaw .env 中 {name} 引号格式异常")
                else:
                    value = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
                values[name] = value
    except (FileNotFoundError, PermissionError, NotADirectoryError):
        return {}
    except (OSError, UnicodeError):
        raise TTSError("OpenClaw .env 无法读取，请检查文件和 UTF-8 编码") from None
    return values


@dataclass(frozen=True)
class Route:
    scheme: str
    authority: str
    prefix: str = field(repr=False)
    source: str
    key_name: str
    secret: str = field(repr=False)
    custom: bool

    def describe(self):
        # A gateway may put sensitive routing information in its URL prefix.
        return dict(
            key_source=self.key_name or None,
            config_source=self.source,
            endpoint="custom" if self.custom else "official",
            scheme=self.scheme,
            auth_header="Authorization: Bearer" if self.key_name == TOKEN else "X-Api-Key",
        )

    def headers(self):
        if not self.secret:
            if self.custom:
                raise TTSError(
                    "请在自定义地址的同一来源配置 DOUBAO_TTS_PROXY_TOKEN 或 DOUBAO_TTS_API_KEY"
                )
            raise TTSError("请配置 DOUBAO_TTS_API_KEY，或用 --dry-run 预演")
        if self.key_name == TOKEN:
            return {"Authorization": "Bearer " + self.secret}
        return {"X-Api-Key": self.secret}

    def path(self, voice, ws=False):
        suffix = "streaming-input" if ws else "streaming"
        return f"{self.prefix}/{quote(voice, safe='')}/{suffix}"

    def websocket_url(self, voice):
        scheme = "wss" if self.scheme == "https" else "ws"
        return f"{scheme}://{self.authority}{self.path(voice, True)}"


def endpoint(raw):
    if not raw:
        return "https", OFFICIAL_HOST, API_PATH
    try:
        url = urlsplit(raw)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.port == 0
            or url.username is not None
            or url.netloc.endswith(":")
            or not raw.isascii()
            or re.search(r"[\x00-\x20\x7f\\?#]", raw)
            or "%" in url.netloc
        ):
            raise ValueError
    except ValueError:
        raise TTSError(
            "DOUBAO_TTS_API_BASE_URL 需要 HTTP(S) 地址，不含账号、查询参数或片段"
        ) from None
    prefix = url.path.rstrip("/")
    if prefix.endswith("/api/v3"):
        prefix += "/text-to-speech"
    elif not prefix.endswith(API_PATH):
        prefix += API_PATH
    return url.scheme, url.netloc, prefix


def sources():
    yield "environment", os.environ
    for index, path in enumerate(openclaw_files()):
        yield ("openclaw-root" if index == 0 else "openclaw-home"), dotenv(path)


def resolve():
    # A route and its dedicated credential are an atomic pair. A lower priority
    # dotenv must not redirect a process credential (or vice versa).
    fallback = None
    for source, values in sources():
        base = values.get(BASE, "").strip()
        token = values.get(TOKEN, "").strip()
        key = values.get(KEY, "").strip()
        if base or token or key:
            if token and not base:
                raise TTSError("DOUBAO_TTS_PROXY_TOKEN 需要同一来源的 DOUBAO_TTS_API_BASE_URL")
            scheme, authority, prefix = endpoint(base)
            if token and urlsplit(base).hostname.rstrip(".").lower() == OFFICIAL_HOST:
                raise TTSError("代理 Token 不能发送到豆包直连域名")
            name = TOKEN if token else KEY if key else ""
            return checked(Route(scheme, authority, prefix, source, name, token or key, bool(base)))
        if fallback is None:
            for name in ALIASES:
                if values.get(name, "").strip():
                    fallback = Route(*endpoint(""), source, name, values[name].strip(), False)
                    break
    return checked(fallback or Route(*endpoint(""), "none", "", "", False))


def checked(route):
    if any(not 33 <= ord(ch) <= 126 for ch in route.secret):
        raise TTSError("密钥或 Token 格式异常，请仅提供凭证本身")
    return route
