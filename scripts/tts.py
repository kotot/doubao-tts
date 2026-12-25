#!/usr/bin/env python3
"""Doubao Seed TTS 3.0 file synthesis. Requires Python 3.9+."""

import argparse
import csv
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import wave

import captions
import transport
import tts_config
from tts_config import TTSError

MODEL = "doubao-seed-tts-3.0"
RATES = (8000, 16000, 22050, 24000, 32000, 44100, 48000)
CATALOG = Path(__file__).resolve().parents[1] / "references/voices.tsv"


def voices():
    with CATALOG.open(encoding="utf-8") as f:
        return list(
            csv.DictReader(f, fieldnames=["name", "id", "scene", "language"], delimiter="\t")
        )


def resolve(value):
    for row in voices():
        if value.casefold() in (row["name"].casefold(), row["id"].casefold()):
            return row["id"]
    if re.fullmatch(r"[\w.-]+", value, flags=re.ASCII) and (
        "_v3_" in value or value.startswith(("S_", "icl_"))
    ):
        return value
    raise TTSError("音色无法识别，请使用 voices 列出的名称或有效 3.0 音色 ID")


def chunks(text, limit):
    """Keep all characters; prefer paragraph and punctuation boundaries."""
    if not text.strip():
        raise TTSError("输入不能为空")
    pos = 0
    while len(text) - pos > limit:
        block = text[pos : pos + limit]
        cut = limit
        for delimiters in ("\n", "。！？!?；;", "，、, \t"):
            last = max(block.rfind(c) for c in delimiters)
            if last >= limit // 2:
                cut = last + 1
                break
        # Keep a tag with the next spoken phrase.
        left = block.rfind("[", 0, cut)
        if left > 0 and (
            left > block.rfind("]", 0, cut) or re.fullmatch(r"\[[A-Za-z_ -]+\]\s*", block[left:cut])
        ):
            cut = left
        if block[:cut].strip():
            yield block[:cut]
        pos += cut
    if text[pos:].strip():
        yield text[pos:]


def mapping(items):
    result = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name.strip() or not value.strip() or name.strip() in result:
            raise TTSError("每个角色只配置一次，格式为 角色=值")
        result[name.strip()] = value.strip()
    return result


def read_input(a):
    if a.text is not None:
        return a.text
    filename = a.file or a.dialogue
    if filename == "-":
        return sys.stdin.read()
    return Path(filename).read_text(encoding="utf-8-sig")


def plan(a):
    if not (1 <= a.limit <= 10000 and 0 <= a.gap_ms <= 10000 and 0 < a.timeout <= 3600):
        raise TTSError("分段长度须在 1–10000，间隔 0–10000 ms，超时 (0,3600] 秒")
    if not (0.5 <= a.speed <= 2 and 0.5 <= a.volume <= 2 and -12 <= a.pitch <= 12):
        raise TTSError("语速和音量为 0.5–2，音高为 -12–12")
    if a.instruct is not None and not a.instruct.strip():
        raise TTSError("语气指令为空")
    for rule in a.pronounce:
        if "/" not in rule or not all(s.strip() for s in rule.split("/", 1)):
            raise TTSError("--pronounce 应为 原词/读法")
    text = read_input(a)
    instructions = mapping(a.direction)
    roles = mapping(a.cast)
    if a.dialogue:
        if a.voice or a.session_id:
            raise TTSError("对白请用 --cast，脚本会为每个角色分配独立会话")
        lines = []
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            parts = re.split("[:：]", line, maxsplit=1)
            if len(parts) != 2 or parts[0].strip() not in roles or not parts[1].strip():
                raise TTSError(f"第 {number} 行缺少角色映射或台词，使用 角色：台词")
            lines.append((parts[0].strip(), parts[1].strip()))
        if (
            not lines
            or set(roles) != {role for role, _ in lines}
            or not instructions.keys() <= roles.keys()
        ):
            raise TTSError("对白角色与 --cast 或 --direction 不一致")
    else:
        if roles or instructions or a.gap_ms:
            raise TTSError("--cast、--direction、--gap-ms 仅用于 --dialogue")
        roles = {"": a.voice or "团子"}
        lines = [("", text)]
    ids = {r: resolve(v) for r, v in roles.items()}
    sessions = {r: a.session_id or str(uuid.uuid4()) for r in roles}
    parts = [
        (role, s, turn) for turn, (role, line) in enumerate(lines) for s in chunks(line, a.limit)
    ]
    multi = len(parts) > 1
    ext = a.out.suffix.lower()
    if ext not in (".wav", ".mp3", ".pcm", ".ogg"):
        raise TTSError("输出后缀应为 .mp3、.wav、.pcm 或 .ogg")
    if multi and ext == ".ogg":
        raise TTSError("多段合成请使用 WAV、PCM 或 MP3")
    a.rate = a.rate or (48000 if ext == ".ogg" else 24000)
    if ext == ".ogg" and a.rate != 48000:
        raise TTSError("Ogg Opus 只支持 48000 Hz")
    if ext == ".mp3" and a.rate == 8000 and a.bitrate == 160000:
        raise TTSError("8000 Hz 的 MP3 只支持 64000 bps")
    if a.bitrate and ext in (".wav", ".pcm"):
        raise TTSError("PCM/WAV 不使用 --bit-rate")
    if a.pipe and ext != ".pcm":
        raise TTSError("--pipe 要求输出为 .pcm")
    a.encode = multi and ext == ".mp3"
    fmt = {".ogg": "ogg_opus", ".mp3": "mp3"}.get(ext, "pcm") if not multi else "pcm"
    audio = {"format": fmt, "sample_rate": a.rate}
    if fmt != "pcm":
        audio["bit_rate"] = a.bitrate or 64000
    jobs = []
    for role, fragment, turn in parts:
        settings = {"speed": a.speed, "volume": a.volume, "pitch": a.pitch}
        instruction = instructions.get(role, a.instruct)
        if instruction:
            settings["instructions"] = [instruction]
        if a.dialect_boost:
            if not instruction:
                raise TTSError("方言增强需要 --instruct 提供方言指令")
            settings["dialect_boost"] = True
        if a.similarity_boost:
            if not ids[role].startswith(("S_", "icl_")):
                raise TTSError("--similarity-boost 仅适用于已授权的复刻音色")
            settings["similarity_boost"] = True
        if a.low_latency:
            if a.ws:
                raise TTSError("--low-latency 仅用于 HTTP")
            settings["fidelity_boost"] = False
        body = {
            "model_id": MODEL,
            "text": fragment,
            "language_code": a.language,
            "output_format": audio,
            "voice_settings": settings,
            "enable_subtitle": bool(a.subtitles),
            "text_normalization": not a.literal,
            "enable_markdown_filter": a.markdown,
            "enable_inline_tag": a.tags if a.tags is not None else not a.markdown,
        }
        if multi or a.session_id:
            body["session_id"] = sessions[role]
        if a.pronounce:
            body["pronunciation_dictionary"] = {"tone": a.pronounce}
        jobs.append({"role": role, "turn": turn, "voice": ids[role], "body": body})
    return jobs


def sidecars(a):
    formats = (
        ["srt", "vtt", "json"] if a.subtitles == "all" else [a.subtitles] if a.subtitles else []
    )
    return {
        fmt: a.out.with_suffix(".words.json" if fmt == "json" else "." + fmt) for fmt in formats
    }


def ffmpeg_executable():
    binary = shutil.which("ffmpeg")
    if binary:
        return binary
    if importlib.util.find_spec("imageio_ffmpeg") is not None:
        import imageio_ffmpeg

        try:
            return imageio_ffmpeg.get_ffmpeg_exe()
        except RuntimeError:
            pass
    return None


def encode(src, dst, a):
    command = [
        a.encoder,
        "-nostdin",
        "-v",
        "error",
        "-f",
        "s16le",
        "-ar",
        str(a.rate),
        "-ac",
        "1",
        "-i",
        str(src),
        "-c:a",
        "libmp3lame",
        "-b:a",
        str(a.bitrate or 64000),
        "-ar",
        str(a.rate),
        str(dst),
    ]
    env = {k: v for k, v in os.environ.items() if k not in tts_config.NAMES}
    if subprocess.run(command, env=env, stdout=subprocess.DEVNULL).returncode != 0:
        raise TTSError("本地 MP3 编码失败，请检查 ffmpeg 的 libmp3lame 支持")


def publish(files):
    # Hard links publish completed files without overwriting a racing writer.
    made = []
    try:
        for src, dst in files:
            os.link(src, dst)
            made.append((src, dst))
    except BaseException:
        for src, dst in made:
            if dst.exists() and src.samefile(dst):
                dst.unlink()
        raise


def run(a, jobs):
    out = a.out
    subs = sidecars(a)
    route = tts_config.resolve()
    summary = dict(
        **route.describe(),
        requests=len(jobs),
        characters=sum(len(j["body"]["text"]) for j in jobs),
        path=str(out.absolute()),
        protocol="ws" if a.ws else "http",
        sample_rate=a.rate,
        output_files=[str(p) for p in [out, *subs.values()]],
        needs_ffmpeg=a.encode,
        gap_ms=a.gap_ms,
        total_gap_ms=a.gap_ms * jobs[-1]["turn"],
    )
    if a.dry_run or a.show_request:
        summary.update(
            dry_run=True,
            parts=[
                dict(role=j["role"], voice=j["voice"], characters=len(j["body"]["text"]))
                for j in jobs
            ],
        )
        if a.show_request:
            summary["jobs"] = jobs
        return summary
    for dst in [out, *subs.values()]:
        if os.path.lexists(dst):
            raise TTSError(f"输出已存在，请换用新文件名：{dst}")
    a.encoder = ffmpeg_executable() if a.encode else None
    if a.encode and not a.encoder:
        raise TTSError("多段 MP3 需要 ffmpeg，可直接改用 .wav。尚未发送请求")
    route.headers()  # Fail before creating output directories or sending data.
    out.parent.mkdir(parents=True, exist_ok=True)
    pcm = jobs[0]["body"]["output_format"]["format"] == "pcm"
    words, missing = [], []
    with tempfile.TemporaryDirectory(prefix=".tts-", dir=out.parent) as folder:
        tmp = Path(folder)
        raw = tmp / "audio.part"
        with raw.open("wb") as stream:

            def write(data):
                stream.write(data)
                if a.pipe:
                    sys.stdout.buffer.write(data)
                    sys.stdout.buffer.flush()

            for index, job in enumerate(jobs):
                if index and jobs[index - 1]["turn"] != job["turn"] and a.gap_ms:
                    write(bytes(2 * round(a.rate * a.gap_ms / 1000)))
                start = stream.tell()
                try:
                    alignment = transport.request(
                        job["voice"], job["body"], route, a.ws, a.timeout, write
                    )
                    if pcm and (stream.tell() - start) % 2:
                        raise TTSError("16 位 PCM 字节数不完整")
                    if subs and not captions.collect(
                        alignment, words, start / (2 * a.rate), job["role"], index + 1
                    ):
                        missing.append(index + 1)
                except TTSError as exc:
                    raise TTSError(
                        f"第 {index + 1}/{len(jobs)} 段失败，已发请求可能计费，未自动重试。{exc}"
                    ) from None

        size = raw.stat().st_size
        if pcm:
            summary["duration_seconds"] = round(size / (2 * a.rate), 6)
        audio = raw
        if out.suffix.lower() == ".wav":
            audio = tmp / "audio.wav"
            with wave.open(str(audio), "wb") as wav, raw.open("rb") as src:
                wav.setparams((1, 2, a.rate, size // 2, "NONE", "not compressed"))
                while block := src.read(256 * 1024):
                    wav.writeframesraw(block)
        elif a.encode:
            audio = tmp / "audio.mp3"
            encode(raw, audio, a)
        if not audio.stat().st_size:
            raise TTSError("输出文件为空")
        files = []
        if missing:
            summary["missing_alignment_parts"] = missing
            summary["warning"] = "服务未返回完整字词时间戳，仅保存音频，未生成字幕"
            summary["output_files"] = [str(out)]
        else:
            for fmt, dst in subs.items():
                src = tmp / ("captions." + fmt)
                src.write_text(captions.render(words, fmt), encoding="utf-8")
                files.append((src, dst))
        files.append((audio, out))
        publish(files)
        summary["bytes"] = out.stat().st_size
    return summary


def cli(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="离线检查凭证是否存在和可选依赖")
    v = commands.add_parser("voices", help="按名称、用途、语言或 ID 查找内置音色")
    v.add_argument("query", nargs="?", default="")
    s = commands.add_parser("synth", help="合成文件，或离线预演")
    src = s.add_mutually_exclusive_group(required=True)
    src.add_argument("-t", "--text")
    src.add_argument("-f", "--file", help="UTF-8 文件，- 表示 stdin")
    src.add_argument("--dialogue", help="UTF-8 剧本，每行 角色：台词")
    s.add_argument("-o", "--out", required=True, type=Path, help=".mp3 / .wav / .pcm / .ogg")
    s.add_argument("-v", "--voice", help="内置名称或 3.0 ID，默认团子")
    s.add_argument("--cast", action="append", default=[], help="角色=音色，可重复")
    s.add_argument("--direction", action="append", default=[], help="角色=语气，可重复")
    s.add_argument("--gap-ms", type=int, default=0)
    s.add_argument("--language", default="auto")
    s.add_argument("--instruct")
    s.add_argument("--speed", type=float, default=1.0)
    s.add_argument("--volume", type=float, default=1.0)
    s.add_argument("--pitch", type=int, default=0)
    s.add_argument("--sample-rate", dest="rate", type=int, choices=RATES)
    s.add_argument("--bit-rate", dest="bitrate", type=int, choices=(64000, 160000))
    s.add_argument("--pronounce", action="append", default=[], help="原词/读法，可重复")
    s.add_argument("--subtitles", choices=("srt", "vtt", "json", "all"))
    s.add_argument("--markdown", action="store_true", help="解析 Markdown 及公式，默认同时关闭标签")
    s.add_argument("--tags", action=argparse.BooleanOptionalAction, default=None)
    s.add_argument("--literal", action="store_true", help="禁用数字日期自动规范化")
    s.add_argument("--dialect-boost", action="store_true")
    s.add_argument("--similarity-boost", action="store_true")
    s.add_argument("--low-latency", action="store_true")
    s.add_argument("--session-id", type=uuid.UUID)
    s.add_argument("--limit", type=int, default=10000, help="每段最多字符数")
    s.add_argument("--timeout", type=float, default=120, help="单次网络等待秒数")
    s.add_argument("--ws", action="store_true", help="分行发送已准备的文本，使用 WebSocket")
    s.add_argument(
        "--pipe", action="store_true", help="同步输出原始 PCM 到 stdout，摘要转至 stderr"
    )
    s.add_argument("--dry-run", action="store_true", help="仅输出合成计划，不含正文")
    s.add_argument("--show-request", action="store_true", help="仅预览请求参数，包含正文，不含密钥")
    a = p.parse_args(argv)
    if a.command == "voices":
        result = [
            row for row in voices() if a.query.casefold() in " ".join(row.values()).casefold()
        ]
    elif a.command == "doctor":
        result = dict(
            model=MODEL,
            **tts_config.resolve().describe(),
            voices=len(voices()),
            python=sys.version.split()[0],
            ffmpeg=bool(ffmpeg_executable()),
            websockets_installed=importlib.util.find_spec("websockets") is not None,
            online_check=False,
        )
    else:
        if a.session_id:
            a.session_id = str(a.session_id)
        result = run(a, plan(a))
    print(
        json.dumps(result, ensure_ascii=False, indent=2),
        file=sys.stderr if getattr(a, "pipe", False) else sys.stdout,
    )
    return 2 if isinstance(result, dict) and result.get("warning") else 0


if __name__ == "__main__":
    try:
        sys.exit(cli())
    except (OSError, ValueError, TTSError, wave.Error) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
