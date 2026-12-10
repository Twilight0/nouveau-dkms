#!/usr/bin/env bash
#
# A/B NVK image compression with vkmark (Vulkan).
#
#   mesa/tools/ab-compression.sh
#   DURATION=20 SIZE=1280x720 mesa/tools/ab-compression.sh
#
# Requires a staged Mesa with NVK (vulkan-drivers=nouveau, Rust toolchain) and
# the matching nouveau ICD.  Override the ICD with VK_ICD=/path/to/icd.json.
#
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MESA="$REPO/scratch/mesa-install/usr/lib"

if [ -n "${VK_ICD:-}" ]; then
    ICD="$VK_ICD"
elif [ -f "$MESA/libvulkan_nouveau.so" ]; then
    # The installed ICD points at /usr/lib; generate one for the staged build.
    ICD="$REPO/scratch/nvk-staged-icd.json"
    cat > "$ICD" <<EOF
{
    "ICD": {
        "api_version": "1.4.363",
        "library_arch": "64",
        "library_path": "$MESA/libvulkan_nouveau.so"
    },
    "file_format_version": "1.0.1"
}
EOF
else
    ICD="$REPO/scratch/mesa-install/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json"
fi

if [ ! -f "$ICD" ]; then
    for cand in \
        "$REPO/scratch/mesa-install/usr/share/vulkan/icd.d/nouveau_icd.json" \
        /usr/share/vulkan/icd.d/nouveau_icd.x86_64.json \
        /usr/share/vulkan/icd.d/nouveau_icd.json; do
        [ -f "$cand" ] && { ICD="$cand"; break; }
    done
fi
if [ ! -f "$ICD" ]; then
    echo "no NVK ICD found; set VK_ICD=/path/to/nouveau_icd.json" >&2
    exit 2
fi

export LD_LIBRARY_PATH="$MESA${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export VK_DRIVER_FILES="$ICD"
export VK_ICD_FILENAMES="$ICD"
export DISPLAY="${DISPLAY:-:0}"
unset WAYLAND_DISPLAY

DURATION="${DURATION:-10}"
SIZE="${SIZE:-1920x1080}"
SCENES=(texture cube shading effect2d)
STAMP="$(date +%Y%m%d-%H%M%S)"
ROOT="$REPO/scratch/bench/nvk-ab-$STAMP"
mkdir -p "$ROOT"

echo "[*] ICD: $ICD"

run_one() {
    local mode="$1" iter="$2"
    local dir="$ROOT/$mode-$iter"
    local log="$dir/vkmark.log"
    mkdir -p "$dir"

    local -a args=(--winsys xcb -s "$SIZE" --present-mode immediate)
    local s
    for s in "${SCENES[@]}"; do
        args+=(-b "$s:duration=$DURATION")
    done

    echo "[*] $mode run $iter @ $SIZE, ${DURATION}s/scene"
    if [ "$mode" = off ]; then
        NVK_DEBUG=no_compression vkmark "${args[@]}" >"$log" 2>&1
    else
        env -u NVK_DEBUG vkmark "${args[@]}" >"$log" 2>&1
    fi
    local rc=$?

    local score device
    score="$(sed -n 's/^.*vkmark Score: *//p' "$log" | tail -1)"
    device="$(sed -n 's/^ *Device Name: *//p' "$log" | head -1)"
    echo "    exit=$rc device=${device:-?} score=${score:-?}"
    printf '%s %s %s\n' "$mode" "$iter" "${score:-0}" >> "$ROOT/scores.txt"
}

for i in 1 2; do
    run_one off "$i"
    run_one on  "$i"
done

echo
echo "results: $ROOT"
awk '
    $1 == "off" { off += $3; noff++ }
    $1 == "on"  { on  += $3; non++  }
    END {
        if (!noff || !non) exit
        printf "off  mean %.1f  (%d runs)\n", off / noff, noff
        printf "on   mean %.1f  (%d runs)\n", on / non, non
        printf "delta %+.2f%%\n", 100.0 * (on / non - off / noff) / (off / noff)
    }
' "$ROOT/scores.txt"
