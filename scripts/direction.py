"""Build a performance brief locally. The spoken copy is always supplied by the user."""

import json
import math
import re
from pathlib import Path

from seed_config import SeedError

PRESETS = {
    "natural": "像面对一个人说话，按意群停连，句尾收清。",
    "explainer": "像带同事实际操作。重读动作和对象，步骤之间留出反应时间。",
    "documentary": "语气克制，转场前留白。新信息轻重分明，句尾自然落下。",
    "story": "像向熟人讲述亲历的事。转折前稍停，让情绪随事件变化。",
    "dialogue": "保持每个角色的音色与口音。听完对方再接话，重音跟着回应的意图走。",
}


def options(parser, raw=True):
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="直接朗读的原文")
    group.add_argument("--text-file", type=Path, help="UTF-8 文稿")
    group.add_argument("--script", type=Path, help="逐句导演脚本 JSON，见 references/direction.md")
    if raw:
        group.add_argument("--prompt", help="原样使用完整提示词，跳过自动编排")
    parser.add_argument("--preset", choices=PRESETS)
    parser.add_argument("--style", help="整体表演要求")
    parser.add_argument("--duration", type=float, help="可用秒数，供本地检查与提示词引导")
    parser.add_argument(
        "--reference", action="append", default=[], help="按角色顺序提供授权音色参考，可重复"
    )


def seconds(value, zero=False):
    if type(value) not in (int, float) or not (0 <= value <= 360) or (not zero and not value):
        raise SeedError("请提供 0 至 360 秒内的有效时间，结束时间和总时长须大于 0")
    return value


def estimate(text):
    # Editorial triage only. A number, name or abbreviation can take much longer.
    han = len(re.findall(r"[\u3400-\u9fff]", text))
    words = len(re.findall(r"[A-Za-z]+(?:['’-][a-zA-Z]+)*", text))
    digits = len(re.findall(r"[0-9]", text))
    if not han + words + digits or re.search(r"[^\u3400-\u9fffA-Za-z0-9\s\W_]", text):
        return None
    pauses = len(re.findall(r"[，。；：！？、…,.!?;:\n]+", text))
    return round(han / 4 + words / 2.5 + digits / 4 + pauses * 0.15, 2)


def read_script(file):
    try:
        rows = json.loads(file.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise SeedError("导演脚本需要 UTF-8 JSON 数组") from None
    if not isinstance(rows, list) or not rows:
        raise SeedError("导演脚本需要非空 JSON 数组")
    return rows


def compose(a, video=False, duration=None):
    """Return the exact prompt, spoken copy for local comparison and safe metrics."""
    n = len(a.reference)
    if n > 6:
        raise SeedError("最多提供 6 个音色参考")
    if a.duration is not None:
        seconds(a.duration)
        if duration is not None and a.duration > duration + 0.05:
            raise SeedError("指定的配音时长超过视频时长")
        duration = a.duration
    raw = getattr(a, "prompt", None)
    if raw is not None:
        if a.style or a.preset or a.duration is not None:
            raise SeedError("--prompt 已包含完整说明，不能再指定风格或时长")
        ids = set(re.findall(r"@音频(\d+)", raw))
        if (ids or n > 1) and ids != {str(i) for i in range(1, n + 1)}:
            raise SeedError("请逐一核对提示词的 @音频编号和 --reference 顺序")
        return raw, None, {"mode": "raw", "warnings": []}
    if a.script:
        rows = read_script(a.script)
    else:
        if n > 1:
            raise SeedError("多音色请用 --script 分配角色或在 --prompt 中标注 @音频编号")
        text = a.text_file.read_text(encoding="utf-8-sig") if a.text_file else a.text
        rows = [{"text": text}]
    cast = {}
    lines = []
    spoken = []
    estimates = []
    warnings = []
    last = 0
    timed = isinstance(rows[0], dict) and "start" in rows[0]
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) - {
            "speaker",
            "text",
            "delivery",
            "reference",
            "start",
            "end",
        }:
            raise SeedError(f"第 {i} 条导演脚本字段无效")
        text = row.get("text")
        speaker = row.get("speaker", "旁白")
        note = row.get("delivery", "")
        if (
            not all(isinstance(s, str) for s in [text, speaker, note])
            or not text.strip()
            or not speaker.strip()
        ):
            raise SeedError(f"第 {i} 条台词、角色或读法无效")
        ref = row.get("reference", 1 if n == 1 else None)
        if (n or "reference" in row) and (type(ref) is not int or not 1 <= ref <= n):
            raise SeedError(f"第 {i} 条需要对应的音色编号，从 1 开始")
        if cast.setdefault(speaker, ref) != ref:
            raise SeedError(f"第 {i} 条角色的音色编号发生变化")
        window = ""
        estimate_s = estimate(text)
        estimates.append(estimate_s)
        if ("start" in row) != timed or ("end" in row) != timed:
            raise SeedError("逐句时间窗需全部提供 start 和 end，或全部省略")
        if timed:
            start, end = seconds(row["start"], True), seconds(row["end"])
            if not last <= start < end or (duration is not None and end > duration):
                raise SeedError(f"第 {i} 条时间窗乱序、重叠或超出时长")
            last = end
            window = f"[{start}s:{end}s] "
            if estimate_s is not None and estimate_s > end - start:
                warnings.append(
                    f"第 {i} 句估读 {estimate_s:g} 秒，超过 {end - start:.2f} 秒窗口，留意抢词"
                )
        role = speaker + (f"（@音频{ref}）" if ref else "")
        delivery = f"（{note}）" if note.strip() else ""
        lines.append(f"{window}{role}{delivery}说：“{text}”")
        spoken.append(text)
    if n and set(cast.values()) != set(range(1, n + 1)):
        raise SeedError("有未分配给角色的音色参考")
    total = None if None in estimates else round(math.fsum(estimates), 2)
    if total is None:
        warnings.append("部分文字无法估读，请试读确认节奏")
    elif not timed and total > (duration or 360):
        warnings.append("估读时长超过可用时间，建议分段或调整镜头")
    preset = a.preset or ("dialogue" if len(cast) > 1 else "natural")
    style = (PRESETS[preset] if a.preset or not a.style else "") + (a.style or "")
    brief = ["只生成人声，逐字保留台词，不增删、不读表演说明。", style]
    if video:
        brief.append("让句子起落配合画面中的动作和切镜，给关键动作留白。")
    if a.duration is not None:
        brief.append(f"请在 {a.duration:g} 秒内完成，保留自然停顿。")
    if a.script:
        brief.append("按顺序只读各句引号内的台词。")
        brief.extend(lines)
    else:
        if n:
            brief.append("使用 @音频1 的音色。")
        brief.extend(["旁白原文如下。", spoken[0]])
    return (
        "\n".join(brief),
        "\n".join(spoken),
        dict(
            mode="script" if a.script else "text",
            segments=len(rows),
            speakers=len(cast),
            estimated_seconds=total,
            available_seconds=duration,
            timed=timed,
            warnings=warnings,
        ),
    )


def checked_prompt(text):
    if not text.strip() or len(text) > 10000:
        raise SeedError("包含表演说明的完整提示词应为 1 至 10000 字符，请按镜头分段")
    return text


def glossary(entries):
    if len(entries) > 20:
        raise SeedError("术语表最多 20 项")
    items = []
    for entry in entries:
        pair = [s.strip() for s in entry.split("=")]
        if len(pair) != 2 or any(not s or len(s) > 50 or len(s.split()) > 5 for s in pair):
            raise SeedError("术语格式为 源词=译词，每项最多 50 字符且至多 5 个单词")
        items.append(dict(source=pair[0], target=pair[1]))
    return items
