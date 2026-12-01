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
for dependency in python3 xvfb-run xauth x11vnc tailscale curl xz; do
    command -v "$dependency" >/dev/null || {
        echo "Missing dependency: $dependency. See the README." >&2
        exit 1
    }
done
test -r /usr/share/novnc/vnc.html || { echo "Install the Ubuntu novnc package first." >&2; exit 1; }
bind_host=$(tailscale ip -4)
test -n "$bind_host" || { echo "Connect this server to Tailscale before installing." >&2; exit 1; }
if systemctl --user is-active --quiet youtube-mp3-api.service; then
    echo "The API is already running. Follow the README update procedure before reinstalling." >&2
    exit 1
fi

install -d -m 700 "$install_dir" "$install_dir/runtime"
install -m 600 "$source_dir"/{app.py,jobs.py,moises_upload.py,moises_ui.py,shortcut.html,requirements.txt} "$install_dir/"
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
printf 'API_HOST=%s\n' "$bind_host" > bind.env
install -d "$HOME/.config/systemd/user"
install -m 600 "$source_dir/youtube-mp3-api.service" "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now youtube-mp3-api.service
for _ in 1 2 3 4 5 6; do
    if curl --fail --silent --max-time 2 "http://$bind_host:8765/health"; then
        printf '\nTracker: http://%s:8765/shortcut/\n' "$bind_host"
        exit 0
    fi
    sleep 1
done
echo "The API health check failed. Inspect the service with journalctl --user -u youtube-mp3-api.service." >&2
exit 1
