#!/usr/bin/env python3
"""
转写 B站视频：【能量加油站录播 2026年07月04日19点01分(*来！看看拧巴怎么整？)】
模型：XingChenAGI/XingChenASR-V3.2-Ultra
时长：14666秒 (约4小时04分)
"""

import os
import sys
import time
import json
import subprocess
import requests
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

BVID = "BV1VJMP6sEcK"
CID = 39655377505
TITLE_SAFE = "能量加油站录播_20260704_来看看拧巴怎么整"
ORIGINAL_TITLE = "能量加油站录播 2026年07月04日19点01分(*来！看看拧巴怎么整？)"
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

def get_audio_url(bvid: str, cid: int) -> str:
    play_url = "https://api.bilibili.com/x/player/playurl"
    params = {"bvid": bvid, "cid": cid, "fnval": "16"}
    pr = requests.get(play_url, params=params, headers=HEADERS, timeout=15)
    pr.raise_for_status()
    dash = pr.json()["data"].get("dash", {})
    audio_streams = dash.get("audio", [])
    if not audio_streams:
        raise RuntimeError("未找到音频流")
    target = None
    for a in audio_streams:
        if a.get("id") == 30280:
            target = a
            break
    if not target:
        target = audio_streams[-1]
    url = target.get("baseUrl") or target.get("base_url")
    return url

def download_audio(url: str, target_file: Path):
    if target_file.exists() and target_file.stat().st_size > 50 * 1024 * 1024:
        print(f"音频文件已存在: {target_file} ({target_file.stat().st_size / 1024 / 1024:.2f} MB)，跳过下载")
        return
    print(f"开始下载音频流至: {target_file}")
    with requests.get(url, headers=HEADERS, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        total_len = int(resp.headers.get("content-length", 0))
        downloaded = 0
        with open(target_file, "wb") as f:
            for chunk in resp.iter_content(chunk_size=2 * 1024 * 1024):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total_len > 0:
                        pct = downloaded / total_len * 100
                        print(f"\r下载进度: {downloaded / 1024 / 1024:.2f}/{total_len / 1024 / 1024:.2f} MB ({pct:.1f}%)", end="", flush=True)
    print(f"\n音频下载完成: {target_file.stat().st_size / 1024 / 1024:.2f} MB")

def slice_audio(input_file: Path, slice_dir: Path, segment_time: int = 1200):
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

def transcribe_one_segment(seg: Path, idx: int, total: int, segment_time: int, api_url: str, api_key: str, model: str):
    cache_file = seg.with_suffix(".json")
    if cache_file.exists() and cache_file.stat().st_size > 10:
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                seg_data = json.load(f)
            seg_data["segment_index"] = idx
            seg_data["segment_offset"] = idx * segment_time
            print(f"[{idx+1}/{total}] 复用已转写缓存: {cache_file.name}", flush=True)
            return idx, seg_data
        except Exception:
            pass

    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {api_key}"})
    size_mb = seg.stat().st_size / (1024 * 1024)
    print(f"[{idx+1}/{total}] 提交分段 {seg.name} ({size_mb:.2f} MB)...", flush=True)
    t0 = time.time()
    max_retries = 5
    seg_data = None
    for attempt in range(max_retries):
        try:
            with open(seg, "rb") as f:
                files = {"file": (seg.name, f)}
                data = {"model": model, "response_format": "verbose_json"}
                resp = session.post(api_url, files=files, data=data, timeout=300)
            if resp.status_code == 200:
                seg_data = resp.json()
                with open(cache_file, "w", encoding="utf-8") as f:
                    json.dump(seg_data, f, ensure_ascii=False, indent=2)
                break
            else:
                print(f"\n[HTTP {resp.status_code}] 分段 {seg.name} 错误响应: {resp.text}", file=sys.stderr)
                time.sleep(5 + attempt * 3)
        except Exception as e:
            print(f"\n分段 {seg.name} 请求异常: {e}", file=sys.stderr)
            time.sleep(5 + attempt * 3)
    else:
        raise RuntimeError(f"转写分段 {seg.name} 失败！")

    cost = time.time() - t0
    text_len = len(seg_data.get("text", ""))
    print(f"[{idx+1}/{total}] 分段 {seg.name} 完成！耗时 {cost:.1f} 秒，获得 {text_len} 字符", flush=True)
    seg_data["segment_index"] = idx
    seg_data["segment_offset"] = idx * segment_time
    return idx, seg_data

def transcribe_all_concurrent(segments, api_url, api_key, model, segment_time=1200, max_workers=2):
    results_map = {}
    print(f"启动并发转写 (并发数: {max_workers})...")
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(transcribe_one_segment, seg, i, len(segments), segment_time, api_url, api_key, model): i
            for i, seg in enumerate(segments)
        }
        for f in as_completed(futures):
            idx, seg_data = f.result()
            results_map[idx] = seg_data

    sorted_results = [results_map[i] for i in range(len(segments))]
    return sorted_results

def main():
    raw_dir = Path("raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_audio = raw_dir / f"{TITLE_SAFE}.m4s"

    slice_dir = raw_dir / f"{TITLE_SAFE}_segments"
    transcripts_dir = Path("transcripts")
    transcripts_dir.mkdir(parents=True, exist_ok=True)

    print(f"=== 开始处理视频 ===")
    print(f"标题: {ORIGINAL_TITLE}")
    print(f"BVID: {BVID} (CID: {CID})")

    # 1. 下载音频
    audio_url = get_audio_url(BVID, CID)
    download_audio(audio_url, raw_audio)

    # 2. 分割切片 (每段20分钟=1200秒)
    segment_time = 1200
    segments = slice_audio(raw_audio, slice_dir, segment_time=segment_time)

    # 3. 并发转写
    results = transcribe_all_concurrent(
        segments, API_URL, API_KEY, MODEL,
        segment_time=segment_time, max_workers=2
    )

    # 4. 保存原始 JSON
    raw_json_file = transcripts_dir / f"{TITLE_SAFE}_raw.json"
    with open(raw_json_file, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n原始 JSON 保存至: {raw_json_file}")

    # 5. 纯文本转写稿
    extracted_txt = transcripts_dir / f"{TITLE_SAFE}_extracted.txt"
    full_paragraphs = []
    for r in results:
        t = r.get("text", "").strip()
        if t:
            full_paragraphs.append(t)
    full_text = "\n\n".join(full_paragraphs)
    extracted_txt.write_text(full_text, encoding="utf-8")
    print(f"纯文本稿保存至: {extracted_txt} ({len(full_text)} 字符)")

    # 6. 带时间戳的转写稿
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
            st = offset
            et = offset + r.get("duration", segment_time)
            text = r.get("text", "").strip()
            if text:
                timestamped_lines.append(f"[{format_timestamp(st)} - {format_timestamp(et)}] {text}")

    full_timestamped_text = "\n".join(timestamped_lines)
    timestamped_txt.write_text(full_timestamped_text, encoding="utf-8")
    print(f"时间戳稿保存至: {timestamped_txt}")
    print("\n转写与文本提取处理全部完成！")

if __name__ == "__main__":
    main()
