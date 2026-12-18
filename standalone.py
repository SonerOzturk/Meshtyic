import argparse
import hashlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser
from pathlib import Path
from threading import Thread
from urllib.request import urlopen
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
SOURCES = {
    "Hunyuan3D-2": ("Tencent-Hunyuan/Hunyuan3D-2", "f8db63096c8282cb27354314d896feba5ba6ff8a", "hy3dgen"),
    "Wonder3D": ("xxlong0/Wonder3D", "d894f827aa8c2917761a0dad3ab40df74c7a5b24", "mvdiffusion"),
    "TripoSR": ("VAST-AI-Research/TripoSR", "107cefdc244c39106fa830359024f6a2f1c78871", "tsr"),
}


def install_sources():
    for name, (repo, revision, module) in SOURCES.items():
        target = ROOT / name
        if not (target / module / "__init__.py").is_file() and not (target / module).is_dir():
            print(f"Kaynaklar hazırlanıyor · {name}", flush=True)
            with tempfile.TemporaryDirectory(dir=ROOT) as folder:
                temporary = Path(folder)
                archive = temporary / "source.zip"
                with urlopen(f"https://codeload.github.com/{repo}/zip/{revision}", timeout=60) as response, archive.open("wb") as file:
                    shutil.copyfileobj(response, file)
                with ZipFile(archive) as package:
                    package.extractall(temporary)
                source = temporary / f"{name}-{revision}"
                if not source.is_dir():
                    raise RuntimeError(f"{name} arşivi beklenen kaynakları içermiyor.")
                if target.exists():
                    raise RuntimeError(f"{target} eksik. Klasörü yedekleyip yeniden başlat.")
                source.replace(target)
        if name == "TripoSR":
            adapted = ROOT / "triposr_isosurface.py"
            destination = target / "tsr/models/isosurface.py"
            if adapted.read_bytes() != destination.read_bytes():
                shutil.copyfile(adapted, destination)


def announce_ready(port, process):
    address = f"http://127.0.0.1:{port}/"
    while process.poll() is None:
        try:
            with urlopen(address + "api/config", timeout=1) as reply:
                if reply.status == 200:
                    if os.environ.get("MESHTYIC_EMBEDDED") == "1":
                        endpoint = Path(os.environ["MESHTYIC_READY_FILE"])
                        temporary = endpoint.with_suffix(".tmp")
                        temporary.write_text(address, encoding="ascii")
                        temporary.replace(endpoint)
                    else:
                        webbrowser.open(address)
                    return
        except OSError:
            time.sleep(0.3)


def main():
    parser = argparse.ArgumentParser(description="Meshtyic yerel başlatıcı")
    parser.add_argument("uv", type=Path, nargs="?")
    parser.add_argument("--sources-only", action="store_true")
    args = parser.parse_args()
    if args.sources_only:
        install_sources()
        return
    if args.uv is None:
        parser.error("Uygulamayı Meshtyic.command veya Meshtyic.cmd ile aç.")
    os.chdir(ROOT)
    venv = ROOT / ".venv"
    interpreter = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    uv = str(args.uv.resolve())
    if not interpreter.is_file():
        subprocess.run([uv, "venv", "--python", sys.executable, str(venv)], check=True)
    requirements = ROOT / "requirements.txt"
    fingerprint = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = venv / "meshtyic-requirements"
    if not marker.is_file() or marker.read_text().strip() != fingerprint:
        subprocess.run([uv, "pip", "install", "--python", str(interpreter), "-r", str(requirements)], check=True)
        marker.write_text(fingerprint)
    wonder_requirements = ROOT / "requirements-wonder3d.txt"
    wonder_dependencies = ROOT / ".runtime/wonder3d-deps"
    wonder_hash = hashlib.sha256(wonder_requirements.read_bytes()).hexdigest()
    wonder_marker = wonder_dependencies / "meshtyic-requirements"
    if not wonder_marker.is_file() or wonder_marker.read_text().strip() != wonder_hash:
        subprocess.run([uv, "pip", "install", "--python", str(interpreter), "--target",
                        str(wonder_dependencies), "--no-deps", "-r", str(wonder_requirements)], check=True)
        wonder_marker.write_text(wonder_hash)
    install_sources()

    with socket.socket() as port_socket:
        try:
            port_socket.bind(("127.0.0.1", 3000))
        except OSError:
            port_socket.bind(("127.0.0.1", 0))
        port = port_socket.getsockname()[1]
    server = subprocess.Popen([str(interpreter), str(ROOT / "server.py"), "--port", str(port)])
    def terminate(signum, _):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    try:
        if os.environ.get("MESHTYIC_EMBEDDED") == "1":
            endpoint = Path(os.environ["MESHTYIC_READY_FILE"])
            endpoint.with_suffix(".pid").write_text(str(server.pid), encoding="ascii")
        Thread(target=announce_ready, args=(port, server), daemon=True).start()
        sys.exit(server.wait())
    except KeyboardInterrupt:
        pass
    finally:
        if server.poll() is None:
            server.terminate()
        server.wait()



if __name__ == "__main__":
    main()
