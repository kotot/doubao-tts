# OpenClaw 与网关

按顺序读取进程环境、`/root/.openclaw/.env`、`~/.openclaw/.env`。只解析白名单变量，可使用引号和 `export`，不会执行脚本或展开变量。用 `python3 scripts/seed_audio.py doctor` 查看配置来源、鉴权方式和配置是否存在。该检查不会联网验证密钥、额度或模型权限。

## 方舟直连

配置 `ARK_API_KEY` 即可。也支持专用的 `DOUBAO_SEED_AUDIO_API_KEY` 或 `SEEDAUDIO_ARK_API_KEY`。请使用方舟密钥，不要复用语音服务的密钥。脚本不会把 `MODEL_SPEECH_API_KEY`、`SEEDAUDIO_API_KEY` 或单独的 `DOUBAO_TTS_API_KEY` 当作方舟密钥。

## 自定义网关

```dotenv
DOUBAO_SEED_AUDIO_API_BASE_URL=https://gateway.example.com/ark
DOUBAO_SEED_AUDIO_PROXY_TOKEN=<由宿主注入的凭证>
```

同一来源中优先选择新专用配置，其次为旧网关配置，最后为方舟通用密钥。Base URL 与专用凭证需在同一来源、同一组内。代理 Token 只填写值，发送时自动加 `Authorization: Bearer`。新组也接受专用 API Key，Token 优先。不会将通用方舟 Key 自动转发到代理。

旧的 `DOUBAO_TTS_API_BASE_URL` 可搭配 `DOUBAO_TTS_PROXY_TOKEN`（Bearer）或 `DOUBAO_TTS_API_KEY`（仅旧网关的 `X-Api-Key` 模式）。同时指定时优先使用 Token。网关需支持同步方舟 JSON 协议、长超时和公网 HTTPS 产物链接。旧语音服务专用代理需先升级。

地址可填主机、路径前缀、以 `/api/v3` 结尾的地址或完整生成路径。示例最终请求 `https://gateway.example.com/ark/api/v3/contents/generations`。旧地址末端的 `/api/v3/text-to-speech` 会被替换。拒绝 URL 中的用户名、密码、查询串与片段。使用 HTTPS，明文 HTTP 仅适合可信的本地测试。不会在失败后切换服务或尝试其他凭证。
