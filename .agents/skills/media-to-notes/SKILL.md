---
name: media-to-notes
description: 音视频与字幕解析整理工作流（media-to-notes）。当用户需要从 B 站链接或本地音视频提取音频、处理字幕文件、使用硅基流动 ASR 进行语音识别、或者将音视频文字稿整理成结构化笔记时激活。关键词：音频解析、视频整理、字幕、B站、bilibili、语音识别、ASR、TeleSpeechASR、硅基流动、SiliconFlow、文字稿、笔记。
---

# media-to-notes — 音视频与字幕解析工作流

## 工作流概览

```
有字幕文件    →  路径 A：字幕提取 → scripts/extract_subtitles.py --output-dir transcripts
只有 B 站链接 →  路径 0：scripts/download_bilibili_audio.py → 路径 A 或路径 B
本地音视频/无字幕 → 路径 B：音视频切片与 ASR 转写 → scripts/audio_to_text.sh → transcripts/
                                                        ↓
                                           直接在 agent 会话里说「整理 xxx_extracted.txt」
                                                        ↓
                                            notes/<主题目录>/整理稿.md
```

---

## 路径 0：用户只提供 B 站链接

优先使用一键入口脚本（自动探测公开字幕；有可用字幕时走路径 A，否则自动下载转封装为 `.m4a` 并加载 `.env` 执行分段 ASR）：

```bash
scripts/bilibili_to_text.sh "https://www.bilibili.com/video/BVxxxxxxxxxxx/"
# 长视频需要提高并发或跳过时间轴时：
scripts/bilibili_to_text.sh --workers 3 --no-timestamp "https://www.bilibili.com/video/BVxxxxxxxxxxx/"
```

如需分步手动下载音频，也可以直接调用底层脚本（只使用 B 站公开页面接口，不保存 Cookie）：

```bash
python scripts/download_bilibili_audio.py \
  "https://www.bilibili.com/video/BVxxxxxxxxxxx/" \
  --output-dir raw --remux
```

不加 `--remux` 时默认下载为 `.m4s`（`audio_to_text.sh` 可直接读取）；如需手动转封装为 `.m4a`，可执行：

```bash
scripts/ffmpeg -y -i raw/视频名.m4s -vn -c:a copy raw/视频名.m4a
```

---

## 路径 A：B站AI字幕（快速路径）

**适用场景**：视频有B站自动字幕或上传者提供的字幕。

### Step 1：浏览器插件下载字幕
- 安装 Tampermonkey 脚本「B站字幕下载器」
- 打开视频，点击下载字幕，保存为 `.json` 或 `.srt` 文件

### Step 2：转换为纯文本
使用工作区脚本 `extract_subtitles.py`（建议加 `--output-dir transcripts` 避免散落到根目录）：
```bash
# 纯文本模式
python scripts/extract_subtitles.py raw/视频名.json --output-dir transcripts

# 保留时间戳模式（用于做时间轴笔记）
python scripts/extract_subtitles.py raw/视频名.json --timestamp --output-dir transcripts

# 批量处理 raw/ 目录
python scripts/extract_subtitles.py --dir raw --output-dir transcripts
```
输出：`transcripts/视频名_extracted.txt` 或 `transcripts/视频名_timestamped.txt`

### Step 3：在 agent 会话里原生整理
直接对 agent 说：
```
整理 transcripts/视频名_extracted.txt，输出结构化纪要到 notes/videos/
整理 transcripts/视频名_extracted.txt，直播闲聊模式
整理 transcripts/视频名_timestamped.txt，做细节版观看笔记
```
按视频归属存入对应子目录：`notes/courses/nju-gen-se/`、`notes/energy-station/` 或 `notes/videos/`。

> **核心逻辑**：Agent **必须直接使用文件读取工具读取长文本**，并利用自身的顶级大模型能力完成要点提取和排版。因为现代模型的长上下文能力足以应对几万字的文本，无需也**绝对禁止**额外写代码或调用外部 API。

---

## 路径 B：ASR 语音识别（无字幕或本地音视频）

**适用场景**：视频无字幕、字幕质量差，或需要直接解析本地录音、播客、课程音视频（`.mp4/.m4a/.m4s/.mp3/.wav/.flac/.aac/.ogg`）。

### Step 1：准备音频文件
- 使用路径 0 下载音频到 `raw/`，或直接把本地音视频文件放入 `raw/`（也可通过浏览器音频下载插件获取）
- 超过约 30 分钟或 50MB 的文件直接交给下方的 `audio_to_text.sh` 自动切片即可

### Step 2：ASR 转写

优先使用 `audio_to_text.sh`。它会按时长在临时目录切片，转写完成后自动清理切片，并自动回退调用工作区自带的 `scripts/ffmpeg`；超过约 30 分钟的音频不要直接作为单文件提交给 ASR。需要时间轴或加速长音频转写时可加 `--timestamp` 和 `--workers 2`：

```bash
set -a; source .env; set +a
scripts/audio_to_text.sh \
  --reencode \
  --segment-time 1200 \
  --workers 2 \
  --timestamp \
  --output-dir transcripts \
  --skip-existing \
  raw/视频名.m4a
```

短音频也可以直接调用：

```bash
# 单文件
python scripts/asr_transcribe.py \
  --input "视频音频.mp3" \
  --output "视频名_extracted.txt"

# 多段合并
python scripts/asr_transcribe.py \
  --input "segment_*.mp3" \
  --output "视频名_extracted.txt" \
  --merge
```

### Step 3：在 agent 会话里整理
同路径 A 的 Step 3。

---

## 废弃声明：scripts/archive/llm_summarize.py（禁止使用）

> **⚠️ 架构红线 (Architecture Rule)**：
> 过去版本中包含了 `llm_summarize.py` 脚本（现已归档至 `scripts/archive/llm_summarize.py`），用于调用外部小参数模型（如 7B/8B）进行文本总结。
> **现在严格禁止 Agent 运行该脚本或编写类似的 LLM API 包装器。**
> Agent 自身即为顶层大语言模型（Native Intelligence）。面对任何长文本提取、观点提炼、结构化纪要任务，Agent **必须直接读取文本并利用自身的上下文窗口进行原生处理**。将核心智能任务下放给外部低端模型 API 属于严重的“执行层短视（Execution Myopia）”。

---

## 环境变量汇总

| 变量 | 用途 | 默认值 |
|------|------|--------|
| `ASR_API_KEY` | ASR 转写 Key（必填）| — |
| `ASR_BASE_URL` | ASR 接口地址 | `https://api.siliconflow.cn/v1` |
| `ASR_MODEL` | ASR 模型 | `TeleAI/TeleSpeechASR` |

> API Key 在 [cloud.siliconflow.cn](https://cloud.siliconflow.cn) 申请。

---

## 选择路径的决策树

```
视频有B站字幕？
├── 是 → 字幕质量还可以？
│         ├── 是 → 路径 A
│         └── 否 → 路径 B
└── 否 → 路径 B

选摘要模式？
├── 讲课/访谈/播客   → general（默认）
├── 直播/多人连麦    → livestream
├── 想要细节全貌     → detail
└── 技术教程/操作录屏 → tech
```

---

## ASR 限制说明

- 单文件：时长 ≤ 1小时，大小 ≤ 50MB
- 超出大小或时长较长：必须先分割，再用 `audio_to_text.sh` 或 `asr_transcribe.py --merge` 合并
- `TeleSpeechASR`：普通话效果最佳
- 备选模型：`XingChenAGI/XingChenASR-V3.2-Ultra`（支持中英及多方言混说与 `verbose_json` 时间戳；`FunAudioLLM/SenseVoiceSmall` 亦可用）
- 免费 Rate Limit 具体数字：登录控制台 → 模型广场 → 对应 ASR 模型查看
- API Key 只从 `ASR_API_KEY` 环境变量读取，不写入脚本

---

## 同步到课程仓库（`software-engineering`）清单

当笔记属于 NJU《生成式软件工程》（`notes/courses/nju-gen-se/`）并需要同步至 `/home/tan/playground/software-engineering` 时，按以下固定契约执行：

1. **拷贝纯文本转写**：将 `transcripts/<视频名>_extracted.txt` 复制到 `software-engineering/references/第<X>节课-<主题>_转写.txt`。
2. **输出/更新单份正文**：写入 `software-engineering/docs/lessons/第<X>节课-<主题>.md`，把转写相对路径重写为 `<../../references/第<X>节课-<主题>_转写.txt>`（不可残留跨仓库 `../../../transcripts/` 路径或 `file://`），并补充 `同步日期` 与 `关联阅读`。
3. **更新索引与回链**：
   - 在 `software-engineering/README.md` 同步更新「知识体系」「阅读路线（路线一/路线二）」「课程笔记」「图表与参考资料」与 Mermaid 演进图；
   - 更新前一已收录课次的 `关联阅读` 顺序链接。
4. **术语表同步与去重**：将本讲新增核心术语追加至 `software-engineering/docs/glossary/专业词汇与术语表.md`（先检索避免与已有词条重复），并同步补充到 `software-engineering/docs/glossary/glossary.html`（含 `ipa` 与 7 个标准分类之一）。
5. **运行双校验门禁**：
   ```bash
   python3 /home/tan/playground/software-engineering/scripts/check_links.py
   python3 /home/tan/playground/software-engineering/scripts/check_glossary.py
   ```

---

## 文件命名规范

| 原始文件 | 提取纯文本 | 带时间戳 | 整理后输出 |
|---------|-----------|---------|---------|
| `视频名.json` | `视频名_extracted.txt` | `视频名_timestamped.txt` | `视频名_整理稿.md` |
| `视频名.mp3` | `视频名_extracted.txt` | — | `视频名_整理稿.md` |
