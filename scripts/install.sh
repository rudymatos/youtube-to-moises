#!/usr/bin/env bash
set -euo pipefail
umask 077

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
install_dir="$HOME/.local/share/youtube-mp3-api"
test "$(uname -s)" = Linux && test "$(uname -m)" = x86_64 || {
    echo "This installer targets x86-64 Linux. See the README for requirements." >&2
    exit 1
}
test "$(id -u)" -ne 0 || { echo "Run this installer as your regular Ubuntu user." >&2; exit 1; }
for dependency in python3 xvfb-run xauth x11vnc curl xz; do
    command -v "$dependency" >/dev/null || {
        echo "Missing dependency: $dependency. See the README." >&2
        exit 1
    }
done
test -r /usr/share/novnc/vnc.html || { echo "Install the Ubuntu novnc package first." >&2; exit 1; }
# Preserve settings on upgrade unless the installer is given explicit overrides.
previous_host=""
previous_port=""
if [[ -f "$install_dir/bind.env" ]]; then
    previous_host=$(sed -n 's/^API_HOST=//p' "$install_dir/bind.env")
    previous_port=$(sed -n 's/^API_PORT=//p' "$install_dir/bind.env")
fi
candidate_host=${API_HOST:-${previous_host:-127.0.0.1}}
candidate_port=${API_PORT:-${previous_port:-8765}}
bind_host=$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_address(sys.argv[1]))' "$candidate_host")
bind_port=$(python3 -c '
import sys
port = int(sys.argv[1])
if not 1024 <= port <= 65535:
    sys.exit("API_PORT must be from 1024 to 65535 for this user service.")
print(port)
' "$candidate_port")
health_host="$bind_host"
if [[ "$bind_host" == *:* ]]; then health_host="[$bind_host]"; fi
if [[ "$bind_host" == "0.0.0.0" || "$bind_host" == "::" ]]; then
    echo "Choose a specific local interface address or loopback for a private reverse proxy." >&2
    exit 1
fi
if systemctl --user is-active --quiet youtube-mp3-api.service; then
    echo "The API is already running. Follow the README update procedure before reinstalling." >&2
    exit 1
fi

install -d -m 700 "$install_dir" "$install_dir/runtime"
install -m 600 "$source_dir"/{app.py,jobs.py,moises_upload.py,moises_ui.py,session_check.py,shortcut.html,requirements.txt} "$install_dir/"
install -m 700 "$source_dir/scripts/login.sh" "$install_dir/login.sh"
cd "$install_dir"
python3 -m venv .venv
.venv/bin/python -m pip --disable-pip-version-check install -r requirements.txt
.venv/bin/python -m playwright install chromium

if [[ ! -x runtime/node ]]; then
    archive=$(mktemp)
    trap 'rm -f -- "$archive"' EXIT
    version=v24.23.0
    curl --fail --silent --show-error --location --max-time 90 \
        "https://nodejs.org/dist/$version/node-$version-linux-x64.tar.xz" -o "$archive"
    echo "2fc22187ff0f84142061112bb34fa8e1f5161172f0735b8aa98ba45917fa2369  $archive" | sha256sum -c -
    tar -xJf "$archive" -C runtime --strip-components=2 "node-$version-linux-x64/bin/node"
fi
test -s api-token || .venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))' > api-token
chmod 600 api-token
printf 'API_HOST=%s\nAPI_PORT=%s\n' "$bind_host" "$bind_port" > bind.env
install -d "$HOME/.config/systemd/user"
install -m 600 "$source_dir"/{youtube-mp3-api.service,moises-session-check.service,moises-session-check.timer} \
    "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now youtube-mp3-api.service
for _ in 1 2 3 4 5 6; do
    if curl --fail --silent --max-time 2 "http://$health_host:$bind_port/health"; then
        printf '\nLocal tracker: http://%s:%s/shortcut/\n' "$health_host" "$bind_port"
        exit 0
    fi
    sleep 1
done
echo "The API health check failed. Inspect the service with journalctl --user -u youtube-mp3-api.service." >&2
exit 1
