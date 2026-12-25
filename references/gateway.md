# OpenClaw 与代理网关

宿主可在启动进程时注入环境变量，也可以用 OpenClaw 的 UTF-8 `.env` 文件。下面三种配置任选一种。占位符仅示意变量用途，部署时由宿主注入真实值。将代理地址和代理凭证放在同一来源。

## 直连豆包语音

```dotenv
DOUBAO_TTS_API_KEY=<语音服务的3.0密钥>
```

未设置网关时，请求发送到 `https://voice.cn-beijing.volces.com`。若所有来源都没有专属配置，依次从各来源查找 `MODEL_SPEECH_API_KEY` 和 `SEEDAUDIO_API_KEY` 作为直连凭证。

## 通过代理

网关若要求 `Authorization: Bearer …`，只填 Token 本身，脚本会自动加 Bearer 前缀。

```dotenv
DOUBAO_TTS_API_BASE_URL=https://gateway.example.com/speech
DOUBAO_TTS_PROXY_TOKEN=<代理签发的临时Token>
```

网关若沿用豆包原生的 `X-Api-Key` 请求头，使用下面的配置。此时专属变量可以存放代理签发的不透明 Token，无需特定前缀。

```dotenv
DOUBAO_TTS_API_BASE_URL=https://gateway.example.com/speech
DOUBAO_TTS_API_KEY=<代理签发的临时Token>
```

两者同时配置时，仅发送 Bearer Token。不会再发 X-Api-Key，也不会用其他直连密钥重试。Bearer Token 不能单独用于官方直连。代理需支持豆包 TTS 3.0 的请求体、JSONL 响应或 WebSocket 事件。如需上游语音密钥，由网关管理。

## 地址与优先级

1. 进程环境。
2. `/root/.openclaw/.env`。
3. `~/.openclaw/.env`。两条路径相同时只读一次。

按顺序选择第一个包含非空 `DOUBAO_TTS_API_BASE_URL`、`DOUBAO_TTS_PROXY_TOKEN` 或 `DOUBAO_TTS_API_KEY` 的来源。配置按组选择，避免低优先级文件改变密钥的发送目标。比如进程已设置专属 Key，文件里的网关地址不会拼到这把 Key 上。反过来，只注入网关地址而不注入凭证时，实际合成会在联网前停止。

只识别上文五个变量，支持单引号、双引号、可选的 `export` 和注释。不执行 Shell 命令或变量替换，不写回配置，不导入其他变量，也不读取工作目录里的 .env。更新凭证后重新运行命令即可。

地址应使用可信网关的 HTTPS 根地址或前缀，不包含账号、密码、查询参数或片段。HTTP 仅建议用于本机测试，会明文传输凭证和文稿。支持端口及路径前缀，结尾已有 `/api/v3` 或 `/api/v3/text-to-speech` 时自动补全剩余路径。以示例地址为例，最终请求如下。

- HTTP 合成使用 `https://gateway.example.com/speech/api/v3/text-to-speech/{voice_id}/streaming`。
- WebSocket 使用 `wss://gateway.example.com/speech/api/v3/text-to-speech/{voice_id}/streaming-input`。配置 http 地址时对应 ws。

## 离线检查

```bash
python3 "$TTS" doctor
python3 "$TTS" synth -t '检查路由' -o preview.wav --dry-run
```

`config_source` 表示配置来自 environment、openclaw-root、openclaw-home 或 none。`key_source` 仅显示变量名，空值表示还没有可用凭证。`endpoint` 区分 official 和 custom，`auth_header` 标明请求头方式。诊断不输出密钥或完整地址，也不验证网关在线状态。401 先核对代理要求的请求头，404 核对路径前缀，3xx 请直接使用最终地址。
