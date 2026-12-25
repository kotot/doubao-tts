"""Convert provider alignment events to a single absolute timeline."""

import html
import json
import math
import re

from transport import TTSError


def collect(events, output, offset, role, part):
    before = len(output)
    for event in events:
        words = event.get("words") or []
        if not isinstance(words, list):
            raise TTSError("字幕 words 格式错误")
        for item in words:
            try:
                word = item["word"]
                start, end = float(item["startTime"]), float(item["endTime"])
            except (KeyError, TypeError, ValueError):
                raise TTSError("字幕缺少有效的 word/startTime/endTime") from None
            if not isinstance(word, str) or not (0 <= start <= end < math.inf):
                raise TTSError("字词时间戳无效")
            if word.strip():
                output.append(
                    dict(
                        word=word,
                        startTime=round(start + offset, 6),
                        endTime=round(end + offset, 6),
                        role=role,
                        part=part,
                    )
                )
    return len(output) > before


def stamp(seconds, vtt):
    hours, rest = divmod(round(1000 * seconds), 3600000)
    minutes, rest = divmod(rest, 60000)
    sec, ms = divmod(rest, 1000)
    return f"{hours:02}:{minutes:02}:{sec:02}" + ("." if vtt else ",") + f"{ms:03}"


def cues(words):
    text = ""
    start = end = 0
    part = None
    for item in words:
        word, t = item["word"].strip(), item["startTime"]
        if text and (
            item["part"] != part
            or t - end > 0.65
            or t - start >= 5
            or len(text) + len(word) > 36
            or text[-1] in "。！？!?"
        ):
            yield start, end, text
            text = ""
        if not text:
            start, part = t, item["part"]
            end = t
        elif re.search(r"[a-zA-Z0-9]$", text) and re.match("[a-zA-Z0-9]", word):
            text += " "
        text += word
        end = max(end, item["endTime"])
    if text:
        yield start, end, text


def render(words, fmt):
    if fmt == "json":
        return json.dumps(words, ensure_ascii=False, indent=2) + "\n"
    vtt = fmt == "vtt"
    blocks = ["WEBVTT"] if vtt else []
    for i, (start, end, text) in enumerate(cues(words), 1):
        end = max(start + 0.001, end)
        value = html.escape(" ".join(text.splitlines()), quote=False)
        blocks.append(
            ("" if vtt else f"{i}\n") + f"{stamp(start, vtt)} --> {stamp(end, vtt)}\n{value}"
        )
    return "\n\n".join(blocks) + "\n\n"
