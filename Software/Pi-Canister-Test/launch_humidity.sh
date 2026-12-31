#!/bin/bash
# Switch the HDMI kiosk from ETI to standalone humidity history.
set -e
cd "$(dirname "$0")"
# Close only the ETI dashboard server and its dedicated Chromium profile.
# The ETI test logger, if running, and MAX187 acquisition remain intact.
pkill -u "$(id -u)" -f '[p]ython3 .*dashboard\.py' || true
pkill -u "$(id -u)" -f '[e]ti-dashboard-chromium' || true
if [ "${1:-}" = "--restart" ]; then
    pkill -TERM -u "$(id -u)" -f '[p]ython3 .*humidity_monitor\.py' || true
    pkill -TERM -u "$(id -u)" -f '[e]wj-humidity-chromium' || true
    for i in $(seq 1 10); do
        if ! pgrep -u "$(id -u)" -f '[p]ython3 .*humidity_monitor\.py' >/dev/null; then
            break
        fi
        sleep 1
    done
    if pgrep -u "$(id -u)" -f '[p]ython3 .*humidity_monitor\.py' >/dev/null; then
        echo "Previous humidity monitor is still stopping; retry shortly."
        exit 1
    fi
fi
if curl -fsS http://127.0.0.1:8788/api/status >/dev/null 2>&1; then
    export DISPLAY="${DISPLAY:-:0}"
    export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
    python3 -c 'from dashboard import launch_kiosk; launch_kiosk("http://127.0.0.1:8788",profile="ewj-humidity-chromium")'
else
    nohup python3 humidity_monitor.py --kiosk >/tmp/ewj-humidity.log 2>&1 </dev/null &
    for i in $(seq 1 15); do
        if curl -fsS http://127.0.0.1:8788/api/status >/dev/null 2>&1; then
            echo "Humidity monitor ready: http://127.0.0.1:8788"
            exit 0
        fi
        sleep 1
    done
    cat /tmp/ewj-humidity.log
    exit 1
fi
