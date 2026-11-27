#!/usr/bin/env python3
"""
Bilibili 视频音频下载并使用 SiliconFlow ASR 识别转写
"""

import os
import sys
import time
import glob
import subprocess
import requests
from pathlib import Path

BVID = "BV1JGap6LE74"
TITLE_SAFE = "需求和架构 (2) [07-Raw_26生成式软件工程_NJU]"
MODEL = "XingChenAGI/XingChenASR-V3.2-Ultra"
API_KEY = os.environ.get("ASR_API_KEY", "")
API_URL = "https://api.siliconflow.cn/v1/audio/transcriptions"
FFMPEG_BIN = "./scripts/ffmpeg"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": f"https://www.bilibili.com/video/{BVID}"
}

def get_audio_url_and_cid(bvid: str):
    view_url = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
    r = requests.get(view_url, headers=HEADERS, timeout=15)
    r.raise_for_status()
    cid = r.json()["data"]["cid"]
    print(f"获取视频 CID: {cid}")

    play_url = "https://api.bilibili.com/x/player/playurl"
    params = {"bvid": bvid, "cid": cid, "fnval": "16"}
    pr = requests.get(play_url, params=params, headers=HEADERS, timeout=15)
    pr.raise_for_status()
    dash = pr.json()["data"].get("dash", {})
    audio_streams = dash.get("audio", [])
    if not audio_streams:
        raise RuntimeError("未找到音频流")
    audio_url = audio_streams[0].get("baseUrl") or audio_streams[0].get("base_url")
    return audio_url

def download_audio(url: str, target_file: Path):
    if target_file.exists() and target_file.stat().st_size > 10 * 1024 * 1024:
        print(f"音频文件已存在: {target_file} ({target_file.stat().st_size / 1024 / 1024:.2f} MB)，跳过下载")
        return
    print(f"开始下载音频流至: {target_file}")
    with requests.get(url, headers=HEADERS, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        total_len = int(resp.headers.get("content-length", 0))
        downloaded = 0
        with open(target_file, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total_len > 0:
                        pct = downloaded / total_len * 100
                        print(f"\r下载进度: {downloaded / 1024 / 1024:.2f}/{total_len / 1024 / 1024:.2f} MB ({pct:.1f}%)", end="")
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

def transcribe_segments(segments, api_url, api_key, model):
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {api_key}"})
    all_texts = []

    for i, seg in enumerate(segments, 1):
        size_mb = seg.stat().st_size / (1024 * 1024)
        print(f"[{i}/{len(segments)}] 转写 {seg.name} ({size_mb:.2f} MB)... ", end="", flush=True)
        t0 = time.time()
        max_retries = 3
        text = ""
        for attempt in range(max_retries):
            try:
                with open(seg, "rb") as f:
                    files = {"file": (seg.name, f)}
                    data = {"model": model}
                    resp = session.post(api_url, files=files, data=data, timeout=300)
                if resp.status_code == 200:
                    text = resp.json().get("text", "")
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
        print(f"完成！耗时 {cost:.1f} 秒，获得 {len(text)} 字符")
        all_texts.append(text)

    return all_texts

def main():
    raw_dir = Path("raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_audio = raw_dir / f"{TITLE_SAFE}.m4s"

    slice_dir = raw_dir / f"{TITLE_SAFE}_segments"
    transcripts_dir = Path("transcripts")
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    output_txt = transcripts_dir / f"{TITLE_SAFE}_extracted.txt"

    audio_url = get_audio_url_and_cid(BVID)
    download_audio(audio_url, raw_audio)

    segments = slice_audio(raw_audio, slice_dir, segment_time=1200)

    print(f"\n开始使用 ASR 模型 {MODEL} 进行转录...")
    texts = transcribe_segments(segments, API_URL, API_KEY, MODEL)

    full_text = "\n\n".join(texts)
    output_txt.write_text(full_text, encoding="utf-8")
    print(f"\n全部转写完成！")
    print(f"保存路径: {output_txt}")
    print(f"总文本字数: {len(full_text)} 字符")

if __name__ == "__main__":
    main()
