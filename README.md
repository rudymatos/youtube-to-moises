# YouTube to Moises

Share a YouTube link from an iPhone or Mac. Your Linux server retrieves the audio, encodes it as MP3, uploads it to your personal Moises library, and requests stem separation. The shortcut opens a browser tracker that shows each step. You can close it while the server works and return to the same page later.

This is an independent project. It uses Playwright to operate the Moises website through a browser session you sign in to yourself. Use media you have permission to download and upload. The default preset was verified on Moises Premium with six mixer tracks: Vocals, Drums, Bass, Guitars, Piano, and Other.

## 1. Choose where to host it

| Host | What you need |
| --- | --- |
| Home server | An always-on x86-64 Ubuntu 24.04 machine. A mini PC or spare computer works. A monitor and desktop environment are optional. |
| Cloud VM or VPS | An x86-64 Ubuntu 24.04 VM with persistent storage, SSH, sudo for initial setup, systemd, and outbound access to YouTube and Moises. Examples include DigitalOcean Droplets, Hetzner Cloud, AWS Lightsail or EC2, Azure VMs, and Google Compute Engine. Cloud egress may encounter different YouTube availability or verification behavior. |
| Other hosting services | The host needs a long-running process, persistent Chromium profile and SQLite database, Chromium and Xvfb system libraries, and private network access. Short-lived function hosting does not fit this install guide. |

For a small VM, start with 2 vCPUs, 4 GB of RAM, and 15 GB of free disk as a starting estimate. The supplied installer targets Ubuntu 24.04 on x86-64. The workflow was tested on a headless Ubuntu home server. Provider-specific deployment and ARM builds need their own validation.

You also need a Moises account and access to the stem options you plan to select. Install [Tailscale](https://tailscale.com/docs/install) on the Ubuntu server and on each device that will use the shortcut. Put them on the same tailnet. For a cloud server, use the provider’s initial SSH instructions, then follow [Tailscale’s VM guide](https://tailscale.com/docs/how-to/connect-ssh-linux-vm). Port 8765 and the sign-in viewer need no public firewall rule.

## 2. Install the server

SSH into Ubuntu as a regular user with sudo access. Install Tailscale using its [Linux instructions](https://tailscale.com/docs/install/linux) and run `sudo tailscale up` if the host has not joined your tailnet yet. Then install the Ubuntu packages:

```sh
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  ca-certificates curl git xz-utils python3-venv xvfb xauth x11vnc novnc \
  fonts-liberation fonts-noto-color-emoji \
  libasound2t64 libatk-bridge2.0-0t64 libatk1.0-0t64 libatspi2.0-0t64 \
  libcairo2 libcups2t64 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0t64 \
  libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 \
  libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2

git clone https://github.com/rudymatos/youtube-to-moises.git
cd youtube-to-moises
./scripts/install.sh
sudo loginctl enable-linger "$USER"
```

The installer makes a user service, a Python virtual environment, and a local API token. It installs Playwright Chromium and a checksum-pinned Node.js runtime for yt-dlp. FFmpeg comes from the installed Python wheel. The user service listens on the server’s Tailscale IPv4 address. Lingering starts it at boot and keeps it running after SSH disconnects.

Check the service from Ubuntu:

```sh
systemctl --user status youtube-mp3-api.service
curl -fsS "http://$(tailscale ip -4):8765/health"
```

Expect `{"status":"ok"}`. Check that the same URL is reachable from the Mac or iPhone while Tailscale is connected. Substitute the actual address printed by `tailscale ip -4` on Ubuntu.

## 3. Sign in to Moises once

In the Ubuntu terminal:

```sh
cd ~/.local/share/youtube-mp3-api
./login.sh
```

Leave that terminal open and copy the **Remote viewer socket** it prints. In a second terminal on your Mac or other desktop, replace the example socket path, user, and address below:

```sh
ssh -N -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:16080:/run/user/1000/moises-login.EXAMPLE/web.sock \
  ubuntu@100.64.0.42
```

Open `http://127.0.0.1:16080/vnc.html?autoconnect=1` on the desktop. Use **Connect** if the viewer does not connect automatically. Chromium is running inside a virtual display on Ubuntu. Sign in with your normal Moises method, complete any verification, click **Play**, and wait for **Add**. Return to the Ubuntu terminal and press Enter to save the session and close the viewer. Stop the second SSH command with Ctrl-C.

The server-side viewer listens on a temporary Unix socket within a private directory. The SSH connection carries the display to your desktop. Chromium stores the signed-in session under `~/.local/share/youtube-mp3-api/moises-profile`; protect that directory as you would your account. Repeat this step when Moises expires the session.

### Stem selection

Premium defaults to five selected instruments plus **Other**. To use a smaller plan or change the instruments, set the exact button labels from your Moises mixer in `~/.local/share/youtube-mp3-api/moises.env`. For the standard four-track Free mix:

```sh
printf 'MOISES_STEMS=Vocals,Drums,Bass\n' > ~/.local/share/youtube-mp3-api/moises.env
systemctl --user restart youtube-mp3-api.service
```

Choose settings your account and the website allow. The workflow checks that Moises accepted every selected instrument and that the output includes **Other**. Moises applies its own plan limits, including its shorter source duration limit for Free accounts. See [Premium instrument options](https://help.moises.ai/hc/en-us/articles/29530520103324-Which-instruments-can-be-separated-on-the-Premium-plan) and [file-length limits](https://help.moises.ai/hc/en-us/articles/360010855680-What-is-the-maximum-file-length).

## 4. Test the browser tracker

From a device on your tailnet, open `http://100.64.0.42:8765/shortcut/`, substituting your server address. Read your token privately on Ubuntu:

```sh
cat ~/.local/share/youtube-mp3-api/api-token
```

Paste the token and a permitted YouTube URL into the tracker and choose **Send to Moises**. For a test, Blender Foundation’s [Big Buck Bunny](https://www.youtube.com/watch?v=YE7VzlLtp-4) is available under a [Creative Commons Attribution license](https://peach.blender.org/about/). The tracker shows audio retrieval, MP3 conversion, Moises upload, and stem separation. When it says **Ready in Moises**, open the displayed title in the Moises app. If you choose **Remember token on this browser**, later runs from that browser can start automatically.

The job URL contains the job ID. You can bookmark it, or open it on another device with the same bearer token and private network access. The resulting song syncs through your Moises account.

## 5. Install the Apple Shortcut

### Build and sign on macOS

Clone this repo or download its source ZIP on the Mac. Install Python 3 if needed. Substitute the Ubuntu server’s actual Tailscale IP:

```sh
python3 build_shortcut.py --server http://100.64.0.42:8765 "YouTube to Moises unsigned.shortcut"
shortcuts sign --mode anyone --input "YouTube to Moises unsigned.shortcut" \
  --output "YouTube to Moises.shortcut"
```

[Apple’s signing service](https://support.apple.com/guide/shortcuts-mac/apd455c82f02/mac) receives the shortcut to validate it. The generated file contains the tracker address and no API token. Open the **signed** file in Shortcuts. If Shortcuts syncs through iCloud, it should appear on your iPhone. Otherwise, AirDrop the signed file to the iPhone and open it there.

### Build with the Shortcuts editor on iPhone or Mac

If you prefer to create it directly, add these two actions:

1. **Text**. Enter `http://100.64.0.42:8765/shortcut/#` using your server address, then insert the **Shortcut Input** variable immediately after the `#`.
2. **Open URLs**. Use the output of **Text** as its input.

Name it **YouTube to Moises**. In the shortcut’s Details enable **Show in Share Sheet**. Set accepted inputs to **URLs** and **Text**. The browser tracker also works as a bookmark if you want to paste links manually.

From YouTube or Safari, choose **Share → YouTube to Moises**. If YouTube’s in-app share menu shows a smaller action list, open the system share sheet, share from Safari, or copy the link and paste it into the tracker. The tracker runs in your browser, and processing continues on the server.

## API reference

Set `Authorization: Bearer YOUR_TOKEN` on protected requests. A POST body uses JSON.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Check that the service responds. |
| `GET /shortcut/` | Open the tracker. |
| `POST /jobs` | Queue conversion, upload, and separation. Returns a job ID and status. |
| `GET /jobs/{id}` | Read job stage, track title, and any error. |
| `POST /convert` | Return an MP3 directly. |

```json
{"url":"https://youtu.be/YE7VzlLtp-4","format":"mp3","bitrate":320}
```

Supported bitrates are 128, 192, 256, and 320 kbps. The default is 320. The service accepts single, non-live HTTPS YouTube video links up to 20 minutes. The server processes one Moises job at a time. The job records live in SQLite, and equivalent links for the same video and bitrate return the existing job. Temporary audio is removed when processing ends.

## Troubleshooting and maintenance

| Symptom | What to check |
| --- | --- |
| Tracker is unreachable | Both devices must be on the same tailnet. Check `tailscale ip -4`, service health, and the tailnet policy for TCP 8765. |
| The viewer is blank or unreachable | Keep the Ubuntu login helper and SSH port forward open. Use the current logged socket path. On cloud hosts verify that SSH stream-local forwarding is allowed. |
| Invalid API token | Copy the token from the Ubuntu install directory. Keep it out of URLs and public logs. |
| Download failed | Try a permitted public video. Some videos or cloud networks receive YouTube restrictions or verification prompts. Inspect the service logs for the actual extractor error. |
| Moises upload or separation failed | Look in the Moises library for the job’s exact title first. If sign-in expired, run the login helper again. Confirm the plan and chosen instrument labels. |
| Job stays in a failed state | Its job ID is retained to avoid duplicate uploads after ambiguous failures. Resolve the underlying problem before an operator retries it. |
| It worked before a site update | Update yt-dlp as needed and report Playwright selector failures with non-sensitive logs. |

Inspect logs and service state:

```sh
systemctl --user status youtube-mp3-api.service
journalctl --user -u youtube-mp3-api.service -n 50
```

To upgrade the code, wait for active jobs to finish, stop the service with `systemctl --user stop youtube-mp3-api.service`, pull the new commit in the cloned repo, then rerun `./scripts/install.sh`. The installer preserves the token, browser profile, custom preset, and SQLite database in the install directory. To rotate the API token, generate a replacement with Python’s `secrets.token_urlsafe(32)` as the service owner, keep the file mode at `600`, restart the service, and update each browser’s saved token.

To disable the service, run `systemctl --user disable --now youtube-mp3-api.service`. The state directory remains available for backup or removal by the server owner.

## License

MIT. Third-party software and processed media retain their respective licenses.
