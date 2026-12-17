#!/usr/bin/env bash
# shrinkvid.sh — concurrent, collision-safe video-to-WebM batch compressor.
# Intentionally implemented in Bash; it can be launched from either Bash or Zsh.

set -uo pipefail

PROGRAM=${0##*/}
OUTPUT_DIR="$PWD/shrinkvid-output"
REMOVE_DUPLICATES=0
JOBS=""
CRF=36
MAX_WIDTH=1280
MAX_HEIGHT=720
MAX_FPS=24
AUDIO_BITRATE=48k

usage() {
  cat <<'USAGE'
shrinkvid.sh — make compact WebM copies of video files with FFmpeg

Usage:
  shrinkvid.sh --file FILE [--file FILE ...] [options]
  shrinkvid.sh --directory DIR [--directory DIR ...] [options]
  shrinkvid.sh --directory-recursive DIR [--directory-recursive DIR ...] [options]

Input options (repeatable; they may be combined):
  -f, --file FILE              Convert one explicitly named file
  -d, --directory DIR          Convert supported video files directly in DIR
  -r, --directory-recursive DIR
                               Convert supported video files in DIR and its subdirectories

Other options:
  -o, --output DIR             Output directory (default: ./shrinkvid-output)
      --remove-duplicates      SHA-256 every selected input; convert one per matching hash
  -j, --jobs N                 Concurrent FFmpeg jobs (default: up to 4 CPU cores)
      --crf N                  VP9 quality/compression value, 0–63 (default: 36; higher = smaller)
      --max-width N            Maximum output width (default: 1280; no upscaling)
      --max-height N           Maximum output height (default: 720; no upscaling)
      --fps N                  Output frame-rate cap (default: 24)
      --audio-bitrate RATE     Opus audio bitrate (default: 48k)
  -h, --help                   Show this help

Examples:
  shrinkvid.sh --file "$HOME/Videos/holiday.mp4"
  shrinkvid.sh --directory "$HOME/Videos" --output "$HOME/Videos/WebM"
  shrinkvid.sh --directory-recursive "$HOME/Videos" --remove-duplicates --jobs 3
  shrinkvid.sh --file one.mp4 --file two.mov --output ./compressed

Files are written only to the output directory, never beside an input. If the output
folder is the same folder as any selected input, the run is refused before conversion.
Directory scans skip WebM files and do not scan the output folder. Existing output names
are preserved; collisions get names such as clip-1.webm, clip-2.webm, etc.

Directory mode recognizes common video extensions (3gp, asf, avi, divx, dv, f4v,
flv, gif, m2ts, m4v, mkv, mov, mp4, mpeg, mpg, mts, ogv, rm, rmvb, ts, vob, wmv);
existing .webm files are skipped in directory mode to avoid re-encoding them.
Explicit --file inputs are probed for a video stream regardless of extension.

Compression defaults: VP9 video (CRF 36), max 1280×720, 24 fps, Opus audio at 48k.
These defaults prioritize small files over preserving source quality. Override them when needed.
USAGE
}

fail() {
  printf '%s: error: %s\n' "$PROGRAM" "$*" >&2
  exit 2
}

need_value() {
  [[ $# -ge 2 && -n ${2-} ]] || fail "option $1 requires a value"
}

valid_positive_int() {
  [[ $1 =~ ^[0-9]+$ ]] && (( 10#$1 > 0 ))
}

valid_nonnegative_int() {
  [[ $1 =~ ^[0-9]+$ ]] && (( 10#$1 >= 0 ))
}

# Input specifications are kept in arrays so spaces and shell metacharacters in paths
# are handled as ordinary path characters.
declare -a EXPLICIT_FILES=()
declare -a SHALLOW_DIRS=()
declare -a RECURSIVE_DIRS=()

while (($#)); do
  arg=$1
  case "$arg" in
    -h|--help)
      usage
      exit 0
      ;;
    -f|--file)
      need_value "$@"
      EXPLICIT_FILES+=("$2")
      shift 2
      ;;
    --file=*)
      value=${arg#*=}
      [[ -n $value ]] || fail "option --file requires a value"
      EXPLICIT_FILES+=("$value")
      shift
      ;;
    -d|--directory)
      need_value "$@"
      SHALLOW_DIRS+=("$2")
      shift 2
      ;;
    --directory=*)
      value=${arg#*=}
      [[ -n $value ]] || fail "option --directory requires a value"
      SHALLOW_DIRS+=("$value")
      shift
      ;;
    -r|--directory-recursive)
      need_value "$@"
      RECURSIVE_DIRS+=("$2")
      shift 2
      ;;
    --directory-recursive=*)
      value=${arg#*=}
      [[ -n $value ]] || fail "option --directory-recursive requires a value"
      RECURSIVE_DIRS+=("$value")
      shift
      ;;
    -o|--output|--output-dir)
      need_value "$@"
      OUTPUT_DIR=$2
      shift 2
      ;;
    --output=*|--output-dir=*)
      OUTPUT_DIR=${arg#*=}
      [[ -n $OUTPUT_DIR ]] || fail "option --output requires a value"
      shift
      ;;
    --remove-duplicates)
      REMOVE_DUPLICATES=1
      shift
      ;;
    -j|--jobs)
      need_value "$@"
      valid_positive_int "$2" || fail "--jobs must be a positive integer"
      JOBS=$((10#$2))
      shift 2
      ;;
    --jobs=*)
      value=${arg#*=}
      valid_positive_int "$value" || fail "--jobs must be a positive integer"
      JOBS=$((10#$value))
      shift
      ;;
    --crf)
      need_value "$@"
      valid_nonnegative_int "$2" && (( 10#$2 <= 63 )) || fail "--crf must be an integer from 0 to 63"
      CRF=$((10#$2))
      shift 2
      ;;
    --crf=*)
      value=${arg#*=}
      valid_nonnegative_int "$value" && (( 10#$value <= 63 )) || fail "--crf must be an integer from 0 to 63"
      CRF=$((10#$value))
      shift
      ;;
    --max-width)
      need_value "$@"
      valid_positive_int "$2" || fail "--max-width must be a positive integer"
      MAX_WIDTH=$((10#$2))
      shift 2
      ;;
    --max-width=*)
      value=${arg#*=}
      valid_positive_int "$value" || fail "--max-width must be a positive integer"
      MAX_WIDTH=$((10#$value))
      shift
      ;;
    --max-height)
      need_value "$@"
      valid_positive_int "$2" || fail "--max-height must be a positive integer"
      MAX_HEIGHT=$((10#$2))
      shift 2
      ;;
    --max-height=*)
      value=${arg#*=}
      valid_positive_int "$value" || fail "--max-height must be a positive integer"
      MAX_HEIGHT=$((10#$value))
      shift
      ;;
    --fps)
      need_value "$@"
      valid_positive_int "$2" || fail "--fps must be a positive integer"
      MAX_FPS=$((10#$2))
      shift 2
      ;;
    --fps=*)
      value=${arg#*=}
      valid_positive_int "$value" || fail "--fps must be a positive integer"
      MAX_FPS=$((10#$value))
      shift
      ;;
    --audio-bitrate)
      need_value "$@"
      [[ $2 =~ ^[0-9]+([kKmM])?$ ]] || fail "--audio-bitrate must look like 48k, 64k, or 1M"
      AUDIO_BITRATE=$2
      shift 2
      ;;
    --audio-bitrate=*)
      value=${arg#*=}
      [[ $value =~ ^[0-9]+([kKmM])?$ ]] || fail "--audio-bitrate must look like 48k, 64k, or 1M"
      AUDIO_BITRATE=$value
      shift
      ;;
    --)
      shift
      while (($#)); do
        EXPLICIT_FILES+=("$1")
        shift
      done
      ;;
    -* )
      fail "unknown option: $arg (try --help)"
      ;;
    *)
      fail "unexpected argument: $arg (use --file, --directory, or --directory-recursive)"
      ;;
  esac
done

(( ${#EXPLICIT_FILES[@]} + ${#SHALLOW_DIRS[@]} + ${#RECURSIVE_DIRS[@]} > 0 )) || {
  usage >&2
  exit 2
}

for dep in ffmpeg ffprobe realpath find sha256sum; do
  command -v "$dep" >/dev/null 2>&1 || fail "required command not found: $dep"
done

# Canonicalize the target without creating it yet. That lets us reject an output path
# which aliases an input's parent before creating any files or directories there.
OUTPUT_DIR=$(realpath -m -- "$OUTPUT_DIR") || fail "cannot resolve output directory"

# Common video suffixes for directory discovery. WebM is deliberately excluded in
# directory mode; explicit --file accepts WebM for users who deliberately want re-encoding.
is_directory_video() {
  local name=${1##*/} ext
  [[ $name == *.* ]] || return 1
  ext=${name##*.}
  ext=${ext,,}
  case "$ext" in
    3gp|asf|avi|divx|dv|f4v|flv|gif|m2ts|m4v|mkv|mov|mp4|mpeg|mpg|mts|ogv|rm|rmvb|ts|vob|wmv)
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

declare -a SOURCES=()
declare -A SEEN_PATHS=()
UNSAFE_OUTPUT=0
INPUT_ERRORS=0

add_source() {
  local candidate=$1 origin=$2 canonical parent entry_parent
  if [[ ! -f $candidate ]]; then
    printf '%s: warning: not a regular file; skipping: %s\n' "$PROGRAM" "$candidate" >&2
    INPUT_ERRORS=$((INPUT_ERRORS + 1))
    return 0
  fi
  canonical=$(realpath -e -- "$candidate") || {
    printf '%s: warning: cannot resolve input; skipping: %s\n' "$PROGRAM" "$candidate" >&2
    INPUT_ERRORS=$((INPUT_ERRORS + 1))
    return 0
  }
  entry_parent=$(cd -- "$(dirname -- "$candidate")" 2>/dev/null && pwd -P) || {
    printf '%s: warning: cannot resolve input folder; skipping: %s\n' "$PROGRAM" "$candidate" >&2
    INPUT_ERRORS=$((INPUT_ERRORS + 1))
    return 0
  }

  # During directory scans, ignore existing output contents (including file symlinks
  # located there) to prevent recursive runs from treating prior outputs as new inputs.
  if [[ $origin == scan-excluding-output && ( $entry_parent == "$OUTPUT_DIR" || $entry_parent == "$OUTPUT_DIR/"* || $canonical == "$OUTPUT_DIR" || $canonical == "$OUTPUT_DIR/"* ) ]]; then
    return 0
  fi

  parent=$(dirname -- "$canonical")
  if [[ $entry_parent == "$OUTPUT_DIR" || $parent == "$OUTPUT_DIR" ]]; then
    printf '%s: error: output directory is the source folder for: %s\n' "$PROGRAM" "$candidate" >&2
    UNSAFE_OUTPUT=1
    return 0
  fi

  if [[ -n ${SEEN_PATHS[$canonical]+x} ]]; then
    return 0
  fi
  SEEN_PATHS[$canonical]=1
  SOURCES+=("$canonical")
}

for file in "${EXPLICIT_FILES[@]}"; do
  add_source "$file" explicit
done

for dir in "${SHALLOW_DIRS[@]}"; do
  if [[ ! -d $dir ]]; then
    printf '%s: warning: not a directory; skipping: %s\n' "$PROGRAM" "$dir" >&2
    INPUT_ERRORS=$((INPUT_ERRORS + 1))
    continue
  fi
  canonical_dir=$(realpath -e -- "$dir") || {
    printf '%s: warning: cannot resolve directory; skipping: %s\n' "$PROGRAM" "$dir" >&2
    INPUT_ERRORS=$((INPUT_ERRORS + 1))
    continue
  }
  scan_origin=scan
  if [[ $OUTPUT_DIR == "$canonical_dir/"* ]]; then
    scan_origin=scan-excluding-output
  fi
  while IFS= read -r -d '' found; do
    is_directory_video "$found" || continue
    add_source "$found" "$scan_origin"
  done < <(find "$canonical_dir" -maxdepth 1 \( -type f -o -type l \) -print0)
done

for dir in "${RECURSIVE_DIRS[@]}"; do
  if [[ ! -d $dir ]]; then
    printf '%s: warning: not a directory; skipping: %s\n' "$PROGRAM" "$dir" >&2
    INPUT_ERRORS=$((INPUT_ERRORS + 1))
    continue
  fi
  canonical_dir=$(realpath -e -- "$dir") || {
    printf '%s: warning: cannot resolve directory; skipping: %s\n' "$PROGRAM" "$dir" >&2
    INPUT_ERRORS=$((INPUT_ERRORS + 1))
    continue
  }
  scan_origin=scan
  if [[ $OUTPUT_DIR == "$canonical_dir/"* ]]; then
    scan_origin=scan-excluding-output
  fi
  while IFS= read -r -d '' found; do
    is_directory_video "$found" || continue
    add_source "$found" "$scan_origin"
  done < <(find "$canonical_dir" \( -type f -o -type l \) -print0)
done

if (( UNSAFE_OUTPUT )); then
  fail "no files were converted; choose an --output directory different from every input file's folder"
fi

if ((${#SOURCES[@]} == 0)); then
  printf '%s: no eligible input files were found.\n' "$PROGRAM" >&2
  exit 1
fi

# Hash every distinct selected input before choosing representatives. The checksum is
# read from stdin so unusual filenames (including newlines) cannot corrupt parsing.
if (( REMOVE_DUPLICATES )); then
  command -v sha256sum >/dev/null 2>&1 || fail "--remove-duplicates requires sha256sum"
  declare -A HASH_SOURCE=()
  declare -a UNIQUE_SOURCES=()
  for src in "${SOURCES[@]}"; do
    hash_line=$(sha256sum < "$src") || {
      printf '%s: warning: SHA-256 failed; skipping: %s\n' "$PROGRAM" "$src" >&2
      INPUT_ERRORS=$((INPUT_ERRORS + 1))
      continue
    }
    digest=${hash_line%% *}
    if [[ -n ${HASH_SOURCE[$digest]+x} ]]; then
      printf '%s: duplicate: skipping %s (same SHA-256 as %s)\n' \
        "$PROGRAM" "$src" "${HASH_SOURCE[$digest]}" >&2
    else
      HASH_SOURCE[$digest]=$src
      UNIQUE_SOURCES+=("$src")
    fi
  done
  SOURCES=("${UNIQUE_SOURCES[@]}")
fi

# Probe all retained files before creating the output directory.
declare -a VIDEO_SOURCES=()
for src in "${SOURCES[@]}"; do
  if stream_type=$(ffprobe -v error -select_streams v:0 -show_entries stream=codec_type \
      -of default=noprint_wrappers=1:nokey=1 "$src" 2>/dev/null) && [[ $stream_type == video ]]; then
    VIDEO_SOURCES+=("$src")
  else
    printf '%s: warning: no readable video stream; skipping: %s\n' "$PROGRAM" "$src" >&2
    INPUT_ERRORS=$((INPUT_ERRORS + 1))
  fi
done

if ((${#VIDEO_SOURCES[@]} == 0)); then
  printf '%s: no valid video inputs to convert.\n' "$PROGRAM" >&2
  exit 1
fi

# Check codec availability before creating any outputs.
if ! ffmpeg -hide_banner -encoders 2>/dev/null | grep -E '[[:space:]]libvpx-vp9[[:space:]]' >/dev/null; then
  fail "this FFmpeg build does not provide the libvpx-vp9 encoder"
fi
if ! ffmpeg -hide_banner -encoders 2>/dev/null | grep -E '[[:space:]]libopus[[:space:]]' >/dev/null; then
  fail "this FFmpeg build does not provide the libopus encoder"
fi

mkdir -p -- "$OUTPUT_DIR" || fail "cannot create output directory: $OUTPUT_DIR"
OUTPUT_DIR=$(cd -- "$OUTPUT_DIR" && pwd -P) || fail "cannot canonicalize output directory"
LOCK_DIR="$OUTPUT_DIR/.shrinkvid-locks"
mkdir -p -- "$LOCK_DIR" || fail "cannot create output lock directory: $LOCK_DIR"

if [[ -z $JOBS ]]; then
  JOBS=$(nproc 2>/dev/null || printf '2')
  [[ $JOBS =~ ^[0-9]+$ ]] || JOBS=2
  (( JOBS > 4 )) && JOBS=4
  (( JOBS > 0 )) || JOBS=1
fi
if (( JOBS > ${#VIDEO_SOURCES[@]} )); then
  JOBS=${#VIDEO_SOURCES[@]}
fi

printf '%s: inputs=%d, jobs=%d, output=%s\n' \
  "$PROGRAM" "${#VIDEO_SOURCES[@]}" "$JOBS" "$OUTPUT_DIR"
printf '%s: settings: VP9 CRF=%d, max=%dx%d, fps<=%d, Opus=%s\n' \
  "$PROGRAM" "$CRF" "$MAX_WIDTH" "$MAX_HEIGHT" "$MAX_FPS" "$AUDIO_BITRATE"

# Worker functions run in individual background subshells. A per-name mkdir lock
# reserves output names atomically so simultaneous conversions cannot overwrite each other.
SHRINKVID_RESERVED_PATH=""
SHRINKVID_LOCK_PATH=""
SHRINKVID_TEMP_PATH=""

worker_cleanup() {
  if [[ -n ${SHRINKVID_TEMP_PATH:-} ]]; then
    rm -f -- "$SHRINKVID_TEMP_PATH" 2>/dev/null || true
  fi
  if [[ -n ${SHRINKVID_LOCK_PATH:-} ]]; then
    rmdir -- "$SHRINKVID_LOCK_PATH" 2>/dev/null || true
  fi
}

reserve_output() {
  local base=$1 candidate index=1 lock candidate_path
  candidate="$base.webm"
  while :; do
    lock="$LOCK_DIR/$candidate.lock"
    if mkdir -- "$lock" 2>/dev/null; then
      candidate_path="$OUTPUT_DIR/$candidate"
      if [[ -e $candidate_path || -L $candidate_path ]]; then
        rmdir -- "$lock" 2>/dev/null || true
      else
        SHRINKVID_RESERVED_PATH=$candidate_path
        SHRINKVID_LOCK_PATH=$lock
        return 0
      fi
    fi
    candidate="$base-$index.webm"
    index=$((index + 1))
  done
}

convert_one() {
  local src=$1 filename stem stem_bytes path_hash link_result
  local filter
  SHRINKVID_RESERVED_PATH=""
  SHRINKVID_LOCK_PATH=""
  SHRINKVID_TEMP_PATH=""
  trap worker_cleanup EXIT

  filename=${src##*/}
  if [[ $filename == *.* ]]; then
    stem=${filename%.*}
    [[ -n $stem ]] || stem=$filename
  else
    stem=$filename
  fi

  # Keep output and lock names below filesystem component limits. Long source names
  # use a stable short identifier derived from the canonical path.
  stem_bytes=$(LC_ALL=C printf '%s' "$stem" | wc -c)
  stem_bytes=${stem_bytes//[[:space:]]/}
  if (( stem_bytes > 180 )); then
    path_hash=$(printf '%s' "$src" | sha256sum)
    stem="video-${path_hash:0:12}"
  fi

  reserve_output "$stem" || {
    printf '%s: error: could not reserve output name for %s\n' "$PROGRAM" "$src" >&2
    return 1
  }
  filter="scale=w='min(${MAX_WIDTH},iw)':h='min(${MAX_HEIGHT},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,fps=${MAX_FPS}"
  SHRINKVID_TEMP_PATH=$(mktemp -- "$OUTPUT_DIR/.shrinkvid-tmp.XXXXXXXXXX") || {
    printf '%s: error: cannot create temporary file for %s\n' "$PROGRAM" "$src" >&2
    return 1
  }

  printf '%s: converting: %s -> %s\n' "$PROGRAM" "$src" "$SHRINKVID_RESERVED_PATH"
  if ! ffmpeg -hide_banner -nostdin -loglevel error -y \
      -i "$src" \
      -map 0:v:0 -map '0:a:0?' -sn -dn \
      -vf "$filter" \
      -c:v libvpx-vp9 -crf "$CRF" -b:v 0 -deadline good -cpu-used 5 -row-mt 1 -threads 2 \
      -c:a libopus -b:a "$AUDIO_BITRATE" \
      -map_metadata -1 -map_chapters -1 -f webm "$SHRINKVID_TEMP_PATH"; then
    printf '%s: error: FFmpeg failed for: %s\n' "$PROGRAM" "$src" >&2
    return 1
  fi

  # Hard-linking the fully written temp file publishes it atomically and refuses to
  # overwrite an output created by a non-shrinkvid process. If there is a race, reserve
  # a collision-suffixed name and try again without re-encoding.
  while ! ln -- "$SHRINKVID_TEMP_PATH" "$SHRINKVID_RESERVED_PATH" 2>/dev/null; do
    if [[ -e $SHRINKVID_RESERVED_PATH || -L $SHRINKVID_RESERVED_PATH ]]; then
      rmdir -- "$SHRINKVID_LOCK_PATH" 2>/dev/null || true
      SHRINKVID_LOCK_PATH=""
      reserve_output "$stem" || {
        printf '%s: error: cannot reserve a collision-free output for %s\n' "$PROGRAM" "$src" >&2
        return 1
      }
    else
      printf '%s: error: cannot publish output: %s\n' "$PROGRAM" "$SHRINKVID_RESERVED_PATH" >&2
      return 1
    fi
  done

  rm -f -- "$SHRINKVID_TEMP_PATH"
  SHRINKVID_TEMP_PATH=""
  rmdir -- "$SHRINKVID_LOCK_PATH" 2>/dev/null || true
  SHRINKVID_LOCK_PATH=""
  printf '%s: done: %s\n' "$PROGRAM" "$SHRINKVID_RESERVED_PATH"
  return 0
}

# Bounded parallel scheduling: no more than JOBS FFmpeg processes are in flight.
declare -a PIDS=()
FAILURES=0
for src in "${VIDEO_SOURCES[@]}"; do
  convert_one "$src" &
  PIDS+=("$!")
  if ((${#PIDS[@]} >= JOBS)); then
    first_pid=${PIDS[0]}
    if wait "$first_pid"; then
      :
    else
      FAILURES=$((FAILURES + 1))
    fi
    PIDS=("${PIDS[@]:1}")
  fi
done

for pid in "${PIDS[@]}"; do
  if wait "$pid"; then
    :
  else
    FAILURES=$((FAILURES + 1))
  fi
done

SUCCESSFUL=$(find "$OUTPUT_DIR" -maxdepth 1 -type f -name '*.webm' -printf '.' 2>/dev/null | wc -c)
printf '%s: finished; valid inputs=%d, conversion failures=%d, output WebM files in target=%s\n' \
  "$PROGRAM" "${#VIDEO_SOURCES[@]}" "$FAILURES" "$SUCCESSFUL"

if (( FAILURES > 0 || INPUT_ERRORS > 0 )); then
  exit 1
fi
exit 0
