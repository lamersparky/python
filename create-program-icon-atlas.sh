#!/usr/bin/env bash
set -Eeuo pipefail

OUT_ROOT="$HOME/system-program-icon-atlas"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT_ROOT"
RUN_DIR="$(mktemp -d "$OUT_ROOT/run-$STAMP-XXXXXX")"
ICONS_DIR="$RUN_DIR/icons"
SHEETS_DIR="$RUN_DIR/sheets"
mkdir -p "$ICONS_DIR" "$SHEETS_DIR"

# ImageMagick 7 or 6 compatibility.
if command -v magick >/dev/null 2>&1; then
    IM=(magick)
    MONTAGE=(magick montage)
elif command -v convert >/dev/null 2>&1 && command -v montage >/dev/null 2>&1; then
    IM=(convert)
    MONTAGE=(montage)
else
    echo "ERROR: ImageMagick is required."
    echo "Install with: sudo apt install imagemagick librsvg2-bin"
    exit 1
fi

CANDIDATES="$RUN_DIR/candidates.nul"
MANIFEST="$RUN_DIR/manifest.tsv"
SCAN_ERRORS="$RUN_DIR/scan-errors.log"
CONVERT_ERRORS="$RUN_DIR/convert-errors.log"
: > "$CANDIDATES"
: > "$SCAN_ERRORS"
: > "$CONVERT_ERRORS"
printf 'tile\toriginal_file\n' > "$MANIFEST"

declare -A APP_ICON_NAMES=()
declare -A SEEN_FILES=()

# Keep roots distinct when multiple paths resolve to the same directory.
DESKTOP_DIRS=()
ICON_DIRS=()
PIXMAP_DIRS=()
add_root() {
    local target="$1" kind="$2" resolved
    [[ -d "$target" ]] || return 0
    resolved="$(realpath -e -- "$target" 2>/dev/null)" || return 0
    case "$kind" in
        desktop) DESKTOP_DIRS+=("$resolved") ;;
        icons)   ICON_DIRS+=("$resolved") ;;
        pixmaps) PIXMAP_DIRS+=("$resolved") ;;
    esac
}

for dir in \
    /usr/share/applications \
    /usr/local/share/applications \
    "$HOME/.local/share/applications" \
    /var/lib/flatpak/exports/share/applications \
    /usr/share/flatpak/exports/share/applications \
    "$HOME/.local/share/flatpak/exports/share/applications" \
    /var/lib/snapd/desktop/applications; do
    add_root "$dir" desktop
done

for dir in \
    /usr/share/icons \
    /usr/local/share/icons \
    "$HOME/.local/share/icons" \
    "$HOME/.icons" \
    /var/lib/flatpak/exports/share/icons \
    /usr/share/flatpak/exports/share/icons \
    "$HOME/.local/share/flatpak/exports/share/icons" \
    /var/lib/snapd/desktop/icons; do
    add_root "$dir" icons
done

for dir in \
    /usr/share/pixmaps \
    /usr/local/share/pixmaps \
    "$HOME/.local/share/pixmaps"; do
    add_root "$dir" pixmaps
done

append_candidate() {
    local path="$1" resolved
    [[ -f "$path" ]] || return 0
    resolved="$(realpath -e -- "$path" 2>/dev/null)" || return 0
    [[ -n "${SEEN_FILES[$resolved]+x}" ]] && return 0
    SEEN_FILES["$resolved"]=1
    printf '%s\0' "$resolved" >> "$CANDIDATES"
}

TOTAL_DESKTOP_DIRS=${#DESKTOP_DIRS[@]}
TOTAL_ICON_DIRS=${#ICON_DIRS[@]}
TOTAL_PIXMAP_DIRS=${#PIXMAP_DIRS[@]}

printf 'LAMER PROGRAM ICON ATLAS\n'
printf 'Output: %s\n\n' "$RUN_DIR"
printf 'PHASE 1/3: DISCOVERING INSTALLED APPLICATIONS\n'

DESKTOP_COUNT=0
REFERENCE_COUNT=0

for root_index in "${!DESKTOP_DIRS[@]}"; do
    root="${DESKTOP_DIRS[$root_index]}"
    root_number=$((root_index + 1))
    printf '\nReading launcher directory %d/%d: %s\n' \
        "$root_number" "$TOTAL_DESKTOP_DIRS" "$root"

    while IFS= read -r -d '' desktop; do
        DESKTOP_COUNT=$((DESKTOP_COUNT + 1))
        icon="$(awk '
            /^\[Desktop Entry\]$/ { in_entry=1; next }
            /^\[/ { in_entry=0 }
            in_entry && /^Icon=/ {
                sub(/^Icon=/, "")
                sub(/\r$/, "")
                print
                exit
            }
        ' "$desktop" 2>/dev/null || true)"

        if [[ -n "$icon" ]]; then
            APP_ICON_NAMES["$icon"]=1
            base="${icon##*/}"
            APP_ICON_NAMES["$base"]=1
            if [[ "$base" == *.* ]]; then
                APP_ICON_NAMES["${base%.*}"]=1
            fi
            if [[ "$icon" == /* && -f "$icon" ]]; then
                before="${#SEEN_FILES[@]}"
                append_candidate "$icon"
                after="${#SEEN_FILES[@]}"
                (( after > before )) && REFERENCE_COUNT=$((REFERENCE_COUNT + 1))
            fi
        fi

        printf '\r[━━━━━─────────────] LAUNCHERS %d | icons referenced %d | %-24.24s' \
            "$DESKTOP_COUNT" "$REFERENCE_COUNT" "${desktop##*/}" >&2
    done < <(find "$root" -type f -name '*.desktop' -print0 2>> "$SCAN_ERRORS")
done
printf '\nLaunchers inspected: %d\nDistinct icon names: %d\n' \
    "$DESKTOP_COUNT" "${#APP_ICON_NAMES[@]}"

printf '\nPHASE 1B/3: FINDING APPLICATION-THEME ICONS\n'
THEME_MATCHED=0

for root_index in "${!ICON_DIRS[@]}"; do
    root="${ICON_DIRS[$root_index]}"
    root_number=$((root_index + 1))
    printf '\nScanning application icon directory %d/%d: %s\n' \
        "$root_number" "$TOTAL_ICON_DIRS" "$root"

    while IFS= read -r -d '' file; do
        before="${#SEEN_FILES[@]}"
        append_candidate "$file"
        after="${#SEEN_FILES[@]}"
        if (( after > before )); then
            THEME_MATCHED=$((THEME_MATCHED + 1))
        fi
        printf '\r[━━━━━─────────────] ROOT %d/%d | app icons %d | %-24.24s' \
            "$root_number" "$TOTAL_ICON_DIRS" "$THEME_MATCHED" "${file##*/}" >&2
    done < <(
        find "$root" -type f -path '*/apps/*' \( \
            -iname '*.png' -o -iname '*.svg' -o -iname '*.xpm' -o \
            -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.webp' -o \
            -iname '*.bmp' -o -iname '*.gif' -o -iname '*.ico' -o \
            -iname '*.tif' -o -iname '*.tiff' -o -iname '*.avif' \
        \) -print0 2>> "$SCAN_ERRORS"
    )
done
printf '\nApplication-theme icon files found: %d\n' "$THEME_MATCHED"

printf '\nPHASE 1C/3: MATCHING LEGACY PIXMAPS TO LAUNCHERS\n'
PIXMAP_MATCHED=0

for root_index in "${!PIXMAP_DIRS[@]}"; do
    root="${PIXMAP_DIRS[$root_index]}"
    root_number=$((root_index + 1))
    printf '\nMatching pixmaps directory %d/%d: %s\n' \
        "$root_number" "$TOTAL_PIXMAP_DIRS" "$root"

    while IFS= read -r -d '' file; do
        base="${file##*/}"
        stem="$base"
        [[ "$base" == *.* ]] && stem="${base%.*}"

        if [[ -n "${APP_ICON_NAMES[$base]+x}" || -n "${APP_ICON_NAMES[$stem]+x}" ]]; then
            before="${#SEEN_FILES[@]}"
            append_candidate "$file"
            after="${#SEEN_FILES[@]}"
            if (( after > before )); then
                PIXMAP_MATCHED=$((PIXMAP_MATCHED + 1))
            fi
        fi

        printf '\r[━━━━━─────────────] PIXMAPS %d | matched %d | %-24.24s' \
            "$root_number" "$PIXMAP_MATCHED" "$base" >&2
    done < <(
        find "$root" -type f \( \
            -iname '*.png' -o -iname '*.svg' -o -iname '*.xpm' -o \
            -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.webp' -o \
            -iname '*.bmp' -o -iname '*.gif' -o -iname '*.ico' -o \
            -iname '*.tif' -o -iname '*.tiff' -o -iname '*.avif' \
        \) -print0 2>> "$SCAN_ERRORS"
    )
done

TOTAL="$(tr -cd '\0' < "$CANDIDATES" | wc -c)"
TOTAL="${TOTAL//[[:space:]]/}"
printf '\n\nDiscovery complete.\n'
printf 'Launchers inspected: %d\n' "$DESKTOP_COUNT"
printf 'Theme app icons:     %d\n' "$THEME_MATCHED"
printf 'Matched pixmaps:     %d\n' "$PIXMAP_MATCHED"
printf 'Total unique files:  %d\n\n' "$TOTAL"

if (( TOTAL == 0 )); then
    echo 'No application icons were found.'
    exit 0
fi

printf 'PHASE 2/3: RENDERING ICON TILES\n'
DONE=0
SUCCESS=0
FAILED=0
THUMBS=()

while IFS= read -r -d '' path; do
    DONE=$((DONE + 1))
    printf -v ID '%06d' "$DONE"
    tile="$ICONS_DIR/$ID.png"

    label="${path##*/}"
    label="${label//$'\n'/ }"
    label="${label//$'\r'/ }"
    label="${label//$'\t'/ }"
    label="${label:0:20}"

    if "${IM[@]}" -density 144 "$path[0]" \
        -thumbnail '104x104' \
        -background '#292929' -alpha remove -alpha off \
        -gravity center -extent 120x120 \
        -gravity south -splice 0x22 \
        -fill white -font DejaVu-Sans -pointsize 8 \
        -gravity south -annotate +0+5 "$label" \
        -strip "$tile" 2>> "$CONVERT_ERRORS"; then
        SUCCESS=$((SUCCESS + 1))
        THUMBS+=("$tile")
        printf '%s\t%q\n' "$ID" "$path" >> "$MANIFEST"
    else
        FAILED=$((FAILED + 1))
    fi

    PCT=$((DONE * 100 / TOTAL))
    printf '\r[━━━━━─────────────] %6d/%-6d (%3d%%) | made: %-5d | skipped: %-5d | %-20.20s' \
        "$DONE" "$TOTAL" "$PCT" "$SUCCESS" "$FAILED" "$label" >&2
done < "$CANDIDATES"
printf '\n\n'

if (( SUCCESS == 0 )); then
    echo 'No icon previews could be rendered.'
    exit 1
fi

printf 'PHASE 3/3: BUILDING CONTACT SHEETS\n'
SHEET_TOTAL=$(( (SUCCESS + 99) / 100 ))
SHEET_DONE=0
BATCH=()

make_sheet() {
    SHEET_DONE=$((SHEET_DONE + 1))
    printf -v NUMBER '%03d' "$SHEET_DONE"
    output="$SHEETS_DIR/program-icons-$NUMBER.png"

    printf '\nBuilding sheet %d/%d (%d icons)...\n' \
        "$SHEET_DONE" "$SHEET_TOTAL" "${#BATCH[@]}"

    "${MONTAGE[@]}" "${BATCH[@]}" \
        -background '#292929' \
        -tile 10x -geometry +4+4 -quality 95 \
        "$output"

    PCT=$((SHEET_DONE * 100 / SHEET_TOTAL))
    printf '\r[━━━━━─────────────] %d/%d sheets (%3d%%)' \
        "$SHEET_DONE" "$SHEET_TOTAL" "$PCT" >&2
    printf '\nCreated: %s\n' "$output"
    BATCH=()
}

for tile in "${THUMBS[@]}"; do
    BATCH+=("$tile")
    if ((${#BATCH[@]} == 100)); then
        make_sheet
    fi
done

if ((${#BATCH[@]} > 0)); then
    make_sheet
fi

printf '\n==========================================\n'
printf '       LAMER PROGRAM ICON ATLAS\n'
printf '==========================================\n'
printf 'Launchers inspected: %d\n' "$DESKTOP_COUNT"
printf 'Unique icon files:   %d\n' "$TOTAL"
printf 'Successfully made:   %d\n' "$SUCCESS"
printf 'Skipped:             %d\n' "$FAILED"
printf 'Sheets created:      %d\n' "$SHEET_DONE"
printf 'Maximum per sheet:   100\n'
printf '==========================================\n'
printf 'SHEETS:   %s\n' "$SHEETS_DIR"
printf 'ICONS:    %s\n' "$ICONS_DIR"
printf 'MANIFEST: %s\n' "$MANIFEST"
printf 'RUN:      %s\n' "$RUN_DIR"
[[ -s "$SCAN_ERRORS" ]] && printf 'SCAN WARNINGS: %s\n' "$SCAN_ERRORS"
[[ -s "$CONVERT_ERRORS" ]] && printf 'IMAGE WARNINGS: %s\n' "$CONVERT_ERRORS"
