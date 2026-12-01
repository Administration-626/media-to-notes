#!/usr/bin/env python3
"""从公开 B 站页面接口下载单个视频的音频流。"""

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

import requests


HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://www.bilibili.com/",
}


def api_json(url: str, params: dict) -> dict:
    response = requests.get(url, params=params, headers=HEADERS, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != 0:
        raise RuntimeError(f"B站接口返回错误：{payload.get('message', payload.get('code'))}")
    return payload["data"]


def extract_bvid(value: str) -> str:
    match = re.search(r"BV[0-9A-Za-z]+", value)
    if not match:
        raise ValueError("输入中没有找到 BVID")
    return match.group(0)


def safe_name(value: str) -> str:
    value = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", value).strip()
    return value[:120] or "bilibili_video"


def get_video_page(value: str, page: int) -> tuple[str, str, int]:
    """查询公开视频页信息，返回 (bvid, safe_title, cid)。"""
    bvid = extract_bvid(value)
    view = api_json("https://api.bilibili.com/x/web-interface/view", {"bvid": bvid})
    pages = view.get("pages") or []
    if not 1 <= page <= max(1, len(pages)):
        raise ValueError(f"分 P 超出范围：1-{len(pages)}")
    page_data = pages[page - 1] if pages else {}
    cid = page_data.get("cid") or view.get("cid")
    if not cid:
        raise RuntimeError("没有找到视频 CID")
    title = page_data.get("part") or view.get("title") or bvid
    return bvid, safe_name(title), int(cid)


def get_public_subtitle_url(bvid: str, cid: int) -> str:
    """查询公开接口可用字幕地址；无可用字幕时返回空字符串。"""
    try:
        data = api_json("https://api.bilibili.com/x/player/v2", {"bvid": bvid, "cid": cid})
    except Exception:
        return ""
    subtitles = (data.get("subtitle") or {}).get("subtitles") or []
    for item in subtitles:
        url = item.get("subtitle_url") or ""
        if url:
            return f"https:{url}" if url.startswith("//") else url
    return ""


def get_audio(value: str, page: int) -> tuple[str, str, str]:
    bvid, title, cid = get_video_page(value, page)

    play = api_json(
        "https://api.bilibili.com/x/player/playurl",
        {"bvid": bvid, "cid": cid, "fnval": 4048, "fnver": 0, "fourk": 1},
    )
    streams = (play.get("dash") or {}).get("audio") or []
    if not streams:
        raise RuntimeError("没有找到可用音频流，可能需要登录或视频受限")
    stream = max(streams, key=lambda item: item.get("bandwidth", 0))
    url = stream.get("baseUrl") or stream.get("base_url")
    if not url:
        backups = stream.get("backupUrl") or stream.get("backup_url") or []
        url = backups[0] if backups else ""
    if not url:
        raise RuntimeError("音频流缺少下载地址")
    return bvid, title, url


def download(url: str, output: Path, force: bool) -> None:
    if output.exists() and output.stat().st_size > 0 and not force:
        print(f"文件已存在，跳过：{output}")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_name(output.name + ".part")
    with requests.get(url, headers=HEADERS, stream=True, timeout=(30, 120)) as response:
        response.raise_for_status()
        with part.open("wb") as target:
            for chunk in response.iter_content(1024 * 1024):
                if chunk:
                    target.write(chunk)
    part.replace(output)
    print(f"已下载：{output}（{output.stat().st_size / 1024 / 1024:.1f} MiB）")


def resolve_ffmpeg() -> str:
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    local_ffmpeg = Path(__file__).resolve().with_name("ffmpeg")
    if local_ffmpeg.is_file():
        return str(local_ffmpeg)
    raise RuntimeError("未找到 ffmpeg，无法自动转封装为 .m4a")


def remux_to_m4a(source: Path, force: bool) -> Path:
    target = source.with_suffix(".m4a")
    if target.exists() and target.stat().st_size > 0 and not force:
        source.unlink(missing_ok=True)
        print(f"目标已存在，已清理中间文件：{target}")
        return target
    ffmpeg_bin = resolve_ffmpeg()
    part = target.with_name(target.name + ".part")
    subprocess.run(
        [ffmpeg_bin, "-y", "-i", str(source), "-vn", "-c:a", "copy", "-f", "ipod", str(part)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    part.replace(target)
    source.unlink(missing_ok=True)
    print(f"已转封装：{target}（{target.stat().st_size / 1024 / 1024:.1f} MiB）")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="下载 B 站视频音频")
    parser.add_argument("url", help="B站视频 URL 或 BVID")
    parser.add_argument("--output-dir", default="raw", help="输出目录，默认 raw/")
    parser.add_argument("--output", help="完整输出路径；默认按标题生成")
    parser.add_argument("--page", type=int, default=1, help="分P编号，默认 1")
    parser.add_argument("--remux", action="store_true", help="下载后转封装为 .m4a 并清理中间 .m4s")
    parser.add_argument("--force", action="store_true", help="覆盖已有文件")
    parser.add_argument("--meta-json", action="store_true", help="仅输出视频元数据与公开字幕地址 JSON")
    args = parser.parse_args()

    if args.meta_json:
        bvid, title, cid = get_video_page(args.url, args.page)
        subtitle_url = get_public_subtitle_url(bvid, cid)
        print(
            json.dumps(
                {"bvid": bvid, "title": title, "cid": cid, "subtitle_url": subtitle_url},
                ensure_ascii=False,
            )
        )
        return

    bvid, title, url = get_audio(args.url, args.page)
    output = Path(args.output) if args.output else Path(args.output_dir) / f"{title}_{bvid}.m4s"
    print(f"视频：{title}\n音频：{output}")
    if args.remux and output.suffix.lower() == ".m4s":
        remux_target = output.with_suffix(".m4a")
        if remux_target.exists() and remux_target.stat().st_size > 0 and not args.force:
            output.unlink(missing_ok=True)
            print(f"目标文件已存在，跳过下载与转封装：{remux_target}")
            return
    download(url, output, args.force)
    if args.remux and output.suffix.lower() == ".m4s":
        remux_to_m4a(output, args.force)


if __name__ == "__main__":
    main()
