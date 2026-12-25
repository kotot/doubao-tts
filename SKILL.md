---
name: doubao-seed-audio
description: 使用火山方舟 Doubao Seed Audio 1.5 给视频配音。适用于豆包文字转语音、文案旁白、按画面生成解说、多角色音色参考、中英文视频翻译配音、按目标语 SRT 翻配、字幕导出和音频分轨。也可离线检查字幕、预演请求、排查 OpenClaw 网关配置。用户提到旧名 doubao-tts 时也可使用。
---

# 豆包 Seed Audio 1.5 视频配音

使用本技能目录中的 `scripts/seed_audio.py`。以下 `$SA` 表示该脚本的绝对路径。使用 Python 3.9+，将文稿与输出放在用户的项目目录。仅调用 `doubao-seed-audio-1-5-261128`。

## 先选任务

| 用户手头的素材和目标 | 用法 |
| --- | --- |
| 只有文稿，需要旁白或对话 | `synthesize`，可加音色参考 |
| 已有画面，需要新写的解说或指定台词 | `voiceover --video …`，用文案和风格控制旁白。静音视频选此项 |
| 中英文视频带有原声，需保留说话人特征并换语言 | `dub --video … --target en`，自动翻译 |
| 同上，已提供最终版目标语字幕 | `dub` 加 `--srt …`，沿用原 SRT 文字与时间轴 |
| 需要拆出人声或背景轨 | `separate --audio …`，用 `--prompt` 指定分轨方案 |

成片交付给 `voiceover` 或 `dub` 加 `--with-video`。只交音轨时省略。需字幕时加 `--subtitles srt`，自动翻配可另加 `--source-subtitles srt`。分轨与外部 SRT 模式不请求字幕。

## 执行

1. 先看用户有无成稿、目标语言和交付格式。保留已经定稿的台词、数字和专有名词。画面参考需写出具体台词。用户委托创作时可先写稿，分镜或多人对白参见 [提示词与操作示例](references/usage.md)。
2. 明确素材可用于配音及音色参考。仅在用户授权的场景使用参考人声与存储位置。视频和 SRT 优先用已有 HTTP(S) 地址或已授权的 TOS URI。本地视频或字幕需要用户指定的 `--tos-prefix` 与已配置的 `tosutil`。不能擅自上传到公共图床或临时文件服务。
3. 用 `python3 "$SA" doctor` 查看脱敏配置。缺失时查看 [鉴权说明](references/gateway.md)，让宿主注入密钥，避免在聊天、参数或日志中暴露。仅预演或查字幕无需密钥。
4. 先用同一命令加 `--dry-run` 验证模式、参数、素材和待上传数量。实际生成移除该选项。使用新的输出目录，长视频按场景切分，避免请求超时后重复扣费。仅在用户要求生成时发送。
5. 查看 `result.json` 和实际文件。核对音轨、字幕、视频时长及首尾同步。能试听时检查人名、漏读和节奏。返回本地文件和未完成项，区分预演、下载成功和已试听。部分下载失败时保留已有产物，先查用量再决定是否重做。

```bash
python3 "$SA" synthesize --text-file narration.txt --style '平静、亲切，句间稍停。' --subtitles srt --out take-01 --dry-run
python3 "$SA" voiceover --video "$VIDEO_URL" --text-file narration.txt --with-video --subtitles srt --out take-02 --dry-run
python3 "$SA" dub --video "$VIDEO_URL" --target en --with-video --source-subtitles srt --subtitles srt --out take-03 --dry-run
```

[接口与限制](references/api.md) 列出输入规格、字幕行为及计费相关注意事项。
