#!/bin/bash
# Nuclear kill — bind to Ctrl+Esc as a KDE Custom Shortcut (not “Run in terminal”).
# Use this file's absolute path.
#
# Aborts the agent, kills processes this session started, hides the overlay,
# and shuts down Vega. The next show_overlay.sh / Alt+Space starts it again.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/show_overlay.sh" --kill
