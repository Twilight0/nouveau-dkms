#!/usr/bin/env bash
# Reload the installed nouveau kernel module (optionally tearing down and
# resuming the desktop session so module option changes take effect without
# a full reboot).
#
# Usage:
#   reload_nouveau.sh                  Simple VT-only reload (fails if DRM in use)
#   reload_nouveau.sh -d | --desktop   Stop desktop/DRM, reload nouveau, resume desktop
#   reload_nouveau.sh -d --vt 3 -- 'config=NvFermiMemReclock=true,NvFermiPcieScaling=false'
#   reload_nouveau.sh -h | --help      Show this help
set -euo pipefail

VT_NUM=3
DESKTOP_MODE=0
IN_DETACHED=0
MODPROBE_ARGS=""

usage() {
  sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -d|--desktop|--return-desktop) DESKTOP_MODE=1; shift ;;
    --vt)                          VT_NUM="${2:?--vt requires a number}"; shift 2 ;;
    --modprobe-args)               MODPROBE_ARGS="${2:?--modprobe-args requires a string}"; shift 2 ;;
    --_detached)                   IN_DETACHED=1; shift ;;
    -h|--help)                     usage ;;
    --)                            shift; MODPROBE_ARGS="$*"; break ;;
    *)                             echo "Unknown option: $1" >&2; usage ;;
  esac
done

bind_vtcon() {
  local val="$1"
  for vt in /sys/class/vtconsole/vtcon*; do
    [[ -e "$vt/bind" ]] && echo "$val" | sudo tee "$vt/bind" >/dev/null || true
  done
}

# Simple mode (original behavior)
if [[ "$DESKTOP_MODE" -eq 0 ]]; then
  bind_vtcon 0
  sudo modprobe -r nouveau
  if [[ -n "$MODPROBE_ARGS" ]]; then
    # shellcheck disable=SC2086
    sudo modprobe nouveau $MODPROBE_ARGS
  else
    sudo modprobe nouveau
  fi
  bind_vtcon 1
  echo "nouveau reloaded."
  exit 0
fi

# Desktop mode: detach to a VT so stopping Wayland/X11 does not kill this script.
CURRENT_TTY="$(tty 2>/dev/null || echo "")"
if [[ "$IN_DETACHED" -eq 0 ]] && [[ ! "$CURRENT_TTY" =~ ^/dev/tty[0-9]+$ || -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
  echo "[*] Detaching reload job to /dev/tty${VT_NUM} via systemd-run..."
  sudo -v || exit 1
  ARGS=("$(realpath "${BASH_SOURCE[0]}")" --_detached --desktop --vt "$VT_NUM")
  [[ -n "$MODPROBE_ARGS" ]] && ARGS+=(--modprobe-args "$MODPROBE_ARGS")
  exec sudo systemd-run --unit="nouveau-reload-$(date +%s)" --wait \
    -p "StandardInput=tty" -p "StandardOutput=tty" -p "StandardError=tty" \
    -p "TTYPath=/dev/tty${VT_NUM}" -p "TTYReset=yes" -p "TTYVHangup=yes" \
    -- "${ARGS[@]}"
fi

chvt "$VT_NUM" 2>/dev/null || true

DYNCLOCK_WAS_ACTIVE=0
if systemctl is-active --quiet nouveau-dynclockd.service 2>/dev/null; then
  DYNCLOCK_WAS_ACTIVE=1
  echo "[*] Stopping nouveau-dynclockd.service..."
  systemctl stop nouveau-dynclockd.service || true
fi

DM_SERVICE=""
for svc in display-manager.service lightdm.service sddm.service gdm.service greetd.service ly.service; do
  if systemctl is-active --quiet "$svc" 2>/dev/null; then
    DM_SERVICE="$svc"
    break
  fi
done

GETTY_TTY1_ACTIVE=0
if [[ -z "$DM_SERVICE" ]] && systemctl is-active --quiet getty@tty1.service 2>/dev/null; then
  GETTY_TTY1_ACTIVE=1
fi

if [[ -n "$DM_SERVICE" ]]; then
  echo "[*] Stopping ${DM_SERVICE}..."
  systemctl stop "$DM_SERVICE" || true
  chvt "$VT_NUM" 2>/dev/null || true
elif [[ "$GETTY_TTY1_ACTIVE" -eq 1 ]]; then
  echo "[*] Stopping getty@tty1.service..."
  systemctl stop getty@tty1.service || true
  chvt "$VT_NUM" 2>/dev/null || true
fi

kill_dri_holders() {
  local sig="$1"
  python3 - "$sig" <<'PYEOF'
import os, sys
sig = int(sys.argv[1])
me = os.getpid()
for entry in os.listdir("/proc"):
    if not entry.isdigit():
        continue
    pid = int(entry)
    if pid in (1, me):
        continue
    try:
        comm = open(f"/proc/{pid}/comm").read().strip()
        if comm in ("systemd", "systemd-logind"):
            continue
        for fd in os.listdir(f"/proc/{pid}/fd"):
            target = os.readlink(f"/proc/{pid}/fd/{fd}")
            if target.startswith("/dev/dri/card") or target.startswith("/dev/dri/renderD"):
                os.kill(pid, sig)
                break
    except OSError:
        continue
PYEOF
}

kill_dri_holders 15
sleep 1.5
kill_dri_holders 9
sleep 0.5

echo "[*] Unbinding vtconsole and reloading nouveau..."
bind_vtcon 0
modprobe -r nouveau
if [[ -n "$MODPROBE_ARGS" ]]; then
  # shellcheck disable=SC2086
  modprobe nouveau $MODPROBE_ARGS
else
  modprobe nouveau
fi
bind_vtcon 1

if [[ "$DYNCLOCK_WAS_ACTIVE" -eq 1 ]]; then
  echo "[*] Starting nouveau-dynclockd.service..."
  systemctl start nouveau-dynclockd.service || true
fi

if [[ -n "$DM_SERVICE" ]]; then
  echo "[*] Resuming ${DM_SERVICE}..."
  systemctl start "$DM_SERVICE" || true
elif [[ "$GETTY_TTY1_ACTIVE" -eq 1 ]]; then
  echo "[*] Resuming desktop via getty@tty1.service..."
  chvt 1 2>/dev/null || true
  systemctl start getty@tty1.service || true
fi

echo "nouveau reloaded."
