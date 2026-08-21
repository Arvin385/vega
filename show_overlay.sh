#!/bin/bash
# Vega v2 keybind — KDE Custom Shortcut command should be THIS file's absolute path.
#
# Do not wrap it in make, konsole, or a relative path. Plasma kills the shortcut
# process group when the command exits; this script detaches the server first.
#
#   show_overlay.sh           ensure server + show overlay
#   show_overlay.sh --serve   ensure server only  (used by `make serve`)
#   show_overlay.sh --kill    nuclear stop (Ctrl+Esc → emergency_stop.sh)

set -u

export PATH="/usr/bin:/bin"
umask 022

SELF="${BASH_SOURCE[0]:-$0}"
ROOT="$(cd "$(dirname "$SELF")" && pwd)"
VENV="$ROOT/.venv"
PID="$ROOT/.vega.pid"
LOG="$ROOT/.vega.log"
ENV_FILE="$ROOT/settings/local.env"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi
HOST="${VEGA_V2_HOST:-127.0.0.1}"
PORT="${VEGA_V2_PORT:-8472}"
BASE="http://${HOST}:${PORT}"
PY_HTTP="/usr/bin/python3"
NOTIFY="/usr/bin/notify-send"

# Session sockets Plasma shortcuts sometimes omit.
if [[ -z "${XDG_RUNTIME_DIR:-}" && -d "/run/user/$(id -u)" ]]; then
  export XDG_RUNTIME_DIR="/run/user/$(id -u)"
fi
if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -n "${XDG_RUNTIME_DIR:-}" && -S "${XDG_RUNTIME_DIR}/bus" ]]; then
  export DBUS_SESSION_BUS_ADDRESS="unix:path=${XDG_RUNTIME_DIR}/bus"
fi
if [[ -z "${DISPLAY:-}" && -z "${WAYLAND_DISPLAY:-}" ]]; then
  export DISPLAY="${DISPLAY:-:0}"
fi

fail() {
  local msg=$1
  printf '%s\n' "$msg" >>"$LOG"
  printf '%s\n' "$msg" >&2
  if [[ -x "$NOTIFY" ]]; then
    "$NOTIFY" -a Vega -u critical "Vega" "$msg" || true
  fi
  exit 1
}

http() {
  local path=$1 method=${2:-GET}
  [[ -x "$PY_HTTP" ]] || return 1
  "$PY_HTTP" - "$BASE$path" "$method" <<'PY'
import sys
import urllib.error
import urllib.request

url, method = sys.argv[1], sys.argv[2]
data = b"{}" if method == "POST" else None
req = urllib.request.Request(
    url,
    data=data,
    method=method,
    headers={"Content-Type": "application/json"},
)
try:
    urllib.request.urlopen(req, timeout=2.5)
except Exception:
    sys.exit(1)
PY
}

healthy() {
  http /health GET
}

start_server() {
  local py="$VENV/bin/python"
  [[ -x "$py" ]] || fail "No venv python at $py — create .venv and pip install -r requirements.txt"
  [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] && fail "No DISPLAY/WAYLAND_DISPLAY — cannot start Vega"

  mkdir -p "$(dirname "$LOG")"
  : >>"$LOG"

  extra=()
  for var in \
    OLLAMA_HOST VEGA_LLM_MODE VEGA_PRIVATE_BASE_URL VEGA_PRIVATE_MODEL \
    VEGA_PRIVATE_API_KEY VEGA_MODEL VEGA_V2_HOST VEGA_V2_PORT \
    VEGA_CHAT_TIMEOUT VEGA_QUICK_TIMEOUT VEGA_KEEP_ALIVE \
    VEGA_TTS_BASE_URL VEGA_TTS_MODEL VEGA_TTS_VOICE VEGA_TTS_API_KEY \
    VEGA_STT_BACKEND VEGA_STT_MODEL VEGA_STT_BASE_URL VEGA_STT_API_KEY \
    VEGA_VISION_MODEL VEGA_VISION_BASE_URL VEGA_BRAVE_CDP_URL
  do
    if [[ -n "${!var:-}" ]]; then
      extra+=("${var}=${!var}")
    fi
  done

  # systemd-run puts Vega in its own user unit so KDE cannot kill it
  # when this shortcut command returns.
  if [[ -x /usr/bin/systemd-run ]]; then
    /usr/bin/systemctl --user stop vega-v2.service >/dev/null 2>&1 || true
    /usr/bin/systemctl --user reset-failed vega-v2.service >/dev/null 2>&1 || true
    setenv=(
      --setenv="HOME=$HOME"
      --setenv="USER=${USER:-}"
      --setenv="LANG=${LANG:-C.UTF-8}"
      --setenv="SHELL=${SHELL:-/bin/bash}"
      --setenv="PATH=$VENV/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
      --setenv="PYTHONPATH=$ROOT"
    )
    for var in DISPLAY XAUTHORITY WAYLAND_DISPLAY XDG_RUNTIME_DIR \
      XDG_SESSION_TYPE DBUS_SESSION_BUS_ADDRESS XDG_DATA_HOME XDG_DATA_DIRS \
      XDG_CONFIG_HOME XDG_CURRENT_DESKTOP QT_QPA_PLATFORM
    do
      if [[ -n "${!var:-}" ]]; then
        setenv+=(--setenv="${var}=${!var}")
      fi
    done
    for kv in "${extra[@]}"; do
      setenv+=(--setenv="$kv")
    done
    /usr/bin/systemd-run --user --quiet \
      --unit=vega-v2 \
      --collect \
      --working-directory="$ROOT" \
      --property="StandardOutput=append:$LOG" \
      --property="StandardError=append:$LOG" \
      "${setenv[@]}" \
      "$py" -m overlay.overlay_server \
      || fail "systemd-run failed to start Vega (see $LOG)"
    return 0
  fi

  (
    cd "$ROOT"
    exec setsid env -i \
      HOME="$HOME" \
      USER="${USER:-}" \
      DISPLAY="${DISPLAY:-}" \
      XAUTHORITY="${XAUTHORITY:-}" \
      WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-}" \
      XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-}" \
      XDG_SESSION_TYPE="${XDG_SESSION_TYPE:-}" \
      DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-}" \
      XDG_DATA_HOME="${XDG_DATA_HOME:-}" \
      XDG_DATA_DIRS="${XDG_DATA_DIRS:-}" \
      XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-}" \
      XDG_CURRENT_DESKTOP="${XDG_CURRENT_DESKTOP:-}" \
      QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-}" \
      LANG="${LANG:-C.UTF-8}" \
      SHELL="${SHELL:-/bin/bash}" \
      "${extra[@]}" \
      PATH="$VENV/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" \
      PYTHONPATH="$ROOT" \
      "$py" -m overlay.overlay_server
  ) >>"$LOG" 2>&1 &
  echo $! >"$PID"
}

wait_healthy() {
  local i
  for i in $(seq 1 60); do
    if healthy; then
      return 0
    fi
    sleep 0.2
  done
  fail "Vega did not become ready. Last log: $LOG"
}

ensure_server() {
  if healthy; then
    return 0
  fi
  start_server
  wait_healthy
}

show_overlay() {
  http /trigger POST || fail "Could not contact Vega at $BASE"
}

mode="${1:-}"
if [[ "$mode" == "--serve" ]]; then
  ensure_server
  echo "Vega v2 listening on $BASE"
  exit 0
fi
if [[ "$mode" == "--kill" ]]; then
  http /kill POST || true
  exit 0
fi

ensure_server
show_overlay
exit 0
