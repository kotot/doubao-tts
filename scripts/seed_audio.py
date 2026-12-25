"""Video voiceover with Doubao Seed Audio 1.5."""

import argparse
import http.client
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import inputs
import transport
from seed_config import SeedError, resolve

MODEL = "doubao-seed-audio-1-5-261128"
LANGUAGES = "zh en ja ko de fr pt-BR th id vi ms fil it ru nl pl tr sv es-ES es-MX ar pt-PT fi da no cs hu el ro hi".split()
RATES = (8000, 16000, 24000, 32000, 44100, 48000)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("doctor", help="离线检查鉴权配置")
    check = sub.add_parser("check-srt", help="离线检查 SRT")
    check.add_argument("file", type=Path)
    check.add_argument("--duration", type=float, help="视频秒数")
    for mode, label in [
        ("synthesize", "文案旁白"),
        ("voiceover", "按画面配音"),
        ("dub", "翻译或按 SRT 翻配"),
        ("separate", "音频分轨"),
    ]:
        p = sub.add_parser(mode, help=label)
        p.add_argument("--out", type=Path, help="新建输出目录，默认在当前目录下生成")
        p.add_argument("--format", choices=["wav", "mp3", "pcm", "ogg_opus"], default="wav")
        p.add_argument("--sample-rate", type=int, choices=RATES)
        p.add_argument("--timeout", type=int, default=1200, help="生成请求超时秒数")
        p.add_argument("--watermark", action="store_true", help="在生成音频末尾添加节奏标识")
        p.add_argument("--dry-run", action="store_true", help="离线预演，隐藏素材和文案")
        if mode != "separate":
            p.add_argument("--subtitles", choices=["srt", "jsonl", "both"])
        if mode in ("voiceover", "dub"):
            p.add_argument("--video", required=True, help="视频 URL、TOS URI 或本地路径")
            p.add_argument("--tos-prefix", help="显式授权将本地视频或字幕上传至此 TOS 路径")
            p.add_argument("--with-video", action="store_true", help="额外下载配音后的视频")
        if mode == "dub":
            p.add_argument("--target", choices=LANGUAGES, required=True)
            p.add_argument("--srt", help="目标语 SRT 地址或本地路径")
            p.add_argument("--source-subtitles", choices=["srt", "jsonl", "both"])
            p.add_argument("--enhance", choices=["off", "low", "medium", "high"])
        elif mode == "separate":
            p.add_argument("--audio", required=True)
            p.add_argument("--prompt", default="请将人声和其余背景声分为两轨。")
        else:
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--text", help="直接朗读的原文")
            g.add_argument("--text-file", type=Path, help="UTF-8 文稿")
            g.add_argument("--prompt", help="完整的生成指令，含台词和角色")
            p.add_argument("--style", help="朗读风格，配合 --text 或 --text-file")
            p.add_argument(
                "--reference", action="append", default=[], help="授权参考音频或音色 ID，可重复"
            )
            for name in ("speech", "pitch", "loudness"):
                p.add_argument("--" + name + "-rate", type=int)
    return parser


def prompt(a):
    if a.mode == "separate":
        return a.prompt
    if len(a.reference) > 6:
        raise SeedError("最多提供 6 个音色参考")
    if a.prompt is not None:
        if a.style:
            raise SeedError("使用 --prompt 时请将风格写在提示词内")
        if len(a.reference) > 1 and any(
            f"@音频{i}" not in a.prompt for i in range(1, len(a.reference) + 1)
        ):
            raise SeedError("多音色请在 --prompt 中按顺序引用每个 @音频编号")
        return a.prompt
    if len(a.reference) > 1:
        raise SeedError("多音色需要用 --prompt 标注 @音频1、@音频2 等角色")
    lines = a.text_file.read_text(encoding="utf-8-sig") if a.text_file else a.text
    if not lines.strip():
        raise SeedError("文稿为空")
    direction = a.style or "自然清晰，节奏舒缓，像在给观众讲解。"
    if a.mode == "voiceover":
        direction += "配合镜头节奏与画面时长。"
    if a.reference:
        direction += "使用 @音频1 的音色。"
    return f"只生成干净的人声旁白。{direction}\n请逐字朗读以下台词，不念说明，不增删或改写，不加背景声音。\n{lines}"


def media(kind, role, url):
    field = kind + "_url"
    return {"type": field, field: {"url": url}, "role": role}


def build(a):
    if not 1 <= a.timeout <= 86400:
        raise SeedError("超时秒数应在 1 至 86400 之间")
    if a.format == "ogg_opus" and a.sample_rate not in (None, 48000):
        raise SeedError("ogg_opus 仅支持 48000 Hz")
    config = {"sample_rate": a.sample_rate or (48000 if a.format == "ogg_opus" else 44100)}
    items, include, uploads = [], [], []
    body = dict(
        model=MODEL,
        content=items,
        output_format=a.format,
        audio_config=config,
        watermark=a.watermark,
    )
    if a.mode != "dub":
        text = prompt(a)
        if not text.strip() or len(text) > 10000:
            raise SeedError("包含表演说明的完整提示词应为 1 至 10000 字符，请按镜头分段")
        items.append({"type": "text", "text": text})
    if a.mode in ("voiceover", "synthesize"):
        for field, lo, hi in (
            ("speech_rate", -50, 100),
            ("loudness_rate", -50, 100),
            ("pitch_rate", -12, 12),
        ):
            value = getattr(a, field)
            if value is not None:
                if not lo <= value <= hi:
                    raise SeedError(f"{field} 范围为 {lo} 至 {hi}")
                if field == "speech_rate" and getattr(a, "with_video", False):
                    raise SeedError("输出配音视频时请通过台词和提示词控制节奏")
                config[field] = value
        for ref in a.reference:
            items.append(media("audio", "reference_audio", inputs.audio(ref)))
    if a.mode == "separate":
        items.append(media("audio", "separate_audio", inputs.audio(a.audio, True)))
    if a.mode in ("voiceover", "dub"):
        video, duration = inputs.stage(
            a.video, a.tos_prefix, uploads, require_audio=a.mode == "dub"
        )
        role = "dubbing_video" if a.mode == "dub" else "reference_video"
        items.append(media("video", role, video))
        if a.with_video:
            include.append("video_url")
        if a.mode == "dub":
            dub = {"target_language": a.target}
            if a.enhance:
                dub["dialogue_enhancement"] = a.enhance
            if a.srt is not None:
                if a.subtitles or a.source_subtitles:
                    raise SeedError("自定义字幕模式直接沿用输入 SRT，请移除字幕输出选项")
                url, _ = inputs.stage(a.srt, a.tos_prefix, uploads, True, duration)
                dub["custom_subtitle"] = {"format": "srt", "url": url}
            body["dubbing_config"] = dub
    for arg, key in (("subtitles", "subtitles"), ("source_subtitles", "subtitles_source")):
        fmt = getattr(a, arg, None)
        if fmt:
            include.extend(key + "." + x for x in (("srt", "jsonl") if fmt == "both" else [fmt]))
    if include:
        body["include"] = include
    return body, uploads


def run(a):
    if a.mode == "check-srt":
        if a.duration is not None and not 0 < a.duration <= 360:
            raise SeedError("请填写 0 至 360 秒的有效时长")
        return inputs.check_srt(a.file, a.duration)
    route = resolve()
    info = dict(model=MODEL, mode=a.mode, configured=bool(route.secret), **route.describe())
    if a.mode == "doctor":
        return info
    body, uploads = build(a)
    data = transport.encode(body)
    if a.dry_run:
        return dict(
            **info,
            dry_run=True,
            uploads=len(uploads),
            roles=[x.get("role", "text") for x in body["content"]],
            watermark=a.watermark,
            output_format=a.format,
            audio_config=body["audio_config"],
            include=body.get("include", []),
            target=getattr(a, "target", None),
            custom_srt=bool(getattr(a, "srt", None)),
        )
    route.headers()
    folder = a.out
    if folder:
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    else:
        folder = Path(tempfile.mkdtemp(prefix="seed-audio-", dir="."))
    try:
        if uploads:
            with (folder / "uploads.txt").open("x", encoding="utf-8") as f:
                f.writelines(url + "\n" for _, url in uploads)
            print(f"TOS 对象清单保存在 {folder}/uploads.txt，请按需清理。", file=sys.stderr)
            inputs.upload(uploads)
        reply = transport.generate(route, data, a.timeout)
        return transport.save(reply, body, getattr(a, "video", ""), folder)
    finally:
        try:
            folder.rmdir()
        except OSError:
            pass


def main():
    try:
        report = run(cli().parse_args())
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report.get("missing"):
            print("部分产物缺失，请先核对已下载文件与用量，避免重复计费。", file=sys.stderr)
            return 1
        return 0
    except SeedError as exc:
        print(str(exc), file=sys.stderr)
    except FileExistsError:
        print("输出路径已存在，请指定新目录。", file=sys.stderr)
    except (
        OSError,
        ValueError,
        http.client.HTTPException,
        subprocess.SubprocessError,
        TypeError,
        AttributeError,
    ):
        print(
            "请检查文件、网络、超时和服务响应。已提交的请求可能计费，请勿盲目重试。",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
