---
name: doubao-seed-audio
description: 用火山方舟 Doubao Seed Audio 1.5 为视频配音。支持只优化声音提示词、将分镜整理成逐句导演脚本、指定重音气口与多角色音色、文案转语音、参考视频解说、中英文视频翻译或按 SRT 翻配、音频分轨、字幕对稿、音画时长检查和 A/B 试音复听。也适用于豆包配音像念稿、抢词、音色漂移、只检查现有成片或旧名 doubao-tts 的请求。
---

# 豆包 Seed Audio 1.5 视频配音

使用本目录 `scripts/seed_audio.py`，以下 `$SA` 是它的绝对路径。Python 3.9+，输入和交付文件放在用户的项目目录。唯一生成模型为 `doubao-seed-audio-1-5-261128`。本技能内置工作流，无需安装其他 Skill。

## 先判断用户要交付什么

| 需求 | 入口 |
| --- | --- |
| 只改提示词、导演读法、排演台词 | 阅读 [配音导演](references/direction.md)，用 `direct` 编排，交稿即止 |
| 只检查已有音轨、字幕、成片或比较试音 | 阅读 [质检与复听](references/quality.md)，执行 `review`，按可用能力复听 |
| 只有文稿，需要旁白或对话 | `synthesize`，可加音色参考 |
| 参考画面生成新解说，含静音视频 | `voiceover --video …`，写出具体台词 |
| 带中英文原声的视频翻译配音 | `dub --video … --target en`。品牌、人名可用 `--glossary 源词=译词` |
| 已有目标语定稿字幕，按原声视频翻配 | `dub` 加 `--srt …`，沿用字幕原文和时间轴，不带术语表 |
| 拆出人声或背景轨 | `separate --audio …`，用 `--prompt` 指定分轨方案 |

只做编排、预演或本地检查时不上传、不生成、不要求凭证。`direct` 输出含台词，`--dry-run` 隐藏文稿和素材。两者不要混用。

## 生成前导演

- 对 `synthesize` 和 `voiceover` 先读 [配音导演](references/direction.md)。保留定稿中的每个字和说话人。按用户授权区分写稿和改读法。把镜头动作转为重音、停连与入句点，把导演说明放在台词外。避免为了填时长加词或改语速。
- 单人用 `--text-file` 配合 `--style` 或 `--preset`。多人、分镜或局部调整用 [逐句 JSON 样例](examples/scene.json) 配合 `--script`。用 `direct` 查看完整提示词和时间风险。生成沿用相同素材顺序、文稿、风格与时间窗。用户要求直接使用完整提示词时传 `--prompt`，不再套模板。
- `dub` 不传提示词或参考音色。`--with-video` 用于交付成片。需要自动对稿时加 `--subtitles srt`，自动翻译可另取 `--source-subtitles srt`。自定义字幕与分轨模式不请求字幕。

## 执行与验收

1. 只使用已授权的素材和存储位置。已有素材 URL 或 TOS URI 可直接使用，本地视频和 SRT 需指定 `--tos-prefix` 与已配置的 tosutil。参见 [操作示例](references/usage.md) 和 [接口限制](references/api.md)。
2. 生成前用 `python3 "$SA" doctor` 看脱敏配置。[网关说明](references/gateway.md) 介绍 OpenClaw 注入方式，不把密钥写进聊天、命令行或报告。
3. 同一命令先加 `--dry-run`，检查 `plan.warnings`、素材角色和待上传数量。仅在用户要求生成时移除该选项，使用新输出目录。长视频按场景切分。超时或部分下载失败应先查已有文件和用量。
4. 读取 `result.json` 的 `files`、`missing`、`quality` 和可用的 `usage`。按 [质检与复听](references/quality.md) 核对台词、音轨和时间点。自动对稿只比较字幕与文案。清楚说明实际听过的片段与待复听项目。交付已有文件和具体问题，避免自动重跑。

```bash
python3 "$SA" direct --text-file narration.txt --preset explainer --for-video
python3 "$SA" voiceover --video "$VIDEO_URL" --text-file narration.txt --preset explainer --with-video --subtitles srt --out take-01 --dry-run
python3 "$SA" review take-01/01-audio.wav --srt take-01/subtitles.srt --text-file narration.txt
```
