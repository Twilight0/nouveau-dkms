#!/usr/bin/env bash
#
# Automated Kernel MMIO Tracing Pipeline for NVIDIA / Nouveau Reclocking
# Supports pre-load TTY capture (--capture), optional live module unload (--unload),
# and self-cleaning next-boot one-shot capture (--arm-next-boot / --disarm).
#
set -euo pipefail

SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}")"
DRIVER="nvidia"
MODE="capture"
OUT_BASE="/var/tmp/nouveau-mmiotrace"
ALLOW_TMPFS=0
UNLOAD_EXISTING=0
DRY_RUN=0
DECODE_TRACE=0
NO_XINIT=0
FORCE_ARM=0
BUFFER_KB=32768
MAX_LOAD_WAIT=12
MAX_IDLE_WAIT=25
CUSTOM_CMD=""

MODPROBE_BLACKLIST_FILE="/etc/modprobe.d/99-nouveau-mmiotrace.conf"
SYSTEMD_UNIT_NAME="nouveau-mmiotrace-oneshot.service"
SYSTEMD_UNIT_FILE="/etc/systemd/system/${SYSTEMD_UNIT_NAME}"
STAGED_RUNNER_FILE="/etc/nouveau-mmiotrace-runner.sh"

TRACE_DIR=""
TRACE_PID=""
TRACE_ACTIVE=0
ARMED_CLEANUP_ON_RUN=0

usage() {
    cat <<'EOF'
Usage: run-mmiotrace.sh [MODE] [OPTIONS]

Modes:
  --capture             Capture mmiotrace now (default; requires GPU driver unloaded or --unload)
  --arm-next-boot       Install a self-removing next-boot oneshot systemd service + modprobe block
  --disarm              Remove any pending --arm-next-boot systemd unit and modprobe block
  --status              Check mmiotrace support, loaded GPU modules, initramfs, and armed status
  -h, --help            Show this help message

Options:
  --driver <nvidia|nouveau>   Target driver to load and trace (default: nvidia)
  --out-dir DIR               Output directory on persistent storage (default: /var/tmp/nouveau-mmiotrace)
  --allow-tmpfs               Allow writing traces to a tmpfs mount (not recommended)
  --unload                    Stop display-manager and unload currently loaded GPU modules first (TTY only)
  --buffer-kb N               tracefs ring buffer size per CPU/total in KiB (default: 32768)
  --max-load-wait N           Seconds to wait for MCLK boost during 3D load (default: 12)
  --max-idle-wait N           Seconds to wait for PowerMizer downclock after load (default: 25)
  --cmd "..."                 Custom command to run inside trace window instead of xinit+glxgears
  --no-xinit                  Skip launching X/glxgears (record module load only)
  --decode                    Also run demmt/demmio on the captured trace if installed
  --force                     Force --arm-next-boot even if initramfs contains GPU modules
  --dry-run                   Run preflight checks and print planned steps without modifying the system

Examples:
  # Check readiness on current machine:
  sudo ./tools/run-mmiotrace.sh --status

  # Capture NVIDIA 390.xx from a clean text TTY (before nvidia loads):
  sudo ./tools/run-mmiotrace.sh --capture --driver nvidia

  # Capture by stopping display-manager and unloading current GPU drivers from TTY:
  sudo ./tools/run-mmiotrace.sh --capture --driver nvidia --unload

  # Schedule a single automatic capture before DM starts on the next reboot:
  sudo ./tools/run-mmiotrace.sh --arm-next-boot --driver nvidia
EOF
}

log_info()  { printf '[*] %s\n' "$*"; }
log_ok()    { printf '[+] %s\n' "$*"; }
log_warn()  { printf '[!] %s\n' "$*" >&2; }
log_err()   { printf '[-] Error: %s\n' "$*" >&2; }

require_root() {
    if [ "${EUID}" -ne 0 ]; then
        log_err "This action requires root privileges (run with sudo)."
        exit 1
    fi
}

find_trace_dir() {
    if [ -d /sys/kernel/tracing ]; then
        TRACE_DIR="/sys/kernel/tracing"
    elif [ -d /sys/kernel/debug/tracing ]; then
        TRACE_DIR="/sys/kernel/debug/tracing"
    else
        if [ "$EUID" -eq 0 ] && [ "$DRY_RUN" -eq 0 ]; then
            mount -t tracefs nodev /sys/kernel/tracing 2>/dev/null || \
                mount -t debugfs nodev /sys/kernel/debug 2>/dev/null || true
        fi
        if [ -d /sys/kernel/tracing ]; then
            TRACE_DIR="/sys/kernel/tracing"
        elif [ -d /sys/kernel/debug/tracing ]; then
            TRACE_DIR="/sys/kernel/debug/tracing"
        else
            TRACE_DIR=""
        fi
    fi
}

check_mmiotrace_support() {
    find_trace_dir
    if [ -z "$TRACE_DIR" ] || [ ! -r "$TRACE_DIR/available_tracers" ]; then
        return 1
    fi
    grep -qw mmiotrace "$TRACE_DIR/available_tracers"
}

loaded_gpu_modules() {
    lsmod | awk '$1 ~ /^(nouveau|nvidia|nvidia_drm|nvidia_modeset|nvidia_uvm)$/ { print $1 }'
}

check_initramfs_gpu_modules() {
    local kver found=""
    kver="$(uname -r)"
    if command -v lsinitrd >/dev/null 2>&1; then
        found="$(lsinitrd 2>/dev/null | grep -E '(^|/)(nouveau|nvidia)(_drm|_modeset|_uvm)?\.ko' || true)"
    elif command -v lsinitcpio >/dev/null 2>&1; then
        local img="/boot/initramfs-${kver}.img"
        [ -f "$img" ] || img="$(ls -1 /boot/initramfs-*.img 2>/dev/null | head -n1 || true)"
        if [ -n "$img" ] && [ -r "$img" ]; then
            found="$(lsinitcpio "$img" 2>/dev/null | grep -E '(^|/)(nouveau|nvidia)(_drm|_modeset|_uvm)?\.ko' || true)"
        fi
    elif command -v lsinitramfs >/dev/null 2>&1; then
        local img="/boot/initrd.img-${kver}"
        if [ -f "$img" ] && [ -r "$img" ]; then
            found="$(lsinitramfs "$img" 2>/dev/null | grep -E '(^|/)(nouveau|nvidia)(_drm|_modeset|_uvm)?\.ko' || true)"
        fi
    fi
    printf '%s' "$found"
}

check_output_fs() {
    local dir="$1" fs_type avail_kb
    mkdir -p "$dir"
    fs_type="$(stat -f -c %T "$dir" 2>/dev/null || echo unknown)"
    if [ "$fs_type" = "tmpfs" ] && [ "$ALLOW_TMPFS" -ne 1 ]; then
        log_err "Output path '$dir' is on tmpfs (risk of OOM during large traces). Use /var/tmp or pass --allow-tmpfs."
        exit 1
    fi
    avail_kb="$(df -Pk "$dir" | awk 'NR==2 { print $4 }')"
    if [ -n "$avail_kb" ] && [ "$avail_kb" -lt 1048576 ]; then
        log_warn "Less than 1 GiB free on '$dir' (${avail_kb} KiB). Uncompressed mmiotraces can be large."
    fi
}

cleanup() {
    local rc=$?
    if [ -n "$TRACE_PID" ] && kill -0 "$TRACE_PID" 2>/dev/null; then
        kill "$TRACE_PID" 2>/dev/null || true
        wait "$TRACE_PID" 2>/dev/null || true
    fi
    if [ "$TRACE_ACTIVE" -eq 1 ] && [ -n "$TRACE_DIR" ] && [ -w "$TRACE_DIR/current_tracer" ]; then
        echo nop > "$TRACE_DIR/current_tracer" 2>/dev/null || true
        TRACE_ACTIVE=0
    fi
    if [ "$ARMED_CLEANUP_ON_RUN" -eq 1 ]; then
        rm -f "$MODPROBE_BLACKLIST_FILE" "$SYSTEMD_UNIT_FILE" "$STAGED_RUNNER_FILE"
        systemctl daemon-reload 2>/dev/null || true
    fi
    return "$rc"
}

write_marker() {
    local msg="$1"
    if [ -n "$TRACE_DIR" ] && [ -w "$TRACE_DIR/trace_marker" ]; then
        printf '%s\n' "$msg" > "$TRACE_DIR/trace_marker" 2>/dev/null || true
    fi
}

unload_gpu_modules() {
    log_info "Stopping display manager (if active) and unloading loaded GPU modules..."
    if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet display-manager 2>/dev/null; then
        systemctl stop display-manager || true
        sleep 2
    fi

    local vtcon
    for vtcon in /sys/class/vtconsole/vtcon*; do
        [ -e "$vtcon/bind" ] || continue
        if grep -qiE 'frame buffer|fbcon|drm' "$vtcon/name" 2>/dev/null; then
            echo 0 > "$vtcon/bind" 2>/dev/null || true
        fi
    done

    local mod
    for mod in nvidia_drm nvidia_modeset nvidia_uvm nvidia nouveau; do
        if lsmod | awk '{print $1}' | grep -qx "$mod"; then
            if ! modprobe -r "$mod" 2>/dev/null && ! rmmod "$mod" 2>/dev/null; then
                log_err "Failed to unload module '$mod'. Boot into text mode with blacklist args or use --arm-next-boot."
                exit 1
            fi
        fi
    done

    local remaining
    remaining="$(loaded_gpu_modules || true)"
    if [ -n "$remaining" ]; then
        log_err "GPU modules still loaded: $remaining"
        exit 1
    fi
    log_ok "All GPU modules unloaded."
}

set_trace_buffer() {
    local target_kb="$1"
    if echo "$target_kb" > "$TRACE_DIR/buffer_size_kb" 2>/dev/null; then
        return 0
    fi
    if echo 16384 > "$TRACE_DIR/buffer_size_kb" 2>/dev/null; then
        log_warn "Reduced mmiotrace buffer_size_kb to 16384."
        return 0
    fi
    log_warn "Could not adjust buffer_size_kb; continuing with kernel default."
}

build_xinit_workload() {
    local script_path="$1" work_dir="$2"
    cat > "$script_path" <<EOF
#!/bin/sh
set +e
WORK_DIR="${work_dir}"
MAX_LOAD_WAIT="${MAX_LOAD_WAIT}"
MAX_IDLE_WAIT="${MAX_IDLE_WAIT}"
TRACE_MARKER="${TRACE_DIR}/trace_marker"

mark() {
    [ -w "\$TRACE_MARKER" ] && printf '%s\n' "\$1" > "\$TRACE_MARKER" 2>/dev/null || true
}

get_mclk() {
    local m=""
    if command -v nvidia-settings >/dev/null 2>&1; then
        m="\$(nvidia-settings -q GPUCurrentClockFreqs -t 2>/dev/null | head -n1 | awk -F',' '{print \$2}' | tr -dc '0-9')"
    fi
    if [ -z "\$m" ] && command -v nvidia-smi >/dev/null 2>&1; then
        m="\$(nvidia-smi --query-gpu=clocks.mem --format=csv,noheader,nounits 2>/dev/null | head -n1 | tr -dc '0-9')"
    fi
    printf '%s' "\$m"
}

snap_clocks() {
    local out="\$1"
    : > "\$out"
    if command -v nvidia-settings >/dev/null 2>&1; then
        nvidia-settings -q GPUCurrentClockFreqs >> "\$out" 2>&1 || true
        nvidia-settings -q GPUPerfModes >> "\$out" 2>&1 || true
    fi
    if command -v nvidia-smi >/dev/null 2>&1; then
        nvidia-smi -q -d CLOCK,PERFORMANCE >> "\$out" 2>&1 || true
    fi
}

mark "MARK_IDLE_BEFORE"
snap_clocks "\${WORK_DIR}/nv_clocks_before.txt"
IDLE_MEM="\$(get_mclk)"

LOAD_BIN=""
if command -v glxgears >/dev/null 2>&1; then
    LOAD_BIN="glxgears"
elif command -v vkcube >/dev/null 2>&1; then
    LOAD_BIN="vkcube"
fi

if [ -n "\$LOAD_BIN" ]; then
    mark "MARK_START_3D_LOAD_\${LOAD_BIN}"
    __GL_SYNC_TO_VBLANK=0 "\$LOAD_BIN" >/dev/null 2>&1 &
    GPID=\$!

    i=0
    BOOSTED=0
    while [ "\$i" -lt "\$MAX_LOAD_WAIT" ]; do
        sleep 1
        i=\$((i + 1))
        CUR_MEM="\$(get_mclk)"
        if [ -n "\$IDLE_MEM" ] && [ -n "\$CUR_MEM" ] && [ "\$CUR_MEM" -gt "\$IDLE_MEM" ]; then
            mark "MARK_UPCLOCK_\${CUR_MEM}MHZ"
            BOOSTED=1
            break
        fi
        [ "\$i" -ge 5 ] && [ -z "\$IDLE_MEM" ] && break
    done
    sleep 2
    snap_clocks "\${WORK_DIR}/nv_clocks_load.txt"
    [ "\$BOOSTED" -eq 0 ] && mark "MARK_LOAD_TIMEOUT_OR_NO_CLOCK_POLL"

    kill "\$GPID" 2>/dev/null || true
    wait "\$GPID" 2>/dev/null || true
    mark "MARK_WORKLOAD_STOPPED"

    j=0
    while [ "\$j" -lt "\$MAX_IDLE_WAIT" ]; do
        sleep 1
        j=\$((j + 1))
        CUR_MEM="\$(get_mclk)"
        if [ -n "\$IDLE_MEM" ] && [ -n "\$CUR_MEM" ] && [ "\$CUR_MEM" -le "\$IDLE_MEM" ]; then
            mark "MARK_DOWNCLOCK_\${CUR_MEM}MHZ"
            break
        fi
    done
    snap_clocks "\${WORK_DIR}/nv_clocks_after.txt"
else
    mark "MARK_NO_3D_TOOL_FOUND"
    sleep 3
fi
EOF
    chmod +x "$script_path"
}

compress_file() {
    local src="$1"
    if command -v zstd >/dev/null 2>&1; then
        zstd -T0 -9 -q "$src" -o "${src}.zst" && rm -f "$src"
        printf '%s' "${src}.zst"
    elif command -v xz >/dev/null 2>&1; then
        xz -T0 -9 "$src"
        printf '%s' "${src}.xz"
    elif command -v gzip >/dev/null 2>&1; then
        gzip -9 "$src"
        printf '%s' "${src}.gz"
    else
        printf '%s' "$src"
    fi
}

create_archive() {
    local work_dir="$1" archive_base="$2"
    if command -v zstd >/dev/null 2>&1; then
        tar --zstd -cf "${archive_base}.tar.zst" -C "$(dirname "$work_dir")" "$(basename "$work_dir")"
        printf '%s' "${archive_base}.tar.zst"
    elif command -v xz >/dev/null 2>&1; then
        tar -cJf "${archive_base}.tar.xz" -C "$(dirname "$work_dir")" "$(basename "$work_dir")"
        printf '%s' "${archive_base}.tar.xz"
    else
        tar -czf "${archive_base}.tar.gz" -C "$(dirname "$work_dir")" "$(basename "$work_dir")"
        printf '%s' "${archive_base}.tar.gz"
    fi
}

cmd_status() {
    local loaded initramfs_mods
    echo "=== nouveau-dkms mmiotrace pipeline status ==="
    echo "Kernel:           $(uname -r)"
    if check_mmiotrace_support; then
        echo "CONFIG_MMIOTRACE: supported ($TRACE_DIR)"
    else
        if [ "${EUID}" -ne 0 ]; then
            echo "CONFIG_MMIOTRACE: unknown as non-root (run with sudo to inspect tracefs)"
        else
            echo "CONFIG_MMIOTRACE: NOT AVAILABLE"
        fi
    fi

    if modinfo -n "$DRIVER" >/dev/null 2>&1; then
        echo "Target driver:    $DRIVER (version: $(modinfo -F version "$DRIVER" 2>/dev/null || echo unknown))"
    else
        echo "Target driver:    $DRIVER (NOT FOUND for kernel $(uname -r))"
    fi

    loaded="$(loaded_gpu_modules | tr '\n' ' ')"
    echo "Loaded GPU mods:  ${loaded:-none}"

    initramfs_mods="$(check_initramfs_gpu_modules || true)"
    if [ -n "$initramfs_mods" ]; then
        echo "Initramfs GPU:    PRESENT (requires kernel cmdline modprobe.blacklist=... for next-boot capture)"
    else
        echo "Initramfs GPU:    none detected (or checker unavailable)"
    fi

    if [ -e "$SYSTEMD_UNIT_FILE" ] || [ -e "$MODPROBE_BLACKLIST_FILE" ]; then
        echo "Next-boot armed:  YES ($SYSTEMD_UNIT_FILE)"
    else
        echo "Next-boot armed:  no"
    fi

    echo "Tools:"
    local t
    for t in xinit glxgears vkcube nvidia-settings nvidia-smi zstd xz gzip demmio demmt; do
        printf '  %-16s %s\n' "$t" "$(command -v "$t" 2>/dev/null || echo missing)"
    done
}

cmd_disarm() {
    require_root
    if [ "$DRY_RUN" -eq 1 ]; then
        log_info "[dry-run] Would disable $SYSTEMD_UNIT_NAME and remove $MODPROBE_BLACKLIST_FILE / $SYSTEMD_UNIT_FILE."
        return 0
    fi
    systemctl disable "$SYSTEMD_UNIT_NAME" 2>/dev/null || true
    rm -f "$SYSTEMD_UNIT_FILE" "$MODPROBE_BLACKLIST_FILE" "$STAGED_RUNNER_FILE"
    systemctl daemon-reload
    log_ok "Disarmed next-boot mmiotrace capture and removed temporary modprobe block."
}

cmd_arm_next_boot() {
    require_root
    if ! check_mmiotrace_support; then
        log_err "Kernel $(uname -r) does not expose mmiotrace in tracefs."
        exit 1
    fi
    if ! modinfo -n "$DRIVER" >/dev/null 2>&1; then
        log_err "Driver '$DRIVER' is not installed for kernel $(uname -r)."
        exit 1
    fi
    check_output_fs "$OUT_BASE"

    local initramfs_mods
    initramfs_mods="$(check_initramfs_gpu_modules || true)"
    if [ -n "$initramfs_mods" ]; then
        log_warn "GPU module(s) detected in initramfs:"
        printf '%s\n' "$initramfs_mods" | sed 's/^/  /' >&2
        log_warn "For next-boot capture to succeed before ioremap(), append to bootloader kernel cmdline once:"
        log_warn "  modprobe.blacklist=nouveau,nvidia,nvidia_drm,nvidia_modeset,nvidia_uvm"
        if [ "$FORCE_ARM" -ne 1 ]; then
            log_warn "Proceeding to arm the oneshot service (re-run with --disarm to cancel)."
        fi
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
        log_info "[dry-run] Would stage $STAGED_RUNNER_FILE, write $MODPROBE_BLACKLIST_FILE, and enable $SYSTEMD_UNIT_NAME -> $STAGED_RUNNER_FILE --capture --driver $DRIVER --out-dir $OUT_BASE --unload --oneshot-cleanup"
        return 0
    fi

    install -m 0755 "$SCRIPT_PATH" "$STAGED_RUNNER_FILE"

    cat > "$MODPROBE_BLACKLIST_FILE" <<'EOF'
# Temporary block created by nouveau-dkms tools/run-mmiotrace.sh --arm-next-boot
install nouveau /bin/false
install nvidia /bin/false
install nvidia_drm /bin/false
install nvidia_modeset /bin/false
install nvidia_uvm /bin/false
EOF

    cat > "$SYSTEMD_UNIT_FILE" <<EOF
[Unit]
Description=Nouveau DKMS Automated MMIO Trace Oneshot Capture
DefaultDependencies=no
After=systemd-modules-load.service systemd-udev-settle.service local-fs.target
Before=display-manager.service systemd-user-sessions.service getty@tty1.service

[Service]
Type=oneshot
StandardOutput=journal+console
StandardError=journal+console
ExecStart=/usr/bin/env bash "${STAGED_RUNNER_FILE}" --capture --driver "${DRIVER}" --out-dir "${OUT_BASE}" --unload --oneshot-cleanup

[Install]
WantedBy=multi-user.target
EOF

    systemctl daemon-reload
    systemctl enable "$SYSTEMD_UNIT_NAME"
    log_ok "Armed next-boot mmiotrace capture for driver '$DRIVER'."
    log_info "Output bundle will be written under: $OUT_BASE"
    log_info "Reboot cleanly now; the service self-removes on completion (or cancel with --disarm)."
}

cmd_capture() {
    require_root
    trap cleanup EXIT

    if ! check_mmiotrace_support; then
        log_err "Kernel $(uname -r) does not support CONFIG_MMIOTRACE."
        exit 1
    fi
    if ! modinfo -n "$DRIVER" >/dev/null 2>&1; then
        log_err "Driver module '$DRIVER' not found for kernel $(uname -r)."
        exit 1
    fi
    check_output_fs "$OUT_BASE"

    if [ "$ARMED_CLEANUP_ON_RUN" -eq 1 ] && [ "$DRY_RUN" -eq 0 ]; then
        # Remove temporary install=/bin/false BEFORE attempting modprobe!
        rm -f "$MODPROBE_BLACKLIST_FILE"
        systemctl disable "$SYSTEMD_UNIT_NAME" 2>/dev/null || true
    fi

    local loaded
    loaded="$(loaded_gpu_modules || true)"
    if [ -n "$loaded" ]; then
        if [ "$UNLOAD_EXISTING" -eq 1 ]; then
            if [ "$DRY_RUN" -eq 1 ]; then
                log_info "[dry-run] Would stop display-manager and unload: $(echo "$loaded" | tr '\n' ' ')"
            else
                unload_gpu_modules
            fi
        else
            log_err "GPU module(s) already loaded: $(echo "$loaded" | tr '\n' ' ')"
            log_err "mmiotrace only captures ioremap() calls made AFTER activation."
            log_err "Re-run from a text TTY with --unload, or schedule --arm-next-boot."
            exit 1
        fi
    fi

    local stamp drv_ver pci_id work_dir raw_trace archive_path
    stamp="$(date +%Y%m%d-%H%M%S)"
    drv_ver="$(modinfo -F version "$DRIVER" 2>/dev/null || echo unknown)"
    pci_id="$(lspci -d 10de: -nn 2>/dev/null | head -n1 | grep -oE '\[10de:[0-9a-fA-F]{4}\]' | tr -d '[]' | tr ':' '_' || echo 10de)"
    work_dir="${OUT_BASE}/capture_${DRIVER}_${pci_id}_${stamp}"
    raw_trace="${work_dir}/mmiotrace.raw"

    if [ "$DRY_RUN" -eq 1 ]; then
        log_info "[dry-run] Would prepare output dir: $work_dir"
        log_info "[dry-run] Would enable mmiotrace ($TRACE_DIR), load $DRIVER ($drv_ver), run workload (no_xinit=$NO_XINIT), verify MMIO reads/writes, and archive bundle."
        return 0
    fi

    mkdir -p "$work_dir"
    log_info "Preparing tracefs ($TRACE_DIR) and enabling mmiotrace..."
    echo nop > "$TRACE_DIR/current_tracer"
    : > "$TRACE_DIR/trace" 2>/dev/null || true
    set_trace_buffer "$BUFFER_KB"
    echo mmiotrace > "$TRACE_DIR/current_tracer"
    TRACE_ACTIVE=1

    cat "$TRACE_DIR/trace_pipe" > "$raw_trace" &
    TRACE_PID=$!
    sleep 0.2

    write_marker "MARK_MODPROBE_${DRIVER}"
    log_info "Loading '$DRIVER' ($drv_ver)..."
    modprobe "$DRIVER"
    if [ "$DRIVER" = "nvidia" ]; then
        modprobe nvidia_modeset 2>/dev/null || true
    fi

    if [ -n "$CUSTOM_CMD" ]; then
        write_marker "MARK_CUSTOM_CMD_START"
        log_info "Running custom workload..."
        bash -c "$CUSTOM_CMD" || log_warn "Custom workload exited non-zero."
        write_marker "MARK_CUSTOM_CMD_END"
    elif [ "$NO_XINIT" -eq 0 ]; then
        if command -v xinit >/dev/null 2>&1; then
            local workload_sh="${work_dir}/workload.sh"
            build_xinit_workload "$workload_sh" "$work_dir"
            write_marker "MARK_START_XINIT"
            log_info "Launching minimal X11 reclock workload (idle -> 3D load -> idle)..."
            xinit "$workload_sh" -- :0 -nolisten tcp >/dev/null 2>&1 || \
                log_warn "xinit session returned non-zero (check Xorg log / permissions)."
            rm -f "$workload_sh"
            write_marker "MARK_STOP_XINIT"
        else
            log_warn "xinit not installed; sleeping 2s after module probe."
            sleep 2
        fi
    else
        sleep 2
    fi

    log_info "Stopping mmiotrace and restoring CPU cores..."
    if [ -n "$TRACE_PID" ] && kill -0 "$TRACE_PID" 2>/dev/null; then
        kill "$TRACE_PID" 2>/dev/null || true
        wait "$TRACE_PID" 2>/dev/null || true
    fi
    TRACE_PID=""
    echo nop > "$TRACE_DIR/current_tracer"
    TRACE_ACTIVE=0

    local mmio_hits
    mmio_hits="$(grep -cE '^(R|W) ' "$raw_trace" || true)"
    {
        echo "timestamp=$(date -Is)"
        echo "kernel=$(uname -r)"
        echo "driver=${DRIVER}"
        echo "driver_version=${drv_ver}"
        echo "pci_device=${pci_id}"
        echo "mmio_rw_lines=${mmio_hits}"
        lspci -nn | grep -i nvidia || true
    } > "${work_dir}/manifest.txt"

    if [ -r /sys/kernel/debug/dri/0/vbios.rom ]; then
        cp /sys/kernel/debug/dri/0/vbios.rom "${work_dir}/vbios.rom" 2>/dev/null || true
    fi
    dmesg | grep -iE 'nvidia|nvrm|nouveau|mmiotrace' | tail -n 200 > "${work_dir}/dmesg_gpu.txt" 2>/dev/null || true

    if [ "$DECODE_TRACE" -eq 1 ]; then
        # Kernel mmiotrace output is the textual 'addr: old -> new' format,
        # which demmio parses (with rnndb register names).  demmt decodes the
        # binary Valgrind-MMT format instead, so it must only be a last resort.
        if command -v demmio >/dev/null 2>&1; then
            log_info "Decoding kernel mmiotrace with demmio..."
            demmio -f "$raw_trace" > "${work_dir}/mmiotrace_decoded.txt" 2>/dev/null || true
        elif command -v demmt >/dev/null 2>&1; then
            log_info "demmio missing; trying demmt (Valgrind-MMT decoder)..."
            demmt -l "$raw_trace" > "${work_dir}/mmiotrace_decoded.txt" 2>/dev/null || true
        fi
    fi

    compress_file "$raw_trace" >/dev/null
    archive_path="$(create_archive "$work_dir" "${OUT_BASE}/mmiotrace_${DRIVER}_${pci_id}_${stamp}")"

    if [ -n "${SUDO_UID:-}" ] && [ -n "${SUDO_GID:-}" ]; then
        chown -R "${SUDO_UID}:${SUDO_GID}" "$work_dir" "$archive_path" 2>/dev/null || true
    fi

    if [ "${mmio_hits:-0}" -eq 0 ]; then
        log_warn "Trace finished, but 0 MMIO R/W lines were captured! Check dmesg_gpu.txt / manifest.txt."
    else
        log_ok "Captured ${mmio_hits} MMIO read/write events."
    fi
    log_ok "Saved archive: $archive_path"
}

while [ $# -gt 0 ]; do
    case "$1" in
        --capture)         MODE="capture" ;;
        --arm-next-boot)   MODE="arm" ;;
        --disarm)          MODE="disarm" ;;
        --status)          MODE="status" ;;
        --driver)
            DRIVER="${2:-}"
            [ -n "$DRIVER" ] || { log_err "--driver requires an argument"; exit 1; }
            shift ;;
        --out-dir)
            OUT_BASE="${2:-}"
            [ -n "$OUT_BASE" ] || { log_err "--out-dir requires an argument"; exit 1; }
            shift ;;
        --buffer-kb)
            BUFFER_KB="${2:-}"
            shift ;;
        --max-load-wait)
            MAX_LOAD_WAIT="${2:-}"
            shift ;;
        --max-idle-wait)
            MAX_IDLE_WAIT="${2:-}"
            shift ;;
        --cmd)
            CUSTOM_CMD="${2:-}"
            shift ;;
        --unload)          UNLOAD_EXISTING=1 ;;
        --allow-tmpfs)     ALLOW_TMPFS=1 ;;
        --no-xinit)        NO_XINIT=1 ;;
        --decode)          DECODE_TRACE=1 ;;
        --force)           FORCE_ARM=1 ;;
        --dry-run)         DRY_RUN=1 ;;
        --oneshot-cleanup) ARMED_CLEANUP_ON_RUN=1 ;;
        -h|--help)
            usage
            exit 0 ;;
        *)
            log_err "Unknown argument: $1"
            usage
            exit 1 ;;
    esac
    shift
done

case "$DRIVER" in
    nvidia|nouveau) ;;
    *)
        log_err "Unsupported --driver '$DRIVER' (expected 'nvidia' or 'nouveau')."
        exit 1 ;;
esac

case "$MODE" in
    status)  cmd_status ;;
    arm)     cmd_arm_next_boot ;;
    disarm)  cmd_disarm ;;
    capture) cmd_capture ;;
esac
