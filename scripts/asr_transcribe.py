#!/usr/bin/env python3
"""
语音转文字脚本（OpenAI 兼容接口）
用法：
  python asr_transcribe.py --input audio.mp3 --output result.txt
  python asr_transcribe.py --input "**/*.mp3" --output result.txt --merge
  python asr_transcribe.py --input "seg_*.mp3" --output out_extracted.txt --merge --timestamp --workers 2

环境变量（可选，命令行参数优先级更高）：
  ASR_BASE_URL   API base URL，默认 https://api.siliconflow.cn/v1
  ASR_API_KEY    API Key（必填）
  ASR_MODEL      模型名称，默认 TeleAI/TeleSpeechASR
"""

import argparse
import glob
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests


DEFAULT_BASE_URL = "https://api.siliconflow.cn/v1"
DEFAULT_MODEL = "TeleAI/TeleSpeechASR"
MAX_FILE_SIZE_MB = 50


def get_config(args) -> tuple[str, str, str]:
    base_url = args.base_url or os.environ.get("ASR_BASE_URL", DEFAULT_BASE_URL)
    api_url = base_url.rstrip("/") + "/audio/transcriptions"

    api_key = (args.api_key or os.environ.get("ASR_API_KEY", "")).strip()
    if not api_key:
        print("错误：未提供 API Key", file=sys.stderr)
        print("请设置环境变量 ASR_API_KEY 或使用 --api-key 参数", file=sys.stderr)
        sys.exit(1)

    model = (args.model or os.environ.get("ASR_MODEL", DEFAULT_MODEL)).strip()
    return api_url, api_key, model


def format_timestamp(seconds: float) -> str:
    """将秒数格式化为 HH:MM:SS 或 MM:SS。"""
    total = max(0, int(seconds))
    hrs = total // 3600
    mins = (total % 3600) // 60
    secs = total % 60
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def resolve_timestamp_path(out_path: Path, explicit_path: str) -> Path:
    if explicit_path:
        return Path(explicit_path)
    stem = out_path.stem[:-10] if out_path.stem.endswith("_extracted") else out_path.stem
    return out_path.with_name(f"{stem}_timestamped.txt")


def transcribe_file(
    file_path: Path,
    api_url: str,
    api_key: str,
    model: str,
    response_format: str = "",
    session: requests.Session | None = None,
) -> dict:
    """调用 OpenAI 兼容 ASR 接口转写单个音频文件，返回响应 JSON。"""
    start_time = time.time()
    own_session = session is None
    if own_session:
        session = requests.Session()
        session.headers.update({"Authorization": f"Bearer {api_key}"})

    max_retries = 5
    try:
        for attempt in range(max_retries):
            with open(file_path, "rb") as f:
                files = {"file": (file_path.name, f)}
                data = {"model": model}
                if response_format:
                    data["response_format"] = response_format
                try:
                    response = session.post(api_url, files=files, data=data, timeout=300)
                except Exception as e:
                    print(f"\n请求异常 ({file_path.name}): {e}", file=sys.stderr)
                    if attempt < max_retries - 1:
                        wait = 5 + attempt * 3
                        print(f"等待 {wait} 秒后重试... ({attempt + 1}/{max_retries})", file=sys.stderr)
                        time.sleep(wait)
                        continue
                    raise RuntimeError(f"转写失败：{file_path.name}") from e

            if response.status_code == 401:
                raise RuntimeError("HTTP 401 (API Key 无效或未授权)")

            if response.status_code != 200:
                print(f"\n错误 ({file_path.name})：API 返回 {response.status_code}", file=sys.stderr)
                print(f"响应：{response.text}", file=sys.stderr)
                if attempt < max_retries - 1:
                    wait = 5 + attempt * 3
                    print(f"等待 {wait} 秒后重试... ({attempt + 1}/{max_retries})", file=sys.stderr)
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"转写失败：{file_path.name} (HTTP {response.status_code})")

            result = response.json()
            elapsed = time.time() - start_time
            text_len = len(result.get("text", ""))
            print(f"  [完成] {file_path.name} 耗时 {elapsed:.1f}s ({text_len} 字符)", flush=True)
            return result
    finally:
        if own_session:
            session.close()


def render_timestamped(results: list[dict], fallback_segment_time: int) -> str:
    """按分段时长累计偏移量生成带时间戳的文本行。"""
    lines = []
    offset = 0.0
    for idx, res in enumerate(results):
        segs = res.get("segments") or []
        seg_duration = res.get("duration")
        if segs:
            for s in segs:
                st = offset + float(s.get("start", 0))
                et = offset + float(s.get("end", 0))
                text = s.get("text", "").strip()
                if text:
                    lines.append(f"[{format_timestamp(st)} - {format_timestamp(et)}] {text}")
        else:
            dur = float(seg_duration) if seg_duration is not None else float(fallback_segment_time)
            text = res.get("text", "").strip()
            if text:
                lines.append(f"[{format_timestamp(offset)} - {format_timestamp(offset + dur)}] {text}")

        if seg_duration is not None:
            offset += float(seg_duration)
        elif fallback_segment_time > 0:
            offset += float(fallback_segment_time)
        elif segs:
            offset += float(segs[-1].get("end", 0))
        else:
            offset = float((idx + 1) * fallback_segment_time)
    return "\n".join(lines) + ("\n" if lines else "")


def expand_input_paths(raw_pattern: str) -> list[Path]:
    paths = [Path(p) for p in sorted(glob.glob(raw_pattern, recursive=True))]
    if not paths:
        escaped_pattern = re.sub(r"([\[\]])", r"[\1]", raw_pattern)
        paths = [Path(p) for p in sorted(glob.glob(escaped_pattern, recursive=True))]
    return paths


def main():
    parser = argparse.ArgumentParser(description="语音转文字（OpenAI 兼容 ASR 接口）")
    parser.add_argument("--input", required=True, help="输入音频文件或 glob 模式（如 **/*.mp3）")
    parser.add_argument("--output", required=True, help="输出文本文件路径")
    parser.add_argument("--base-url", default="", help=f"API base URL（默认：{DEFAULT_BASE_URL}）")
    parser.add_argument("--api-key", default="", help="API Key (注意：生产环境推荐使用环境变量 ASR_API_KEY 防泄露)")
    parser.add_argument("--model", default="", help=f"ASR 模型（默认：{DEFAULT_MODEL}）")
    parser.add_argument("--merge", action="store_true", help="多文件时按文件名顺序合并输出")
    parser.add_argument("--timestamp", action="store_true", help="同时输出带时间戳文本（自动启用 verbose_json）")
    parser.add_argument("--timestamp-output", default="", help="显式指定带时间戳文本输出路径")
    parser.add_argument("--raw-json", default="", help="可选：保存原始 ASR JSON 结果路径")
    parser.add_argument("--segment-time", type=int, default=0, help="分段时长秒数（服务端未返回 duration 时用于时间轴偏移兜底）")
    parser.add_argument("--workers", type=int, default=1, help="并发转写线程数（默认：1）")
    args = parser.parse_args()

    api_url, api_key, model = get_config(args)
    input_paths = expand_input_paths(args.input)
    if not input_paths:
        print(f"错误：未找到匹配文件：{args.input}", file=sys.stderr)
        sys.exit(1)

    for p in input_paths:
        size_mb = p.stat().st_size / (1024 * 1024)
        if size_mb > MAX_FILE_SIZE_MB:
            print(f"错误：文件 {p.name} 大小为 {size_mb:.1f}MB，超过 {MAX_FILE_SIZE_MB}MB 限制", file=sys.stderr)
            print("请先使用 ffmpeg 分割文件：", file=sys.stderr)
            print(f"  ffmpeg -i {p.name} -f segment -segment_time 1500 -c copy segment_%03d.mp3", file=sys.stderr)
            sys.exit(1)

    want_timestamp = args.timestamp or bool(args.timestamp_output)
    response_format = "verbose_json" if (want_timestamp or args.raw_json) else ""
    workers = max(1, args.workers)
    print(f"找到 {len(input_paths)} 个文件，使用模型：{model}（并发：{workers}）")

    results: list[dict | None] = [None] * len(input_paths)
    try:
        if workers == 1 or len(input_paths) == 1:
            session = requests.Session()
            session.headers.update({"Authorization": f"Bearer {api_key}"})
            try:
                for i, f in enumerate(input_paths):
                    size_mb = f.stat().st_size / (1024 * 1024)
                    print(f"[{i+1}/{len(input_paths)}] 正在转写：{f.name} ({size_mb:.1f}MB)...", flush=True)
                    results[i] = transcribe_file(f, api_url, api_key, model, response_format, session=session)
            finally:
                session.close()
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                future_map = {}
                for i, f in enumerate(input_paths):
                    size_mb = f.stat().st_size / (1024 * 1024)
                    print(f"[{i+1}/{len(input_paths)}] 提交转写：{f.name} ({size_mb:.1f}MB)", flush=True)
                    fut = pool.submit(transcribe_file, f, api_url, api_key, model, response_format)
                    future_map[fut] = i
                for fut in as_completed(future_map):
                    idx = future_map[fut]
                    results[idx] = fut.result()
    except KeyboardInterrupt:
        print("\n用户中断转写！", file=sys.stderr)
        completed = [r for r in results if r is not None]
        if not completed:
            sys.exit(1)
        print("尝试保存已完成的部分进度...", file=sys.stderr)
    except Exception as e:
        print(f"\n错误：{e}", file=sys.stderr)
        sys.exit(1)

    valid_pairs = [(f, r) for f, r in zip(input_paths, results) if r is not None]
    valid_results = [r for _, r in valid_pairs]
    all_texts = [r.get("text", "") for r in valid_results]

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if args.merge or len(input_paths) == 1:
        final_text = "\n\n".join(t.strip() for t in all_texts if t.strip())
        if final_text:
            final_text += "\n"
        out_path.write_text(final_text, encoding="utf-8")
        print(f"\n完成！输出已写入：{out_path}")
        print(f"总字数：{len(final_text)} 字符")

        if want_timestamp:
            ts_path = resolve_timestamp_path(out_path, args.timestamp_output)
            ts_path.parent.mkdir(parents=True, exist_ok=True)
            ts_text = render_timestamped(valid_results, args.segment_time)
            ts_path.write_text(ts_text, encoding="utf-8")
            print(f"时间戳已写入：{ts_path}")
    else:
        for i, (_, res) in enumerate(valid_pairs):
            part_path = out_path.with_name(f"{out_path.stem}_part{i+1:03d}{out_path.suffix}")
            part_path.write_text(res.get("text", ""), encoding="utf-8")
            print(f"  写入：{part_path}")
        print(f"\n完成！共输出 {len(valid_pairs)} 个文件")

    if args.raw_json:
        raw_path = Path(args.raw_json)
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        annotated = []
        offset = 0.0
        for idx, res in enumerate(valid_results):
            item = dict(res)
            item.setdefault("segment_index", idx)
            item.setdefault("segment_offset", offset)
            annotated.append(item)
            dur = res.get("duration")
            offset += float(dur) if dur is not None else float(args.segment_time)
        raw_path.write_text(json.dumps(annotated, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"原始 JSON 已写入：{raw_path}")


if __name__ == "__main__":
    main()
