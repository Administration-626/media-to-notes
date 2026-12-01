# media-to-notes — 音视频与字幕解析工作流

> 原仓库名 `Bilibili-AI-Subtitles-Processed`。除了提取 B 站 AI 字幕外，现在同样支持从 B 站链接或本地音视频文件（`.mp4/.m4a/.m4s/.mp3/.wav/.flac/.aac/.ogg`）直接切分音频、调用 ASR 转写并沉淀为结构化笔记。

## 目录结构

```
.
├── raw/                                原始音频、视频与字幕缓存（已加入 .gitignore）
│   └── qian-jing/                      钱婧老师语料音频（.m4a）与公开元数据
├── transcripts/                        提取与转写文本缓存（已加入 .gitignore）
│   └── qian-jing/reviewed/             钱婧语料文本初校副本
├── notes/                              整理后的结构化笔记（按主题归档）
│   ├── courses/nju-gen-se/             NJU《生成式软件工程》课程整理稿
│   ├── energy-station/                 能量加油站录播与片段整理稿
│   └── videos/                         单集/合集视频笔记
├── scripts/                            通用音视频与字幕处理工具链
│   ├── download_bilibili_audio.py      从公开 B 站接口下载单个视频音频流（可选 --remux 转封装为 .m4a）
│   ├── bilibili_to_text.sh             B 站链接一键转文本（优先提取公开字幕，否则下载转封装并分段 ASR）
│   ├── extract_subtitles.py            字幕提取与去重分段（支持 .json/.srt/.txt）
│   ├── audio_to_text.sh                通用音视频分段转写（调用 ffmpeg 与 asr_transcribe.py）
│   ├── asr_transcribe.py               语音转文字（支持 --timestamp / --workers / --merge）
│   └── archive/                        已归档的历史一次性脚本与 V4 离线摘要器（不再作主流程入口）
├── projects/                           与通用工作流解耦的专题工程
│   └── qian-jing/                      钱婧老师 skill 制作档案（审核清单、校订脚本、过程记录）
├── .agents/skills/
│   └── media-to-notes/                 音视频/字幕整理工作流 Agent Skill
├── requirements.txt                    Python 依赖
└── .env.example                        环境变量模板
```

---

## 环境与依赖准备

### 1. 基础环境与系统工具
- **Python 3.9+**：运行下载、字幕提取与转写脚本。
- **FFmpeg**：用于音视频转封装与切片。`audio_to_text.sh` 优先调用系统 `ffmpeg`，系统未安装时会自动回退到本地 `scripts/ffmpeg`（该二进制体积较大，已加入 `.gitignore` 不纳入版本跟踪；全新环境请自行安装系统 `ffmpeg` 或放置静态二进制至 `scripts/ffmpeg`）。

### 2. Python 依赖
```bash
pip install -r requirements.txt
```

### 3. API 与环境变量配置
注册 [SiliconFlow (硅基流动)](https://cloud.siliconflow.cn) 获取 API Key：
```bash
cp .env.example .env
set -a; source .env; set +a
```

---

## 路径 0：从 B 站链接一键获取文本或音频流

```bash
# 一键流程：优先提取公开字幕；无可用字幕时自动下载转封装为 .m4a 并调用 .env 中的 ASR 分段转写
scripts/bilibili_to_text.sh "https://www.bilibili.com/video/BVxxxxxxxxxxx/"

# 如需仅下载音频流（默认 .m4s；加 --remux 转封装为 .m4a 并清理中间 .m4s）
python3 scripts/download_bilibili_audio.py \
  "https://www.bilibili.com/video/BVxxxxxxxxxxx/" \
  --output-dir raw --remux
```

脚本只使用 B 站公开页面接口，不保存 Cookie。

---

## 路径 A：有字幕文件（快速提取）

1. 将 `.json` / `.srt` / `.txt` 字幕放入 `raw/`。
2. 提取纯文本或带时间戳文本到 `transcripts/`：
```bash
# 纯文本（自动去重 + 按时间间隔分段）
python3 scripts/extract_subtitles.py raw/视频名.json --output-dir transcripts

# 保留时间戳（用于做时间轴细节笔记）
python3 scripts/extract_subtitles.py raw/视频名.json --timestamp --output-dir transcripts

# 批量处理 raw/ 目录
python3 scripts/extract_subtitles.py --dir raw/ --output-dir transcripts
```
3. 在 Agent 会话中直接读取整理（无需调用外部总结脚本）：
```text
整理 transcripts/视频名_extracted.txt，输出结构化纪要到 notes/videos/
整理 transcripts/视频名_timestamped.txt，做细节版观看笔记，输出到 notes/videos/
```

---

## 路径 B：音视频直接解析（ASR 语音转文字）

适用于无字幕、字幕质量差，或任意本地录音/播客/课程音视频文件（支持 `.mp4/.m4a/.m4s/.mp3/.wav/.flac/.aac/.ogg`）。

优先使用 `scripts/audio_to_text.sh`（会在临时目录自动切片，转写结束或中断时自动清理临时切片）：
```bash
set -a; source .env; set +a
scripts/audio_to_text.sh \
  --reencode \
  --segment-time 1200 \
  --workers 2 \
  --timestamp \
  --output-dir transcripts \
  --skip-existing \
  raw/音频或视频.m4a
```

短音频（≤ 50MB 且时长 ≤ 1 小时）也可直接调用 `asr_transcribe.py`：
```bash
python3 scripts/asr_transcribe.py \
  --input raw/音频.mp3 \
  --output transcripts/音频_extracted.txt \
  --timestamp
```

转写完成后，同样直接在 Agent 会话里读取 `transcripts/音频_extracted.txt` 进行整理，并存入 `notes/` 对应主题子目录。

---

## 专题工程 (`projects/`)

### 钱婧专题 (`projects/qian-jing/`)
保存了审核清单、过程记录与校验脚本，生成和核验 `transcripts/qian-jing/reviewed/`（详见 [projects/qian-jing/README.md](projects/qian-jing/README.md)）：
```bash
python3 projects/qian-jing/scripts/review_qian_jing_transcripts.py --self-test
python3 projects/qian-jing/scripts/review_qian_jing_transcripts.py --check
```

---

## 归档工具 (`scripts/archive/`)

一次性历史脚本及早期的外部小模型批处理摘要器（`llm_summarize.py` + `llm_pipeline/`）已统一归档至 `scripts/archive/`（详见 [scripts/archive/README.md](scripts/archive/README.md)）。
按照 `.agents/skills/media-to-notes/SKILL.md` 规范，**Agent 会话内严禁调用外部小模型总结脚本**，应直接使用原生上下文读取 `transcripts/` 整理笔记。

---

## 环境变量汇总

| 变量 | 用途 | 默认值 |
|---|---|---|
| `ASR_API_KEY` | ASR 转写 Key（必填） | — |
| `ASR_BASE_URL` | ASR 接口地址 | `https://api.siliconflow.cn/v1` |
| `ASR_MODEL` | ASR 模型（如 `TeleAI/TeleSpeechASR`、`XingChenAGI/XingChenASR-V3.2-Ultra`） | `TeleAI/TeleSpeechASR` |
| `LLM_API_KEY` | [归档] 离线摘要 Key | — |
| `LLM_BASE_URL` | [归档] LLM 接口地址 | `https://api.siliconflow.cn/v1` |
| `LLM_MODEL` | [归档] LLM 模型 | `Qwen/Qwen3-8B` |
