#!/bin/sh
# Entrypoint of live and worker (docker-compose.yml). Runs as root to set up
# what the voice analysis tool (mounted at /analysis) needs, then runs the
# service's command as appuser:
# - ffmpeg, in /usr/bin (the tool's setup file: "ffmpegPath": "/usr/bin")
# - the tool's own Python env in /opt/analysis, from /analysis/requirements.txt;
#   made again only when that file changes, so a restart reinstalls nothing
set -e

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "Installing ffmpeg"
    apt-get update
    apt-get install -y --no-install-recommends ffmpeg
    rm -rf /var/lib/apt/lists/*
fi

REQUIREMENTS=/analysis/requirements.txt
VENV=/opt/analysis
wanted=none
if [ -f "$REQUIREMENTS" ]; then
    wanted=$(sha256sum "$REQUIREMENTS" | cut -d' ' -f1)
fi
if [ "$(cat "$VENV/.requirements.sha256" 2>/dev/null)" != "$wanted" ]; then
    echo "Setting up the voice analysis env"
    python -m venv --clear "$VENV"
    if [ -f "$REQUIREMENTS" ]; then
        "$VENV/bin/pip" install --no-cache-dir -r "$REQUIREMENTS"
    fi
    # Written last: if the install fails, the next start tries again.
    echo "$wanted" > "$VENV/.requirements.sha256"
fi

# The service's command as appuser, not root; its own home for any caches.
export HOME=/home/appuser
exec setpriv --reuid=appuser --regid=appuser --init-groups "$@"
