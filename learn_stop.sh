#!/bin/bash
# Stop a watch-and-learn session and ask Vega to write the skill.

set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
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

"$PY_HTTP" - "$BASE/learn/stop" <<'PY'
import sys, urllib.request
url = sys.argv[1]
req = urllib.request.Request(
    url, data=b"{}", method="POST",
    headers={"Content-Type": "application/json"},
)
urllib.request.urlopen(req, timeout=2.5)
PY
