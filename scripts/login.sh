#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ${1:-} != --display-ready ]]; then
    exec xvfb-run -a -s '-screen 0 1600x1000x24 -nolisten tcp' "$0" --display-ready
fi

session_dir=$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/moises-login.XXXXXXXX")
cleanup() {
    for pid in "${proxy_pid:-}" "${vnc_pid:-}"; do
        if [[ -n "$pid" ]]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    rm -f -- "$session_dir"/{vnc.sock,web.sock,vnc.log,proxy.log}
    rmdir -- "$session_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

wait_for_socket() {
    for _ in {1..50}; do
        [[ -S "$1" ]] && return 0
        kill -0 "$2" 2>/dev/null || break
        sleep .1
    done
    cat "$3" >&2
    return 1
}

x11vnc -norc -display "$DISPLAY" -auth "$XAUTHORITY" -nopw -rfbport 0 \
    -unixsock "$session_dir/vnc.sock" -forever -noremote >"$session_dir/vnc.log" 2>&1 &
vnc_pid=$!
wait_for_socket "$session_dir/vnc.sock" "$vnc_pid" "$session_dir/vnc.log"
.venv/bin/websockify --web=/usr/share/novnc --unix-listen="$session_dir/web.sock" \
    --unix-target="$session_dir/vnc.sock" >"$session_dir/proxy.log" 2>&1 &
proxy_pid=$!
wait_for_socket "$session_dir/web.sock" "$proxy_pid" "$session_dir/proxy.log"
printf 'Remote viewer socket: %s\n' "$session_dir/web.sock"
.venv/bin/python moises_upload.py --login
