#!/bin/bash
set -eu
cd "$(dirname "$0")"
if ! mountpoint -q /mnt/dtr-db; then
    sudo bash mount_data.sh
fi
.venv/bin/python frontend/build.py
exec .venv/bin/python server.py "$@"
