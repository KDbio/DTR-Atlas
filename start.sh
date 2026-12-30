#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec bash deploy/start.sh "$@"
