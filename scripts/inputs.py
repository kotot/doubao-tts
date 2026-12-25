"""Validate local inputs before any upload or generation."""

import base64
import json
import re
import shutil
import subprocess
import uuid
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlsplit

from seed_config import SeedError

MB = 1024**2
STAMP = r"(\d{2}):([0-5]\d):([0-5]\d),(\d{3})"


def read_srt(path, duration=None, custom=True):
    text = path.read_text(encoding="utf-8-sig").strip()
    last = 0
    for index, block in enumerate(re.split(r"\n[ \t]*\n+", text), 1):
        rows = block.splitlines()
        times = (
            re.fullmatch(STAMP + r"\s+-->\s+" + STAMP, rows[1].strip()) if len(rows) >= 3 else None
        )
        if not times or rows[0].strip() != str(index) or not "".join(rows[2:]).strip():
            raise SeedError(f"SRT 第 {index} 条格式或序号错误")
        parts = list(map(int, times.groups()))

        def ms(h, m, s, x):
            return ((h * 60 + m) * 60 + s) * 1000 + x

        start, end = ms(*parts[:4]), ms(*parts[4:])
        if (
            start < last
            or start >= end
            or (custom and end - start > 15000)
            or (duration is not None and end > round(duration * 1000))
        ):
            raise SeedError(f"SRT 第 {index} 条时间窗无效、重叠、超出视频或超过 15 秒")
        last = end
        yield start, end, "\n".join(rows[2:])


def check_srt(path, duration=None):
    rows = list(read_srt(path, duration))
    return {"cues": len(rows), "end_ms": rows[-1][1]}


def remote(value, tos=False):
    if "://" not in value:
        return False
    parsed = urlsplit(value)
    if (
        parsed.scheme not in (("http", "https", "tos") if tos else ("http", "https"))
        or not parsed.hostname
        or parsed.username is not None
        or parsed.port == 0
        or re.search(r"[\s\\#\x00-\x1f]", value)
        or (parsed.scheme == "tos" and (parsed.query or not parsed.path.strip("/")))
    ):
        raise SeedError("请检查素材地址的协议、对象路径及 URL 编码")
    return True


def local(value, suffixes, max_mb):
    p = Path(value).expanduser().absolute()
    if (
        not p.is_file()
        or p.suffix.lower() not in suffixes
        or not 0 < p.stat().st_size <= max_mb * MB
    ):
        raise SeedError(f"需要非空的本地 {'/'.join(suffixes)} 文件，最大 {max_mb} MB")
    return p


def probe(path, video, maximum, require_audio=False):
    if not shutil.which("ffprobe"):
        return None
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-show_entries",
            "format=duration:stream=codec_type,width,height,avg_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        timeout=30,
    )
    try:
        info = json.loads(proc.stdout)
        streams = {s["codec_type"]: s for s in reversed(info["streams"])}
        stream = streams["video" if video else "audio"]
        if require_audio and "audio" not in streams:
            raise SeedError("翻配需要带语音的视频，静音视频请用 voiceover")
        seconds = float(info["format"]["duration"])
        if video:
            w, h = stream["width"], stream["height"]
            fps = Fraction(stream["avg_frame_rate"])
            if not (
                300 <= min(w, h) <= max(w, h) <= 6000
                and 0.4 <= w / h <= 2.5
                and 172800 <= w * h <= 2086876
                and 12 <= fps <= 60
            ):
                raise SeedError("视频尺寸、宽高比或帧率超出模型范围，请检查 references/usage.md")
    except (KeyError, IndexError, ValueError, TypeError, ZeroDivisionError):
        raise SeedError("ffprobe 无法识别输入媒体或时长") from None
    minimum = 4 if video else 2
    if not minimum <= seconds <= maximum:
        raise SeedError(f"素材时长应为 {minimum} 至 {maximum} 秒")
    return seconds


def audio(value, separate=False):
    if not separate and re.fullmatch(r"(speaker|file)://[\w.-]+", value):
        return value
    if remote(value):
        return value
    path = local(value, (".mp3", ".wav"), 90 if separate else 15)
    probe(path, False, 360 if separate else 30)
    return (
        "data:audio/"
        + path.suffix[1:].lower()
        + ";base64,"
        + base64.b64encode(path.read_bytes()).decode("ascii")
    )


def stage(value, prefix, uploads, subtitle=False, duration=None, require_audio=False):
    if remote(value, True):
        return value, None
    path = local(value, (".srt",) if subtitle else (".mp4", ".mov"), 5 if subtitle else 1024)
    if "," in str(path) or path.is_symlink():
        raise SeedError("tosutil 上传请使用无逗号的普通文件路径")
    if subtitle:
        check_srt(path, duration)
    else:
        duration = probe(path, True, 360, require_audio)
    if not prefix or not re.fullmatch(r"tos://[a-z0-9-]+(?:/[\w./-]*)?", prefix) or ".." in prefix:
        raise SeedError(
            "本地视频和字幕需要指定 --tos-prefix tos://bucket/prefix 或先提供可访问的 URL"
        )
    destination = f"{prefix.rstrip('/')}/{uuid.uuid4().hex}{path.suffix.lower()}"
    uploads.append((path, destination))
    return destination, duration


def upload(uploads):
    for path, url in uploads:
        if not shutil.which("tosutil"):
            raise SeedError("本地视频和字幕上传需要已配置的 tosutil")
        proc = subprocess.run(
            ["tosutil", "cp", str(path), url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1200,
        )
        if proc.returncode:
            raise SeedError("tosutil 上传失败，请检查存储桶配置与权限")
