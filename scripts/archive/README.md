# 归档脚本说明

本目录存放已完成任务的一次性脚本、已废弃工作流或早期工具，仅作历史参数追溯与离线兜底保留，不再作为 `media-to-notes` 主工作流入口：

| 原脚本 | 历史用途 | 现行替代方案 |
|---|---|---|
| `get_text.py` | 早期调用 Google SpeechRecognition 测试本地 wav 转写 | `scripts/asr_transcribe.py` / `scripts/audio_to_text.sh` |
| `transcribe_bili_video.py` | NJU 07 讲 (`BV1JGap6LE74`) 单视频硬编码下载与转写 | `scripts/download_bilibili_audio.py` + `scripts/audio_to_text.sh` |
| `transcribe_energy_station_0704.py` | 能量加油站 2026-07-04 场 (`BV1VJMP6sEcK`) 并发带时间戳转写 | `scripts/audio_to_text.sh --timestamp --workers 2` |
| `transcribe_energy_station_full.py` | 能量加油站 2026-09-19 场 (`BV13ze86ZEPX`) 并发带时间戳转写 | `scripts/audio_to_text.sh --timestamp --workers 2` |
| `transcribe_haile_sensitive.py` | 海勒姐姐高敏感片段 (`BV1bgby6jE2G`) 带时间戳转写 | `scripts/audio_to_text.sh --timestamp` |
| `llm_summarize.py` + `llm_pipeline/` | V4 异步树状外部小模型摘要器（`SKILL.md` 已禁止 Agent 调用） | Agent 原生上下文直接读取 `transcripts/` 整理；仅离线无人值守批处理时可手工调用 `python3 scripts/archive/llm_summarize.py` |
