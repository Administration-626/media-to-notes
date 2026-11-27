#!/bin/bash
# scripts/audio_to_text.sh — 音频文件批量转写文本(通用参数化版本)
#
# 用法:
#   scripts/audio_to_text.sh [选项] <文件1> [文件2 ...]
#   scripts/audio_to_text.sh --input-dir raw/clips      # 处理目录下所有音视频文件
#
# 选项:
#   --input-dir DIR     处理 DIR 下所有音视频(.mp4/.m4a/.m4s/.mp3/.wav/.flac/.aac/.ogg)
#   --output-dir DIR    输出目录(默认: 同输入文件目录)
#   --segment-time SEC  分段时长秒数(默认: 1800)
#   --reencode          重新编码音频为 mp3(默认: 不重编码,用 -c copy)
#   --timestamp         同时输出 _timestamped.txt(需服务端支持 verbose_json)
#   --workers N         ASR 并发线程数(默认: 1)
#   --skip-existing     跳过已存在的 _extracted.txt(默认: 重新转写)
#   --dry-run           只打印要执行的命令,不实际运行
#   --help              显示此帮助
#
# 环境变量:
#   ASR_API_KEY  硅基流动 API Key(必填)
#   ASR_MODEL    ASR 模型名(默认: TeleAI/TeleSpeechASR)
#
# 示例:
#   scripts/audio_to_text.sh raw/clips/*.mp4
#   scripts/audio_to_text.sh --input-dir raw --reencode --segment-time 1200 --output-dir transcripts --skip-existing

set -euo pipefail

# ── 默认值 ──────────────────────────────────────────────────────────────────
FFMPEG_BIN="${FFMPEG_BIN:-ffmpeg}"
if ! command -v "$FFMPEG_BIN" >/dev/null 2>&1 && [[ -x "$(dirname "$0")/ffmpeg" ]]; then
  FFMPEG_BIN="$(dirname "$0")/ffmpeg"
fi
SEGMENT_TIME=1800
REENCODE=false
TIMESTAMP=false
WORKERS=1
SKIP_EXISTING=false
DRY_RUN=false
INPUT_DIR=""
OUTPUT_DIR=""
FILES=()
TMP_DIRS=()

cleanup() {
  for d in ${TMP_DIRS[@]+"${TMP_DIRS[@]}"}; do
    if [[ -n "$d" && -d "$d" ]]; then
      rm -rf -- "$d"
    fi
  done
}
trap cleanup EXIT

# ── 帮助 ────────────────────────────────────────────────────────────────────
show_help() {
  sed -n '/^# scripts\/audio_to_text.sh/,/^$/p' "$0" | sed 's/^# //; s/^#$//'
  exit 0
}

# ── 参数解析 ────────────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --input-dir)     INPUT_DIR="$2"; shift 2 ;;
    --output-dir)    OUTPUT_DIR="$2"; shift 2 ;;
    --segment-time)  SEGMENT_TIME="$2"; shift 2 ;;
    --reencode)      REENCODE=true; shift ;;
    --timestamp)     TIMESTAMP=true; shift ;;
    --workers)       WORKERS="$2"; shift 2 ;;
    --skip-existing) SKIP_EXISTING=true; shift ;;
    --dry-run)       DRY_RUN=true; shift ;;
    --help)          show_help ;;
    -*)
      echo "❌ 未知选项: $1" >&2
      echo "   使用 --help 查看用法" >&2
      exit 1
      ;;
    *)
      FILES+=("$1")
      shift
      ;;
  esac
done

# ── 文件列表收集 ─────────────────────────────────────────────────────────────
if [[ -n "$INPUT_DIR" ]]; then
  if [[ ! -d "$INPUT_DIR" ]]; then
    echo "❌ 目录不存在: $INPUT_DIR" >&2
    exit 1
  fi
  shopt -s nullglob
  for f in "$INPUT_DIR"/*.mp4 "$INPUT_DIR"/*.m4a "$INPUT_DIR"/*.m4s "$INPUT_DIR"/*.mp3 "$INPUT_DIR"/*.wav "$INPUT_DIR"/*.flac "$INPUT_DIR"/*.aac "$INPUT_DIR"/*.ogg; do
    [[ -f "$f" ]] && FILES+=("$f")
  done
  shopt -u nullglob
fi

if [[ ${#FILES[@]} -eq 0 ]]; then
  echo "❌ 未指定输入文件。使用 --help 查看用法。" >&2
  exit 1
fi

# ── 核心处理函数 ─────────────────────────────────────────────────────────────
process_file() {
  local file="$1"
  local dir outdir filename base outfile tsfile seg_dir seg_ext seg_pattern seg_glob

  dir=$(dirname "$file")
  outdir="${OUTPUT_DIR:-$dir}"
  mkdir -p "$outdir"
  filename=$(basename "$file")
  base="${filename%.*}"
  outfile="${outdir}/${base}_extracted.txt"
  tsfile="${outdir}/${base}_timestamped.txt"

  if [[ "$SKIP_EXISTING" == true && -f "$outfile" ]]; then
    if [[ "$TIMESTAMP" == false || -f "$tsfile" ]]; then
      echo "  ⏭️ 跳过(已存在): $outfile"
      return 0
    fi
  fi

  echo "  🔧 处理: $filename"

  if [[ "$REENCODE" == true ]]; then
    seg_ext="mp3"
  else
    seg_ext="m4a"
  fi

  if [[ "$DRY_RUN" == true ]]; then
    seg_dir="${outdir}/.${base}_seg_tmp"
  else
    seg_dir=$(mktemp -d "${outdir}/.${base}_seg_XXXXXX")
    TMP_DIRS+=("$seg_dir")
  fi

  seg_pattern="${seg_dir}/seg_%03d.${seg_ext}"
  seg_glob="${seg_dir}/seg_*.${seg_ext}"

  local cmd
  if [[ "$REENCODE" == true ]]; then
    cmd=("$FFMPEG_BIN" -y -i "$file" -vn -ar 16000 -ac 1 -b:a 64k \
      -f segment -segment_time "$SEGMENT_TIME" -c:a libmp3lame \
      "$seg_pattern")
    echo "  📦 分段(重编码 mp3, ${SEGMENT_TIME}s): ${base}"
  else
    cmd=("$FFMPEG_BIN" -y -i "$file" -vn -acodec copy \
      -f segment -segment_time "$SEGMENT_TIME" \
      "$seg_pattern")
    echo "  📦 分段(直接复制, ${SEGMENT_TIME}s): ${base}"
  fi

  if [[ "$DRY_RUN" == true ]]; then
    echo "    [DRY RUN] ${cmd[*]}"
  else
    "${cmd[@]}" -loglevel warning < /dev/null
  fi

  local asr_cmd=(python3 scripts/asr_transcribe.py --input "$seg_glob" --output "$outfile" --merge --segment-time "$SEGMENT_TIME" --workers "$WORKERS")
  if [[ "$TIMESTAMP" == true ]]; then
    asr_cmd+=(--timestamp)
  fi

  echo "  🎙️  ASR 转写: ${base}"
  if [[ "$DRY_RUN" == true ]]; then
    echo "    [DRY RUN] ${asr_cmd[*]}"
    echo "    [DRY RUN] rm -rf ${seg_dir}"
  else
    "${asr_cmd[@]}"
    rm -rf -- "$seg_dir"
  fi

  echo "  ✅ 完成: $outfile"
}

# ── 主循环 ───────────────────────────────────────────────────────────────────
echo "📂 共 ${#FILES[@]} 个文件"
for f in "${FILES[@]}"; do
  if [[ ! -f "$f" ]]; then
    echo "  ⚠️ 文件不存在,跳过: $f"
    continue
  fi
  process_file "$f"
done
echo "🎉 全部处理完毕!"
