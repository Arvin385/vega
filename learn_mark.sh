#!/bin/bash
# Mark a watch-and-learn step. KDE Custom Shortcut: this file's absolute path.
#
# Optional: learn_mark.sh "clicked compose"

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
NOTE="${1:-}"
PY_HTTP="/usr/bin/python3"

"$PY_HTTP" - "$BASE/learn/mark" "$NOTE" <<'PY'
import json, sys, urllib.request
url, note = sys.argv[1], sys.argv[2]
body = json.dumps({"note": note}).encode()
req = urllib.request.Request(
    url, data=body, method="POST",
    headers={"Content-Type": "application/json"},
)
urllib.request.urlopen(req, timeout=2.5)
PY
