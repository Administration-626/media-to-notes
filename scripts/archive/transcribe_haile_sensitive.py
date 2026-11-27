#!/usr/bin/env python3
"""
转写 B站视频：【能量加油站-直播片段回放-海勒姐姐-关于高敏感】
模型：XingChenAGI/XingChenASR-V3.2-Ultra
"""

import os
import sys
import time
import json
import subprocess
import requests
from pathlib import Path

BVID = "BV1bgby6jE2G"
TITLE_SAFE = "能量加油站-直播片段回放-海勒姐姐-关于高敏感"
MODEL = "XingChenAGI/XingChenASR-V3.2-Ultra"
API_KEY = os.environ.get("ASR_API_KEY", "")
API_URL = "https://api.siliconflow.cn/v1/audio/transcriptions"
FFMPEG_BIN = "./scripts/ffmpeg"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": f"https://www.bilibili.com/video/{BVID}"
}

def format_timestamp(seconds: float) -> str:
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"

def slice_audio(input_file: Path, slice_dir: Path, segment_time: int = 900):
    slice_dir.mkdir(parents=True, exist_ok=True)
    existing_segments = sorted(list(slice_dir.glob("segment_*.mp3")))
    if existing_segments:
        print(f"切片目录中已存在 {len(existing_segments)} 个分段，复用现有分段")
        return existing_segments

    print(f"使用 ffmpeg 分割音频为 {segment_time} 秒的分段...")
    out_pattern = str(slice_dir / "segment_%03d.mp3")
    cmd = [
        FFMPEG_BIN, "-y",
        "-i", str(input_file),
        "-f", "segment",
        "-segment_time", str(segment_time),
        "-vn",
        "-acodec", "libmp3lame",
        "-b:a", "64k",
        out_pattern
    ]
    subprocess.run(cmd, check=True)
    segments = sorted(list(slice_dir.glob("segment_*.mp3")))
    print(f"音频分割完成，共生成 {len(segments)} 个分段")
    return segments

def transcribe_segments(segments, api_url, api_key, model, segment_time=900):
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {api_key}"})
    all_results = []

    for i, seg in enumerate(segments):
        size_mb = seg.stat().st_size / (1024 * 1024)
        print(f"[{i+1}/{len(segments)}] 转写 {seg.name} ({size_mb:.2f} MB)... ", end="", flush=True)
        t0 = time.time()
        max_retries = 3
        seg_data = None
        for attempt in range(max_retries):
            try:
                with open(seg, "rb") as f:
                    files = {"file": (seg.name, f)}
                    data = {"model": model, "response_format": "verbose_json"}
                    resp = session.post(api_url, files=files, data=data, timeout=300)
                if resp.status_code == 200:
                    seg_data = resp.json()
                    break
                else:
                    print(f"\n[HTTP {resp.status_code}] 错误响应: {resp.text}", file=sys.stderr)
                    time.sleep(5)
            except Exception as e:
                print(f"\n请求异常: {e}", file=sys.stderr)
                time.sleep(5)
        else:
            print(f"\n转写分段 {seg.name} 失败！", file=sys.stderr)
            sys.exit(1)

        cost = time.time() - t0
        text_len = len(seg_data.get("text", ""))
        print(f"完成！耗时 {cost:.1f} 秒，获得 {text_len} 字符")
        seg_data["segment_index"] = i
        seg_data["segment_offset"] = i * segment_time
        all_results.append(seg_data)

    return all_results

def main():
    raw_dir = Path("raw")
    raw_audio = raw_dir / f"{TITLE_SAFE}.m4s"
    if not raw_audio.exists():
        print(f"错误：音频文件不存在 {raw_audio}", file=sys.stderr)
        sys.exit(1)

    slice_dir = raw_dir / f"{TITLE_SAFE}_segments"
    transcripts_dir = Path("transcripts")
    transcripts_dir.mkdir(parents=True, exist_ok=True)

    segment_time = 900
    segments = slice_audio(raw_audio, slice_dir, segment_time=segment_time)

    print(f"\n开始使用 ASR 模型 {MODEL} 转写...")
    results = transcribe_segments(segments, API_URL, API_KEY, MODEL, segment_time=segment_time)

    # 1. 保存原始 JSON
    raw_json_file = transcripts_dir / f"{TITLE_SAFE}_raw.json"
    with open(raw_json_file, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n原始 JSON 保存至: {raw_json_file}")

    # 2. 纯文本转写稿
    extracted_txt = transcripts_dir / f"{TITLE_SAFE}_extracted.txt"
    full_paragraphs = []
    for r in results:
        t = r.get("text", "").strip()
        if t:
            full_paragraphs.append(t)
    full_text = "\n\n".join(full_paragraphs)
    extracted_txt.write_text(full_text, encoding="utf-8")
    print(f"纯文本稿保存至: {extracted_txt} ({len(full_text)} 字符)")

    # 3. 带时间戳的转写稿
    timestamped_txt = transcripts_dir / f"{TITLE_SAFE}_timestamped.txt"
    timestamped_lines = []
    for r in results:
        offset = r.get("segment_offset", 0)
        segs = r.get("segments", [])
        if segs:
            for s in segs:
                st = offset + s.get("start", 0)
                et = offset + s.get("end", 0)
                text = s.get("text", "").strip()
                if text:
                    timestamped_lines.append(f"[{format_timestamp(st)} - {format_timestamp(et)}] {text}")
        else:
            # fallback
            st = offset
            et = offset + r.get("duration", segment_time)
            text = r.get("text", "").strip()
            if text:
                timestamped_lines.append(f"[{format_timestamp(st)} - {format_timestamp(et)}] {text}")

    full_timestamped_text = "\n".join(timestamped_lines)
    timestamped_txt.write_text(full_timestamped_text, encoding="utf-8")
    print(f"时间戳稿保存至: {timestamped_txt}")
    print("\n处理流程全部结束！")

if __name__ == "__main__":
    main()
