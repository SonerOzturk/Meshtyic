#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ "${MESHTYIC_GUI:-}" != '1' ]; then
trap 'printf "\nMeshtyic başlatılamadı. Yukarıdaki hata ayrıntısına bak.\n"; read -r -p "Kapatmak için Enter " _ || true' ERR
fi
case "$(uname -m)" in
  x86_64) architecture=x86_64 ;;
  arm64) architecture=aarch64 ;;
  *) printf '%s\n' 'Bu Mac mimarisi desteklenmiyor.'; exit 1 ;;
esac
export UV_PYTHON_INSTALL_DIR="$PWD/.runtime/python"
export UV_CACHE_DIR="$PWD/.runtime/cache"
runtime="$PWD/.runtime"
uv="$runtime/uv"
if [ ! -x "$uv" ]; then
  mkdir -p "$runtime"
  asset="uv-$architecture-apple-darwin"
  /usr/bin/curl -fL --retry 2 "https://github.com/astral-sh/uv/releases/download/0.9.24/$asset.tar.gz" -o "$runtime/uv.tar.gz"
  /usr/bin/tar -xzf "$runtime/uv.tar.gz" -C "$runtime"
  mv "$runtime/$asset/uv" "$uv"
fi
if [ "${MESHTYIC_EMBEDDED:-}" = '1' ]; then
  exec "$uv" run --no-project --python 3.11 --managed-python standalone.py "$uv"
fi
"$uv" run --no-project --python 3.11 --managed-python standalone.py "$uv"
