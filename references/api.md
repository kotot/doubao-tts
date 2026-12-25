# 接口与来源

2026-12-24 对照火山引擎公开资料。遇到新音色、新语言或字段变动时，以对应接口的最新文档为准。

- [HTTP 单向流式](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh) 使用 `POST /api/v3/text-to-speech/{voice_id}/streaming`。直连请求头是 `X-Api-Key` 和客户端生成的 `X-Request-Id`。正文使用 `doubao-seed-tts-3.0`，输出参数放在 `output_format`，音色表现放在 `voice_settings`。接口返回换行分隔的 JSON 事件。代理地址和鉴权规则见 [网关配置](gateway.md)。
- [WebSocket](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-websocket?lang=zh) 路径结尾为 `streaming-input`。先发 init，收到 ready 后发送 text 和 close。FLUSHED 只表示批次结束，CLOSED 才表示整个会话完成。
- [3.0 音色与试听](https://docs.volcengine.com/docs/doubao-voice/voice-list-3-0-1?lang=zh) 是本地 voices.tsv 中名称与 ID 的依据。它是精选快照，未查询账号权限。
- [语种与字幕](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-language-support?lang=zh) 和 [情感标签](https://docs.volcengine.com/docs/doubao-voice/audio-emotion-tag-inline-best-practices?lang=zh) 用于核对输入。
- 参考 [seedaudio-cli](https://github.com/zjandrew/seedaudio-cli/tree/a90dbdf8484b0864b97da22f049dbc077761b80a) 的音色检索、读稿、词典和分角色配音思路。本技能独立实现请求与文件处理，不读取其配置文件，不调用 Seed-Audio。
