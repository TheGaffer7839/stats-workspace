#!/bin/sh
# Pulse scheduler: one run every 3 hours, in its own tmux window.
# Sleeps first so starting the scheduler never double-fires right after a
# manual run; each run is capped at five minutes inside pulse.job and a
# run that finds nothing keeps the last good file.
cd "$(dirname "$0")/.." || exit 1
if command -v flock >/dev/null 2>&1; then
  exec 9>var/pulse_sched.lock
  flock -n 9 || { echo "another pulse scheduler is already running"; exit 1; }
fi
while true; do
  sleep 10800
  /opt/stats-workspace/backend/.venv/bin/python -m pulse.job || true
done
