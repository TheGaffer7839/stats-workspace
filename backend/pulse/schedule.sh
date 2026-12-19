#!/bin/sh
# Pulse scheduler: one run every 3 hours, in its own tmux window.
# Each run is capped at five minutes inside pulse.job; a run that finds
# nothing keeps the last good file.
cd "$(dirname "$0")/.." || exit 1
while true; do
  /opt/stats-workspace/backend/.venv/bin/python -m pulse.job
  sleep 10800
done
