# doubao-seed-audio

用火山方舟 **Seed Audio 1.5** 做视频配音的 Agent Skill。支持 Codex、OpenClaw，也可以直接运行 Python 脚本。

| 你想做什么 | 命令 | 可交付文件 |
| --- | --- | --- |
| 优化提示词，安排重音、换气和时间窗 | `direct` | 离线导演提示词和估读计划 |
| 把文案读成旁白，或给角色指定不同音色 | `synthesize` | 音轨、字幕 |
| 根据画面节奏生成新旁白 | `voiceover` | 音轨、配音视频、字幕 |
| 翻译原视频对话，或按目标语 SRT 配音 | `dub` | 音轨、配音视频，自动翻译可返回双语字幕 |
| 拆出人声和背景声 | `separate` | 多条独立音轨 |
| 检查已生成的音轨、字幕和成片 | `review` | 离线技术检查与待复听位置 |

## 先试一段双人对白

在仓库根目录执行，无需密钥。下面的命令将[示例分镜](examples/scene.json)编排成一段 6 秒的配音提示词，输出原台词和估读计划。

```bash
python3 scripts/seed_audio.py direct --script examples/scene.json --for-video --duration 6
```

需要给实际视频配音时，将同一份脚本交给 `voiceover --script examples/scene.json`，加上 `--video` 指定视频。也可以直接把任务交给 Agent。

> 只调整第 2 句的读法。保留所有字词，前半句压低声音，停一下再笑着说出后半句。先给我提示词，暂不生成。

- [提示词与导演脚本](references/direction.md) 介绍五种风格、角色绑定、估读和试音对比。
- [质检与复听](references/quality.md) 介绍 `review` 和生成后自动写入 `result.json` 的质检结果。字幕比对不做语音识别，听感仍需复听。
- 自动翻译支持 `--glossary '方舟=Ark'`。服务返回用量时，报告保留原始计费时长和后处理时长。

## 安装

Python 3.9+，基础功能只用标准库。选择自己的宿主执行一条命令。

```bash
# Codex
git clone https://github.com/kotot/doubao-seed-audio.git ~/.codex/skills/doubao-seed-audio
# OpenClaw 默认工作区
git clone https://github.com/kotot/doubao-seed-audio.git ~/.openclaw/workspace/skills/doubao-seed-audio
```

在宿主环境或 `~/.openclaw/.env` 设置 `ARK_API_KEY`。使用代理时参见 [网关配置](references/gateway.md)。重新加载技能后可直接说：

> 用 $doubao-seed-audio 给这条产品演示视频配音。逐字朗读我给的稿子，语气像同事讲解，导出成片、独立 WAV 和 SRT。

## 生成预演

在仓库根目录执行。预演不需要密钥，不上传、不调用模型。确认后去掉 `--dry-run` 才会提交计费请求。

```bash
python3 scripts/seed_audio.py doctor
python3 scripts/seed_audio.py synthesize \
  --text '推开窗，海上的第一束光正好落在船头。' \
  --style '纪录片旁白，低声自然，逗号处留一拍。' \
  --subtitles srt --out take-01 --dry-run
```

已有视频可用服务可访问的 URL 或已授权的 TOS URI。将示例路径换成你的素材。

```bash
python3 scripts/seed_audio.py voiceover --video tos://your-bucket/film.mp4 \
  --text-file narration.txt --with-video --subtitles srt --out take-02 --dry-run
```

输出目录需为新路径。默认输出 WAV，附 `result.json` 文件清单。视频需显式加 `--with-video`。本地 WAV/MP3 可随请求发送，本地视频和 SRT 需指定 TOS 上传位置。详见 [操作示例](references/usage.md) 和 [接口限制](references/api.md)。

## 从 doubao-tts 迁移

仓库和 Skill 均已更名。只调用 `doubao-seed-audio-1-5-261128`，旧 TTS 3.0 的音色表、流式接口和 `scripts/tts.py` 已移除。旧语音服务密钥不能用于方舟直连。原代理变量仍可读取，网关需支持方舟的 `/api/v3/contents/generations`。已有克隆可更新 Git 远端、拉取 main 并将安装目录改为 `doubao-seed-audio`，避免重复安装。

[模型教程](https://docs.volcengine.com/docs/ark/seed-audio-1-5?lang=zh) · [官方 API](https://docs.volcengine.com/docs/ark/generate-audio-api?lang=zh) · [技能说明](SKILL.md)

运行离线测试用 `python3 -B -m unittest discover -s tests`。

## 设计参考

提示词编排参考[方舟的 seed-audio-1-5-pe](https://docs.volcengine.com/docs/ark/seed-audio-1-5?lang=zh)，表演与复听流程参考 [film-voice-acting](https://github.com/sonnyproto/film-director-skills/tree/main/film-voice-acting)。接口校验和结果处理参考 [arkcli-gen](https://github.com/volcengine/ark-cli/blob/main/skills/arkcli-gen/references/audio.md)、[pi-model-audio](https://github.com/hao3039032/pi-model-audio/tree/main/skills/audiogen) 和 [seedaudio-cli](https://github.com/zjandrew/seedaudio-cli/tree/main/skills/seedaudio)。这些项目均无需另行安装。
