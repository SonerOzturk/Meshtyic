#!/bin/bash
set -euo pipefail
resources="$(cd "$(dirname "$0")" && pwd)"
workspace="$HOME/Library/Application Support/Meshtyic"
logs="$HOME/Library/Logs/Meshtyic"
mkdir -p "$workspace" "$logs"
exec >> "$logs/meshtyic.log" 2>&1
/usr/bin/ditto "$resources/Payload" "$workspace"
export MESHTYIC_GUI=1
exec /bin/bash "$workspace/Meshtyic.command"
