#!/bin/sh
# Write a timestamped marker line into the drill's server log, so the log shows where each step happened.
#   ops/drill_mark.sh TOUCH            then:  touch state/pause
# The server's own output is appended to the same file (make serve 2>&1 | tee -a state/drill-server.log), so the markers and
# the server's lines are in one order, and a restart shows as a second "Started server process" line.
set -e
mkdir -p state
line="$(date -u +%Y-%m-%dT%H:%M:%S.%3N+00:00) MARK $1"
echo "$line" >> state/drill-server.log
echo "$line"
