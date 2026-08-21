# Vega v2 — persistent overlay server
#
#   make serve     start in the background (no-op if already up)
#   make stop      stop the server
#   make restart   stop, then serve
#
# Cursor/IDE python shims are bypassed via env -i + .venv.

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.ONESHELL:
.DEFAULT_GOAL := serve
.PHONY: serve stop restart setup

ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
VENV := $(ROOT)/.venv
SRC  := $(ROOT)
PID  := $(ROOT)/.vega.pid
LOG  := $(ROOT)/.vega.log
HOST := $(or $(VEGA_V2_HOST),127.0.0.1)
PORT := $(or $(VEGA_V2_PORT),8472)
BASE := http://$(HOST):$(PORT)

setup:
	if [[ -x "$(VENV)/bin/python" ]]; then
	  "$(VENV)/bin/python" "$(ROOT)/setup.py"
	else
	  python3 "$(ROOT)/setup.py"
	fi

serve:
	"$(ROOT)/show_overlay.sh" --serve

stop:
	if curl -sf --max-time 1 "$(BASE)/health" >/dev/null 2>&1; then
	  curl -sf --max-time 2 -X POST "$(BASE)/shutdown" \
	    -H "Content-Type: application/json" -d "{}" >/dev/null 2>&1 || true
	  for _ in $$(seq 1 20); do
	    if ! curl -sf --max-time 1 "$(BASE)/health" >/dev/null 2>&1; then
	      break
	    fi
	    sleep 0.15
	  done
	fi
	if [[ -f "$(PID)" ]]; then
	  pid=$$(cat "$(PID)")
	  if [[ -n "$$pid" ]] && kill -0 "$$pid" 2>/dev/null; then
	    kill "$$pid" 2>/dev/null || true
	    sleep 0.2
	    kill -9 "$$pid" 2>/dev/null || true
	  fi
	  rm -f "$(PID)"
	fi
	if [[ -x /usr/bin/systemctl ]]; then
	  /usr/bin/systemctl --user stop vega-v2.service >/dev/null 2>&1 || true
	  /usr/bin/systemctl --user reset-failed vega-v2.service >/dev/null 2>&1 || true
	fi
	if command -v fuser >/dev/null 2>&1; then
	  fuser -k "$(PORT)/tcp" >/dev/null 2>&1 || true
	fi
	echo "Vega v2 stopped"

restart:
	$(MAKE) stop
	$(MAKE) serve
