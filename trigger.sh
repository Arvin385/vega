#!/bin/bash
# Kept so anything still pointing at trigger.sh keeps working.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/show_overlay.sh" "$@"
