# 视频配音操作示例

在仓库目录设置 `SA=scripts/seed_audio.py`，或使用安装后脚本的绝对路径。以下命令均为预演，实际生成时去掉 `--dry-run`。

需要精调语气、镜头时间和角色分配时，先看 [导演脚本](direction.md)。只做本地提示词编排可以用 `direct`，无需密钥。

## 旁白与角色

`--text` 和 `--text-file` 将原文放到独立的台词段落。用 `--style` 描述语言、音色、节奏和停顿。需要对白或时间标记时，改用 `--prompt` 写完整说明。保留角色出场顺序和参考音频顺序。命令行可能留存历史，私密文稿优先使用文件。

```bash
python3 "$SA" synthesize --text-file narration.txt --style '普通话，像在带同事操作，动作之间稍停。' \
  --reference narrator.wav --subtitles both --out narrator-01 --dry-run

python3 "$SA" synthesize --reference host.wav --reference guest.mp3 \
  --prompt '只生成两人对话。甲用 @音频1 的音色轻声问：“到了吗？”乙用 @音频2 的音色笑着回答：“你看窗外。”' \
  --out dialogue-01 --dry-run
```

可用 `speaker://<ID>` 引用平台支持的音色，或 `file://<ID>` 引用已注册音色。只使用用户有权使用的素材。普通生成由模型演绎，需复核实际读法和时间。

## 根据画面配音

把视频当作画面参考，直接描述声音和台词。避免在提示词中写 `@视频`。时间标记用于引导表演。

```bash
python3 "$SA" voiceover --video tos://your-bucket/demo.mp4 \
  --prompt '干净的普通话解说，节奏轻快。[0.5s:3.0s] “先点右上角的分享。” [3.5s:6.0s] “再选择导出视频。”' \
  --with-video --subtitles srt --out demo-01 --dry-run
```

需要保留原说话人特征并翻译时使用下一节。不要默认声称新旁白保留了原声或做到了逐帧对齐。

## 翻译与指定字幕

```bash
python3 "$SA" dub --video tos://your-bucket/interview.mov --target en \
  --glossary '方舟=Ark' --enhance medium --with-video --subtitles srt --source-subtitles srt --out interview-en --dry-run

python3 "$SA" check-srt en.srt --duration 65.2
python3 "$SA" dub --video interview.mov --target en --srt en.srt \
  --tos-prefix tos://your-bucket/voiceover --with-video --out final-en --dry-run
```

目标语字幕必须已译好。检查 UTF-8、从 1 连续编号、时间递增、相邻不重叠、每句最多 15 秒、结束时间在视频内。模型直接使用这些时间窗，文字太长时需先精简并经用户认可。自带字幕模式沿用原文件，不生成第二份字幕。自动翻译的 `--enhance` 可选 `off/low/medium/high`，按人声被背景掩盖的程度选择。

本地视频或 SRT 仅在显式指定 `--tos-prefix` 后通过 [tosutil cp](https://docs.volcengine.com/docs/torch-object-storage/upload-object-scp?lang=zh) 上传。需预先配置 tosutil 和同账号、同项目内已授权的桶。使用随机对象名，计划路径记录在输出目录 `uploads.txt`。上传可能产生存储费用，任务结束不会删除对象，建议使用有生命周期规则的专用目录。预演不会验证远端权限或可达性。

## 分轨

```bash
python3 "$SA" separate --audio interview.wav --prompt '将人声单独输出，其余背景声合为一轨。' \
  --out tracks-01 --dry-run
```

每条音轨独立编号，类型可为 `speaker`、`sfx`、`bgm` 或 `composite`。按实际轨道数量和时长核对用量。

## 交付前检查

生成后先看 `result.json` 的 `quality`。独立 `review` 复核流程见 [质检与复听](quality.md)。

有 ffprobe 时，本地输入会自动检查时长、视频尺寸、宽高比和帧率，翻配还检查是否有音轨。没有时自行核对媒体规格。检查输出可用 `ffprobe -v error -show_entries stream=codec_type,duration -of json 文件路径`。对照首尾和关键镜头试听，保留未覆盖的原始文件。
