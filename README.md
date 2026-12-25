# doubao-seed-audio

用火山方舟 **Seed Audio 1.5** 做视频配音的 Agent Skill。支持 Codex、OpenClaw，也可以直接运行 Python 脚本。

| 你想做什么 | 命令 | 可交付文件 |
| --- | --- | --- |
| 把文案读成旁白，或给角色指定不同音色 | `synthesize` | 音轨、字幕 |
| 根据画面节奏生成新旁白 | `voiceover` | 音轨、配音视频、字幕 |
| 翻译原视频对话，或按目标语 SRT 配音 | `dub` | 音轨、配音视频，自动翻译可返回双语字幕 |
| 拆出人声和背景声 | `separate` | 多条独立音轨 |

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

## 先试一条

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
