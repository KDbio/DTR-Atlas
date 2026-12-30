#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
if ! mountpoint -q /mnt/dtr-db; then
    sudo bash mount_data.sh
fi
exec .venv/bin/python deploy/run.py "$@"
