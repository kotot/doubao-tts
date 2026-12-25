# doubao-tts

基于火山引擎 **Seed TTS 3.0** 的文字转语音 Skill。可以在 Codex 中用自然语言发起配音，也可以直接运行 Python 命令行。支持长文分段、分角色配音、发音词典、字词时间戳与 OpenClaw 网关。

## 安装与离线试用

普通 HTTP 合成只需要 Python 3.9 或更高版本。使用有仓库访问权的 GitHub 账号，将仓库克隆到 Codex 技能目录。若已有同名目录，先确认要使用的版本。

```bash
git clone https://github.com/kotot/doubao-tts.git ~/.codex/skills/doubao-tts
TTS="$HOME/.codex/skills/doubao-tts/scripts/tts.py"
python3 "$TTS" doctor
python3 "$TTS" voices 有声阅读
python3 "$TTS" synth -t '列车即将到站。' --voice 云舟 --language zh -o arrival.mp3 --dry-run
```

以上三个脚本命令不联网。预演只显示合成计划，不生成音频。内置 33 种音色供检索，也可传入账号有权使用的 3.0 音色 ID。

## 配置凭证

直连时将 [豆包语音控制台](https://console.volcengine.com/speech/new/setting/apikeys) 的语音密钥注入进程环境变量 `DOUBAO_TTS_API_KEY`。使用 OpenClaw 时也可以在宿主的 `~/.openclaw/.env` 中配置。不要把密钥放进仓库或对话。

| 接入方式 | 同一来源需要提供的变量 |
| --- | --- |
| 豆包语音直连 | `DOUBAO_TTS_API_KEY` |
| 网关使用 X-Api-Key | `DOUBAO_TTS_API_BASE_URL` 和 `DOUBAO_TTS_API_KEY` |
| 网关使用 Bearer | `DOUBAO_TTS_API_BASE_URL` 和 `DOUBAO_TTS_PROXY_TOKEN` |

详见 [OpenClaw 和代理配置](references/gateway.md)。实际合成会将文稿发送到指定网关或火山引擎，可能产生费用。

## 生成语音

在 Codex 新会话中可以这样使用。

> $doubao-tts 用深夜播客音色朗读这篇文章，语速 0.95 倍，保留原文，导出 WAV 和 SRT 字幕。

也可以在当前目录准备一份 UTF-8 编码的 `article.txt`，运行以下命令。

```bash
python3 "$TTS" synth -f article.txt --voice 深夜播客 --language zh \
  --speed 0.95 --subtitles srt -o article.wav
```

单段 MP3、WAV 和 PCM 无需额外依赖。多段 MP3 需要 FFmpeg，WebSocket 模式需要 Python 3.11+ 和 websockets 15–17。输出文件已经存在时脚本会停止，请使用新文件名。

## 文档和测试

- [Skill 入口](SKILL.md) · [语气、发音和方言](references/direction.md) · [多角色、字幕和流式输出](references/usage.md)
- [官方 API 资料和参考项目](references/api.md)
- 在仓库根目录运行 `python3 -B tests/test_gateway.py`，使用临时配置离线验证网关和密钥选择逻辑。
