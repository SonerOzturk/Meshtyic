#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v python3.11 >/dev/null 2>&1; then
  printf '%s\n' 'Python 3.11 bulunamadı. macOS yükleyicisini python.org adresinden kurup bu komutu yeniden çalıştır.' >&2
  exit 1
fi

if ! git --version >/dev/null 2>&1; then
  printf '%s\n' 'Git bulunamadı. Terminal’de xcode-select --install komutuyla Apple araçlarını kurup yeniden dene.' >&2
  exit 1
fi

if [ ! -d Hunyuan3D-2 ]; then
  git clone https://github.com/Tencent-Hunyuan/Hunyuan3D-2.git
  git -C Hunyuan3D-2 checkout --detach f8db63096c8282cb27354314d896feba5ba6ff8a
fi

if [ ! -x .venv/bin/python ]; then
  python3.11 -m venv .venv
fi

if [ ! -f .venv/forma-requirements.txt ] || ! cmp -s requirements.txt .venv/forma-requirements.txt; then
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/forma-requirements.txt
fi

if [ "${1:-}" = "--triposr" ]; then
  shift
  .venv/bin/python standalone.py --sources-only
fi

printf '%s\n' 'Forma 3D çalışıyor. Tarayıcıda http://127.0.0.1:3000 adresini aç.'
exec .venv/bin/python server.py "$@"
