"""Download only the pinned public model data needed by the optional CPU study."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import ssl
import urllib.request

import certifi

from actor_research.qwen import FILES, REPO, REVISION


def fetch(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    for name, (size, expected) in FILES.items():
        output = folder / name
        digest = sha256()
        if output.exists():
            with output.open("rb") as f:
                for block in iter(lambda: f.read(1024**2), b""):
                    digest.update(block)
            if output.is_symlink() or output.stat().st_size != size or digest.hexdigest() != expected:
                raise ValueError(f"Inconsistent existing {name}. Use a fresh directory.")
            print(f"Verified {name}", flush=True)
            continue
        url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}"
        temporary = folder / (name + ".part")
        count = 0
        tls = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(url, timeout=90, context=tls) as source, temporary.open("xb") as saved:
            for block in iter(lambda: source.read(1024**2), b""):
                count += len(block)
                if count > size:
                    raise ValueError(f"Unexpected size for {name}")
                digest.update(block)
                saved.write(block)
        if count != size or digest.hexdigest() != expected:
            raise ValueError(f"Checksum or length mismatch for {name}")
        temporary.rename(output)
        print(name, count, digest.hexdigest(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    fetch(parser.parse_args().output)
