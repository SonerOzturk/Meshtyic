import argparse
import os
import plistlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import PACKAGE


def make_launcher(go, directory, output):
    slices = []
    alignment = 14
    offset = 8 + 20 * 2
    for arch in ("amd64", "arm64"):
        executable = directory / f"launcher-{arch}"
        environment = dict(os.environ, GOOS="darwin", GOARCH=arch, CGO_ENABLED="0")
        subprocess.run([go, "build", "-trimpath", "-ldflags=-s -w", "-o", str(executable),
                        str(ROOT / "macos/launcher.go")], env=environment, check=True)
        payload = executable.read_bytes()
        magic, cpu, subtype = struct.unpack_from("<III", payload)
        if magic != 0xFEEDFACF:
            raise RuntimeError("Darwin 64-bit Mach-O bekleniyordu.")
        offset = (offset + (1 << alignment) - 1) & -(1 << alignment)
        slices.append((cpu, subtype, offset, payload))
        offset += len(payload)

    with output.open("wb") as file:
        file.write(struct.pack(">II", 0xCAFEBABE, len(slices)))
        for cpu, subtype, offset, payload in slices:
            file.write(struct.pack(">IIIII", cpu, subtype, offset, len(payload), alignment))
        for _, _, offset, payload in slices:
            file.seek(offset)
            file.write(payload)
    output.chmod(0o755)


def main():
    parser = argparse.ArgumentParser(description="Intel ve Apple Silicon Meshtyic.app ZIP’i oluştur.")
    parser.add_argument("zip_file", type=Path)
    parser.add_argument("--go", default="go")
    args = parser.parse_args()

    with TemporaryDirectory(dir=args.zip_file.resolve().parent) as temporary:
        directory = Path(temporary)
        app = directory / "Meshtyic.app"
        contents = app / "Contents"
        binaries = contents / "MacOS"
        resources = contents / "Resources"
        binaries.mkdir(parents=True)
        resources.mkdir()
        make_launcher(args.go, directory, binaries / "Meshtyic")
        info = {
            "CFBundlePackageType": "APPL",
            "CFBundleIdentifier": "com.meshtyic.studio",
            "CFBundleName": "Meshtyic",
            "CFBundleDisplayName": "Meshtyic",
            "CFBundleExecutable": "Meshtyic",
            "CFBundleShortVersionString": "0.3.0",
            "CFBundleVersion": "3",
            "LSMinimumSystemVersion": "12.0",
            "LSUIElement": True,
        }
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        shutil.copy2(ROOT / "macos/launch.sh", resources / "launch.sh")
        for name in PACKAGE:
            if name not in {"Meshtyic.cmd", "macos/build_app.py", "macos/launcher.go", "macos/launch.sh"}:
                path = resources / "Payload" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, path)
        with ZipFile(args.zip_file, "w", ZIP_DEFLATED) as archive:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(directory))


if __name__ == "__main__":
    main()
