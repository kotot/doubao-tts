# 调用参考

命令中的 `$TTS` 为脚本路径，所有相对输入输出均以当前工作目录为准。可用 `-t` 传短文、`-f` 读 UTF-8 文件、`-f -` 读标准输入。私密文稿避免出现在命令行参数中。以下调用加 `--dry-run` 可离线预演。

## 长文与字幕

```bash
python3 "$TTS" synth -f chapter.txt -o chapter.wav --voice 深夜播客 \
  --language zh --subtitles all --pronounce '长安/(chang2)(an1)' --speed 0.95
```

超过 10000 字符按段落、标点、空格依次尝试拆分，必要时硬切。可用 `--limit 3000` 降低单段上限。各段串行提交，同一角色共用会话 ID，默认每次运行重新生成。跨命令延续同一独白可指定同一 `--session-id` UUID，服务端有上下文时限。

`--subtitles srt|vtt|json|all` 生成同名的 .srt、.vtt 或 .words.json。JSON 保留服务返回的词及秒级起止时间、角色和段号。字幕按停顿与字数断行，和输入标点可能不同。多段偏移由实际 PCM 帧数计算，包含角色间停顿。时间戳支持情况见[语言表](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-language-support?lang=zh)。

## 多角色

准备 UTF-8 文本 `scene.txt`，每行一个角色，使用全角或半角冒号。不要把舞台提示当角色。

```text
旁白：火车刚出站，车厢里慢慢安静了。
旅客：下一站是哪里？
旁白：窗外闪过一块写着长安的路牌。
```

```bash
python3 "$TTS" synth --dialogue scene.txt --cast 旁白=擎苍 --cast 旅客=团子 \
  --direction '旅客=轻声询问，略带好奇' --gap-ms 250 --language zh \
  --subtitles all -o scene.wav
```

每个角色恰好配置一次。每行独立请求，角色切换或换行时可插入间隔，同一行内部切分不插入。每个角色独立保持上下文。音频按顺序拼接，不做重叠混音。

## 格式与流式

| 输出 | 行为 |
| --- | --- |
| .mp3 | 单段服务直接编码。多段在本地用带 libmp3lame 的 FFmpeg 编码。没有 FFmpeg 时改用 WAV |
| .wav / .pcm | 16 位小端单声道 PCM，WAV 由本地加封装。默认 24000 Hz |
| .ogg | 单段 Ogg Opus，48000 Hz |
| 压缩码率 | `--bit-rate 64000` 或 `160000`，8000 Hz MP3 仅 64000 |

没有系统 FFmpeg 但需要合并成 MP3 时，可用 `uv run --no-project --python 3.12 --with imageio-ffmpeg==0.6.0 python "$TTS" synth -f chapter.txt -o chapter.mp3`，依赖放在隔离环境。脚本优先使用 PATH 中的 ffmpeg。

默认 HTTP 逐行接收 JSONL。可选 `--low-latency` 偏向缩短首包等待。需要边收边消费时，`-o live.pcm --pipe` 同时输出原始 PCM 到 stdout，摘要改到 stderr。先连接播放器或二进制文件，不要直接打印到终端。管道已送出的音频无法在后续失败时撤销。

`--ws` 用 WebSocket 逐行发送已准备的文本，接收音频直到 CLOSED。该命令不提供麦克风对话或实时打断控制。此模式另需 Python 3.11+ 和 websockets 15–17，例如用 `uv run --no-project --python 3.12 --with 'websockets>=15,<18' python "$TTS" synth --ws -f lines.txt -o lines.wav`。运行环境缺包时优先用 HTTP，除非用户要求 WebSocket。

## 排查

- 401 检查语音 Key 来源。403 检查音色授权、模型和版本。429 检查额度与并发。保留请求 ID，避免暴露密钥或原稿。
- 命令未完成时，脚本不会发布临时音频。若已请求多段，前面几段也可能已经计费。检查错误段号，避免盲目重跑。
- 服务没有返回可用字幕时保留成品音频，返回警告和缺失段号。不按字数猜测时间轴。
