#!/usr/bin/env python3
"""Pack and verify a standalone Ford universal macOS release, preserving Unix modes."""
import argparse
import hashlib
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import zipfile


PRODUCT = "Vigil.app"
MACHO_MAGIC = {bytes.fromhex(x) for x in (
    "feedface", "cefaedfe", "feedfacf", "cffaedfe", "cafebabe", "bebafeca", "cafebabf", "bfbafeca"
)}


def verify_app(app):
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if info["CFBundleIdentifier"] != "com.actor.ford.flat" or info["CFBundleExecutable"] != Path(PRODUCT).stem:
        raise ValueError("Expected the Vigil executable in com.actor.ford.flat")
    executables = [app / "Contents/MacOS" / info["CFBundleExecutable"], app / "Contents/Helpers/FordUpdater"]
    if any(not os.access(exe, os.X_OK) for exe in executables):
        raise ValueError("The game and its update helper must be executable")
    subprocess.run(["codesign", "--verify", "--all-architectures", "--strict", "--deep", app], check=True)
    for path in app.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"The updater does not accept symbolic links: {path}")
        if path.is_file():
            with path.open("rb") as stream:
                magic = stream.read(4)
            if magic in MACHO_MAGIC:
                arches = subprocess.check_output(["lipo", "-archs", path], text=True).split()
                if set(arches) != {"x86_64", "arm64"}:
                    raise ValueError(f"Incomplete universal binary: {path}")
    return info["CFBundleShortVersionString"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    app = args.app.resolve(strict=True)
    output = args.output.resolve()
    if app.name != PRODUCT or output.suffix != ".zip":
        parser.error(f"Use {PRODUCT} and a .zip output path")
    if output.exists():
        parser.error(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    version = verify_app(app)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".ford-macos-") as tmp:
        archive = Path(tmp) / "game.zip"
        subprocess.run(["ditto", "-c", "-k", "--norsrc", "--noextattr", "--noacl", "--keepParent", app, archive], check=True)
        with zipfile.ZipFile(archive) as package:
            for name in package.namelist():
                if not name.startswith(PRODUCT + "/") or any(bit == ".DS_Store" or bit.startswith("._") or
                        bit.endswith((".pdb", ".dSYM")) or "BackUpThisFolder" in bit for bit in name.split("/")):
                    raise ValueError(f"Unexpected shipped entry: {name}")
            bad = package.testzip()
            if bad is not None:
                raise ValueError(f"Archive CRC failed: {bad}")
        restored = Path(tmp) / "restored"
        subprocess.run(["ditto", "-x", "-k", archive, restored], check=True)
        if verify_app(restored / PRODUCT) != version:
            raise ValueError("Restored app version mismatch")
        digest = hashlib.sha256()
        with archive.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1048576), b""):
                digest.update(chunk)
        # Same-filesystem link publishes a complete verified archive and refuses to overwrite an existing release.
        os.link(archive, output)
        print(f"{version}  {output.stat().st_size} bytes  SHA256 {digest.hexdigest()}  {output}")


if __name__ == "__main__":
    main()
