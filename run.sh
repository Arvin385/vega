#!/bin/bash
# Back-compat for the existing KDE Command shortcut (net.local.run.sh.desktop),
# which still looks for this path. The real entrypoint is show_overlay.sh.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/show_overlay.sh" "$@"
