#!/bin/bash
# scripts/bilibili_to_text.sh — B 站链接一键解析为文本（优先公开字幕，否则下载音频并分段 ASR）
#
# 用法:
#   scripts/bilibili_to_text.sh [选项] <B站URL或BVID>
#
# 选项:
#   --raw-dir DIR       原始音频/字幕目录（默认: raw）
#   --output-dir DIR    输出文稿目录（默认: transcripts）
#   --page N            分 P 编号（默认: 1）
#   --segment-time SEC  ASR 分段时长秒数（默认: 1200）
#   --workers N         ASR 并发线程数（默认: 2）
#   --no-timestamp      仅输出纯文本，不生成 _timestamped.txt
#   --force-asr         即使公开接口有字幕也强制走下载音频 + ASR
#   --keep-m4s          保留 .m4s，不转封装为 .m4a
#   --force             覆盖已有音频/转写结果
#   --dry-run           仅打印将执行的步骤与命令，不实际请求网络或写入
#   --help              显示帮助

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

RAW_DIR="raw"
OUTPUT_DIR="transcripts"
PAGE=1
SEGMENT_TIME=1200
WORKERS=2
TIMESTAMP=true
FORCE_ASR=false
REMUX=true
FORCE=false
DRY_RUN=false
TARGET=""

show_help() {
  sed -n '/^# scripts\/bilibili_to_text.sh/,/^$/p' "$0" | sed 's/^# //; s/^#$//'
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --raw-dir)      RAW_DIR="$2"; shift 2 ;;
    --output-dir)   OUTPUT_DIR="$2"; shift 2 ;;
    --page)         PAGE="$2"; shift 2 ;;
    --segment-time) SEGMENT_TIME="$2"; shift 2 ;;
    --workers)      WORKERS="$2"; shift 2 ;;
    --no-timestamp) TIMESTAMP=false; shift ;;
    --force-asr)    FORCE_ASR=true; shift ;;
    --keep-m4s)     REMUX=false; shift ;;
    --force)        FORCE=true; shift ;;
    --dry-run)      DRY_RUN=true; shift ;;
    --help)         show_help ;;
    -*)
      echo "❌ 未知选项: $1" >&2
      echo "   使用 --help 查看用法" >&2
      exit 1
      ;;
    *)
      if [[ -n "$TARGET" ]]; then
        echo "❌ 仅支持单个 B 站 URL 或 BVID：$1" >&2
        exit 1
      fi
      TARGET="$1"
      shift
      ;;
  esac
done

if [[ -z "$TARGET" ]]; then
  echo "❌ 请提供 B 站 URL 或 BVID。使用 --help 查看用法。" >&2
  exit 1
fi

if [[ -f "$REPO_ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$REPO_ROOT/.env"
  set +a
fi

META_JSON=$(python3 "$SCRIPT_DIR/download_bilibili_audio.py" "$TARGET" --page "$PAGE" --meta-json)
mapfile -t META_FIELDS < <(python3 -c '
import json, sys
d = json.load(sys.stdin)
print(d["bvid"])
print(d["title"])
print(d["subtitle_url"])
' <<< "$META_JSON")
BVID="${META_FIELDS[0]}"
TITLE="${META_FIELDS[1]}"
SUBTITLE_URL="${META_FIELDS[2]:-}"

BASE="${TITLE}_${BVID}"
echo "📺 视频: $TITLE ($BVID, P$PAGE)"

if [[ -n "$SUBTITLE_URL" && "$FORCE_ASR" == false ]]; then
  SUB_JSON="${RAW_DIR}/${BASE}.json"
  echo "📝 检测到公开字幕，走路径 A 提取..."
  if [[ "$DRY_RUN" == true ]]; then
    echo "  [DRY RUN] 下载字幕到 $SUB_JSON"
    echo "  [DRY RUN] python3 scripts/extract_subtitles.py \"$SUB_JSON\" --output-dir \"$OUTPUT_DIR\""
    if [[ "$TIMESTAMP" == true ]]; then
      echo "  [DRY RUN] python3 scripts/extract_subtitles.py \"$SUB_JSON\" --timestamp --output-dir \"$OUTPUT_DIR\""
    fi
    exit 0
  fi
  mkdir -p "$RAW_DIR" "$OUTPUT_DIR"
  python3 -c '
import requests, sys
from pathlib import Path
url, out = sys.argv[1], Path(sys.argv[2])
r = requests.get(url, timeout=30)
r.raise_for_status()
out.write_bytes(r.content)
' "$SUBTITLE_URL" "$SUB_JSON"
  EXT_ARGS=(python3 "$SCRIPT_DIR/extract_subtitles.py" "$SUB_JSON" --output-dir "$OUTPUT_DIR")
  [[ "$FORCE" == true ]] && EXT_ARGS+=(--force)
  "${EXT_ARGS[@]}"
  if [[ "$TIMESTAMP" == true ]]; then
    "${EXT_ARGS[@]}" --timestamp
  fi
  exit 0
fi

echo "🎙️ 公开接口无可用字幕（或已指定 --force-asr），走路径 0 + 路径 B..."
DL_CMD=(python3 "$SCRIPT_DIR/download_bilibili_audio.py" "$TARGET" --output-dir "$RAW_DIR" --page "$PAGE")
if [[ "$REMUX" == true ]]; then
  DL_CMD+=(--remux)
  AUDIO_FILE="${RAW_DIR}/${BASE}.m4a"
else
  AUDIO_FILE="${RAW_DIR}/${BASE}.m4s"
fi
[[ "$FORCE" == true ]] && DL_CMD+=(--force)

ASR_CMD=("$SCRIPT_DIR/audio_to_text.sh" --reencode --segment-time "$SEGMENT_TIME" --workers "$WORKERS" --output-dir "$OUTPUT_DIR")
[[ "$TIMESTAMP" == true ]] && ASR_CMD+=(--timestamp)
[[ "$FORCE" == false ]] && ASR_CMD+=(--skip-existing)
[[ "$DRY_RUN" == true ]] && ASR_CMD+=(--dry-run)
ASR_CMD+=("$AUDIO_FILE")

if [[ "$DRY_RUN" == true ]]; then
  echo "  [DRY RUN] ${DL_CMD[*]}"
  echo "  [DRY RUN] ${ASR_CMD[*]}"
  exit 0
fi

"${DL_CMD[@]}"
"${ASR_CMD[@]}"
