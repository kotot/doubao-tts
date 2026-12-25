"""Keep the Ark or gateway credential and its destination together."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

OFFICIAL_HOST = "ark.cn-beijing.volces.com"
API_PATH = "/api/v3/contents/generations"
BASE = "DOUBAO_SEED_AUDIO_API_BASE_URL"
TOKEN = "DOUBAO_SEED_AUDIO_PROXY_TOKEN"
KEY = "DOUBAO_SEED_AUDIO_API_KEY"
LEGACY = ("DOUBAO_TTS_API_BASE_URL", "DOUBAO_TTS_PROXY_TOKEN", "DOUBAO_TTS_API_KEY")
DIRECT = ("ARK_API_KEY", "SEEDAUDIO_ARK_API_KEY")
NAMES = (BASE, TOKEN, KEY, *LEGACY, *DIRECT)


class SeedError(Exception):
    pass


def openclaw_files():
    return dict.fromkeys((Path("/root/.openclaw/.env"), Path.home() / ".openclaw/.env"))


def dotenv(path):
    """Read only the configuration allowlist. Never expand variables or evaluate shell syntax."""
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
                        raise SeedError(f"OpenClaw .env 中 {name} 引号格式异常")
                else:
                    value = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
                values[name] = value
    except (FileNotFoundError, PermissionError, NotADirectoryError):
        return {}
    except (OSError, UnicodeError):
        raise SeedError("OpenClaw .env 无法读取，请检查文件和 UTF-8 编码") from None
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
            auth_header="Authorization: Bearer" if self.key_name != LEGACY[2] else "X-Api-Key",
        )

    def headers(self):
        if not self.secret:
            raise SeedError("请配置 ARK_API_KEY 或完整的专用网关配置，可用 --dry-run 预演")
        if self.key_name == LEGACY[2]:
            return {"X-Api-Key": self.secret}
        return {"Authorization": "Bearer " + self.secret}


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
        raise SeedError("API Base URL 需要 HTTP(S) 地址，不含账号、查询参数或片段") from None
    prefix = url.path.rstrip("/")
    if prefix.endswith("/api/v3/text-to-speech"):
        prefix = prefix.removesuffix("/text-to-speech")
    if prefix.endswith("/api/v3"):
        prefix += "/contents/generations"
    elif not prefix.endswith("/contents/generations"):
        prefix += API_PATH
    return url.scheme, url.netloc, prefix


def sources():
    yield "environment", os.environ
    for index, path in enumerate(openclaw_files()):
        yield ("openclaw-root" if index == 0 else "openclaw-home"), dotenv(path)


def resolve():
    for source, values in sources():

        def get(name):
            return values.get(name, "").strip()

        for group in ((BASE, TOKEN, KEY), LEGACY):
            base, token, key = map(get, group)
            if not (base or token or (key and group != LEGACY)):
                continue
            if token and not base:
                raise SeedError(f"{group[1]} 需要同一来源的 {group[0]}")
            scheme, host, path = endpoint(base)
            hostname = urlsplit(f"{scheme}://{host}").hostname.lower().rstrip(".")
            if hostname == "voice.cn-beijing.volces.com":
                raise SeedError("旧语音域名不支持方舟接口，请改用方舟直连或兼容网关")
            if hostname == OFFICIAL_HOST and (token or group == LEGACY or scheme != "https"):
                raise SeedError("方舟直连请使用 HTTPS 和方舟 API Key")
            name = group[1] if token else group[2] if key else ""
            return checked(Route(scheme, host, path, source, name, token or key, bool(base)))
        for name in DIRECT:
            if get(name):
                return checked(Route(*endpoint(""), source, name, get(name), False))
    return Route(*endpoint(""), "none", "", "", False)


def checked(route):
    if any(not 33 <= ord(ch) <= 126 for ch in route.secret):
        raise SeedError("密钥或 Token 格式异常，请仅提供凭证本身")
    return route
