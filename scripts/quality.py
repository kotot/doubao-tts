"""Offline technical checks. No recognition, uploads, file edits or listening claims."""

import array
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import unicodedata
import wave

from direction import estimate
from inputs import read_srt
from seed_config import SeedError

MEDIA_ERRORS = (
    OSError,
    ValueError,
    EOFError,
    KeyError,
    TypeError,
    OverflowError,
    wave.Error,
    subprocess.SubprocessError,
    SeedError,
)


def options(p):
    p.add_argument("audio", type=Path, help="待检查的本地音轨")
    p.add_argument("--video", type=Path, help="配音后成片")
    p.add_argument("--srt", type=Path, help="与该音轨对应的本地 SRT")
    p.add_argument("--text-file", type=Path, help="仅含待朗读原文的 UTF-8 文稿")
    p.add_argument("--duration", type=float, help="预期音轨长度（秒）")


def waveform(path, issues, skipped):
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        frames = w.getnframes()
        if not frames or not rate:
            raise SeedError("空音频")
        result = {"duration_s": round(frames / rate, 3), "sample_rate": rate}
        if w.getsampwidth() != 2:
            skipped.append("仅检查 16 位 PCM WAV 的电平")
            return result
        peak, rails, count = 0, 0, 0
        while True:
            data = w.readframes(32768)
            if not data:
                break
            samples = array.array("h", data)
            if sys.byteorder != "little":
                samples.byteswap()
            low, high = min(samples), max(samples)
            peak = max(peak, abs(low), high)
            if high == 32767 or low == -32768:
                rails += samples.count(32767) + samples.count(-32768)
            count += len(samples)
        if count != frames * w.getnchannels():
            issues.append("WAV 实际采样数与文件头不符，检查是否截断")
        result.update(
            peak_dbfs=round(20 * math.log10(peak / 32768), 2) if peak else None,
            full_scale_samples=rails,
        )
        if not peak:
            issues.append("音轨全静音")
        elif peak < 328:
            issues.append("音轨峰值低于约 −40 dBFS，请确认音量")
        if rails >= max(3, count * 0.001):
            issues.append("满幅采样较多，请试听是否削波")
        return result


def inspect_media(path, video, issues, skipped):
    if not path.is_file() or not path.stat().st_size:
        raise SeedError("文件缺失或为空")
    if not video and path.suffix.lower() == ".wav":
        return waveform(path, issues, skipped)
    if path.suffix.lower() == ".pcm":
        skipped.append("裸 PCM 缺少声道与位宽信息")
        return {}
    if not shutil.which("ffprobe"):
        skipped.append(
            "未找到 ffprobe，跳过成片检查" if video else "未找到 ffprobe，跳过压缩音轨检查"
        )
        return {}
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-show_entries",
            "format=duration:stream=codec_type,duration",
            "-of",
            "json",
            str(path.resolve()),
        ],
        capture_output=True,
        timeout=30,
        check=True,
    )
    data = json.loads(proc.stdout)
    streams = {s["codec_type"]: s for s in reversed(data["streams"])}
    for kind in ("video", "audio") if video else ("audio",):
        if kind not in streams:
            issues.append(f"缺少 {kind} 流")
    length = float(data["format"]["duration"])
    if not math.isfinite(length) or length <= 0:
        raise SeedError("无效时长")
    if not video:
        skipped.append("压缩音频未检查采样电平")
    result = {"duration_s": round(length, 3)}
    if video and all(k in streams for k in ("audio", "video")):
        times = [s.get("duration") for s in (streams["audio"], streams["video"])]
        if all(t not in (None, "N/A") for t in times):
            delta = round(float(times[0]) - float(times[1]), 3)
            if math.isfinite(delta):
                result["av_delta_s"] = delta
                if abs(delta) > 0.25:
                    issues.append("成片内音视频流时长相差超过 250 毫秒")
        else:
            skipped.append("成片缺少流时长，无法核对内部音画长度")
    return result


def normalize(copy):
    # Keep decimals, ratios, percentages, apostrophes and other meaningful symbols.
    text = unicodedata.normalize("NFC", copy)
    kept = []
    for i, c in enumerate(text):
        if c.isspace():
            continue
        numeric = 0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit()
        if c in '，,。．.!！?？；;：:、…“”「」『』"（）()' and not numeric:
            continue
        kept.append(c)
    return "".join(kept)


def captions(path, expected, limit, issues):
    cues = list(read_srt(path, custom=False))
    result = {"cues": len(cues), "end_ms": cues[-1][1]}
    if limit is not None and cues[-1][1] > round(limit * 1000) + 100:
        issues.append("字幕末尾超出媒体时长 100 毫秒以上")
    dense = []
    for i, (start, end, text) in enumerate(cues, 1):
        length = estimate(text)
        if length is not None and length > (end - start) / 1000 * 1.2:
            dense.append(i)
    if dense:
        result["dense_cues"] = dense
        issues.append("请优先复听 dense_cues 中的密集对白")
    if expected is not None:
        original = normalize(expected)
        actual = normalize("".join(row[2] for row in cues))
        result["normalized_text_match"] = original == actual
        if original != actual:
            pos = next(
                (i for i, (a, b) in enumerate(zip(original, actual)) if a != b),
                min(len(original), len(actual)),
            )
            result["first_difference_1based"] = pos + 1
            issues.append("字幕与原稿有差异，请对照录音确认数字、漏字或改词")
    return result


def review(audio, video=None, srt=None, expected=None, duration=None):
    """Report only measurements and cue indices, never the transcript."""
    issues, skipped = [], []
    report = dict(issues=issues, skipped=skipped, listening="required")
    for name, path in (("audio", audio), ("video", video)):
        if path is None:
            continue
        try:
            report[name] = inspect_media(path, name == "video", issues, skipped)
        except MEDIA_ERRORS:
            issues.append(f"{name} 无法读取，请检查文件是否完整、格式是否受支持")
    length = report.get("audio", {}).get("duration_s")
    movie = report.get("video", {}).get("duration_s")
    if duration is not None:
        report["expected_s"] = duration
    if length is not None and duration is not None and abs(length - duration) > 0.25:
        issues.append("音轨与预期时长相差超过 250 毫秒")
    if movie is not None and length is not None and abs(movie - length) > 0.25:
        issues.append("独立音轨与成片时长相差超过 250 毫秒")
    if srt is not None:
        try:
            limits = [v for v in (length, movie, duration) if v is not None]
            report["subtitles"] = captions(srt, expected, min(limits, default=None), issues)
        except MEDIA_ERRORS:
            issues.append("SRT 缺失、编码错误、序号异常或时间窗无效")
    elif expected is not None:
        skipped.append("没有目标语 SRT，未进行字幕对稿")
    report["status"] = "review" if issues else "partial" if skipped else "checked"
    return report


def generated(folder, files, expected=None, duration=None, local_srt=None):
    movie = next((folder / name for name in files if name.startswith("video.")), None)
    srt = folder / "subtitles.srt" if "subtitles.srt" in files else local_srt
    return {
        name: review(folder / name, movie, srt, expected, duration)
        for name in files
        if name[:2].isdigit()
    }
