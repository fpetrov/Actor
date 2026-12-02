"""Create the two client-verifiable manifests alongside the finished release ZIPs."""
import argparse
import base64
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    source = (Path(__file__).resolve().parents[2] / "Agents Arena/Assets/FordFlat/FordRelease.cs").read_text()
    number = int(re.search(r'Sequence = (\d+);', source)[1])
    version = re.search(r'VersionName = "([\d.]+)";', source)[1]
    public = re.search(r'PublicModulus = "([^"]+)";', source)[1]
    modulus = subprocess.check_output(["openssl", "rsa", "-in", args.key, "-noout", "-modulus"], text=True)
    if base64.b64encode(bytes.fromhex(modulus.strip().split("=")[1])).decode() != public:
        parser.error("Signing key does not match the public key embedded in this client.")
    checksums = []
    with tempfile.TemporaryDirectory(dir=args.archives) as stage:
        destination = Path(stage)
        for platform in ("macos", "windows-x64"):
            name = f"bell-at-the-ford-{platform}.zip"
            archive = args.archives / name
            size = archive.stat().st_size
            if not 0 < size <= 768 * 1024**2:
                parser.error(f"{name} is outside the supported download size.")
            with zipfile.ZipFile(archive) as player:
                if platform == "macos":
                    prefix = "Bell at the Ford 2D.app/Contents/"
                    helper = prefix + "Helpers/FordUpdater"
                    assemblies = prefix + "Resources/Data/Managed/"
                else:
                    helper = "Bell at the Ford/FordUpdater.exe"
                    assemblies = "Bell at the Ford/Bell at the Ford 2D_Data/Managed/"
                player.getinfo(helper)
                client = player.read(assemblies + "Assembly-CSharp.dll")
                if any(text.encode("utf-16le") not in client for text in (version, public)):
                    parser.error(f"{name} does not contain the expected client version and trust key.")
            sha = hashlib.sha256()
            with archive.open("rb") as f:
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    sha.update(block)
            digest = sha.hexdigest()
            data = f"FORD-RELEASE-1\n{platform}\n{number}\n{version}\n{size}\n{digest}\n".encode("ascii")
            signature = subprocess.check_output(["openssl", "dgst", "-sha256", "-sign", args.key], input=data)
            (destination / f"stable-{platform}.txt").write_bytes(data + base64.b64encode(signature) + b"\n")
            checksums.append(f"{digest}  {name}\n")
        (destination / "SHA256SUMS").write_text("".join(checksums))
        for file in destination.iterdir():
            file.replace(args.archives / file.name)


if __name__ == "__main__":
    main()
