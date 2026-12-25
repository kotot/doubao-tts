# Seed Audio 1.5 接口速查

依据火山方舟 [模型教程](https://docs.volcengine.com/docs/ark/seed-audio-1-5?lang=zh) 和 [音频生成 API](https://docs.volcengine.com/docs/ark/generate-audio-api?lang=zh)。

同步请求 `POST https://ark.cn-beijing.volces.com/api/v3/contents/generations`，模型固定为 `doubao-seed-audio-1-5-261128`。默认超时 1200 秒，可用 `--timeout` 调整，超时不会重发。一次只执行一个任务。

| 命令 | content | 附加字段 |
| --- | --- | --- |
| synthesize | 一条 text，可选 reference_audio | audio_config |
| voiceover | 一条 text、reference_video，可选 reference_audio | 可在 include 加 video_url |
| dub | 仅 dubbing_video | dubbing_config.target_language，可选 dialogue_enhancement、custom_subtitle 或 glossaries |
| separate | 一条 text、一个 separate_audio | 无字幕、无语音调整 |

## 输入

- 提示词连同台词和表演说明总长不超过 10000 字符，超限会在本地报错。请求体上限 128 MB。
- WAV 或 MP3 参考音频每段 2–30 秒、至多 15 MB，最多 6 段含音色 ID。分轨输入为单条 2–360 秒音频，至多 90 MB。支持公网 HTTP(S) 或本地文件转 Base64。
- 视频为 MP4 或 MOV，4–360 秒，12–60 fps，宽高比 0.4–2.5，单边 300–6000 像素，共 172800–2086876 像素。公网 URL 至多 200 MB，TOS 至多 1 GB。视频和字幕不支持 Base64。脚本限制本地 SRT 至多 5 MB。
- 翻配源语言为中文或英文，目标语言可在 `dub --help` 查看。自定义字幕通过 `dubbing_config.custom_subtitle` 传入 `format=srt` 与 `url`，此模式不返回生成字幕和源字幕。

## 输出

- 音频默认 WAV 44100 Hz，也可用 `--format mp3|pcm|ogg_opus`。`--sample-rate` 支持 8000、16000、24000、32000、44100、48000，Opus 固定 48000。`--watermark` 在音频结尾添加节奏标识，默认关闭。
- 仅生成旁白时可用 `--speech-rate` 和 `--loudness-rate`（−50 到 100）、`--pitch-rate`（−12 到 12）。输出成片时不传语速，避免音画错位。
- 音轨取自 `content.audios[]`，成片取自 `content.video_url`。`--subtitles` 或 `--source-subtitles` 可选 `srt`、`jsonl`、`both`。SRT 为句级，JSONL 在生成场景为字级、翻配场景为句级。
- 产物地址有效期 24 小时，最多下载 100 次。脚本立即保存文件，下载不带 API 鉴权头，不跟随重定向。报告只含本地路径和结果状态，不保存签名链接。若下载失败，先核对已落盘文件和平台用量，重新生成可能再次计费。

## 术语和用量

自动翻译可重复传入 `--glossary '源词=译词'`，最多 20 对。每侧不超过 50 个字符且至多 5 个单词。两侧相同表示识别热词。不可与 `--srt` 同用。命令行仅在 `dub` 模式组装 `dubbing_config.glossaries`。

`direct` 和 `review` 均在本地执行。生成请求不会上送本地的导演计划、质检字段和原稿副本，仅将编排后的提示词放进 text。报告从服务的 `usage` 中选取 `duration_ms` 和 `final_duration_ms`，缺失时不自行推算。
