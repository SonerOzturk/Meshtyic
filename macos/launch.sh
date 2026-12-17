#!/bin/bash
set -euo pipefail
resources="$(cd "$(dirname "$0")" && pwd)"
workspace="$HOME/Library/Application Support/Meshtyic"
logs="$HOME/Library/Logs/Meshtyic"
mkdir -p "$workspace" "$logs"
log="$logs/meshtyic.log"
exec >> "$log" 2>&1
show_launch_error() {
  /usr/bin/osascript -e 'display alert "Meshtyic başlatılamadı" message "Kurulum ayrıntıları ~/Library/Logs/Meshtyic/meshtyic.log dosyasında."' >/dev/null 2>&1 || true
}
trap show_launch_error ERR

endpoint="$workspace/.runtime/browser-url"
if [ -f "$endpoint" ]; then
  url="$(cat "$endpoint")"
  if [[ "$url" =~ ^http://127[.]0[.]0[.]1:[0-9]+/$ ]] &&
     /usr/bin/curl --silent --fail --max-time 1 "$url"api/config | /usr/bin/grep -q '"engine":true'; then
    /usr/bin/open "$url"
    exit 0
  fi
fi

/usr/bin/ditto "$resources/Payload" "$workspace"
/usr/bin/osascript -e 'display notification "Yerel arayüz hazırlanıyor. İlk kurulum birkaç dakika sürebilir." with title "Meshtyic"' >/dev/null 2>&1 || true
export MESHTYIC_GUI=1
export MESHTYIC_BROWSER_URL_FILE="$endpoint"
/bin/bash "$workspace/Meshtyic.command"
