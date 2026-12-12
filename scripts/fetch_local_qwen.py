"""Download only the pinned public model data needed by the optional CPU study."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import ssl
import urllib.request

import certifi

from actor_research import qwen, smol

MODELS = {"qwen": qwen, "smol": smol}


def fetch(folder: Path, model="qwen"):
    spec = MODELS[model]
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink() or any(p.name not in spec.FILES and p.name != ".DS_Store" for p in folder.iterdir()):
        raise ValueError("Use a dedicated local model directory")
    for name, (size, expected) in spec.FILES.items():
        output = folder / name
        digest = sha256()
        if output.is_symlink():
            raise ValueError("Use regular model files")
        if output.exists():
            if not output.is_file() or output.stat().st_size != size:
                raise ValueError(f"Invalid existing {name}. Use a fresh directory.")
            with output.open("rb") as f:
                for block in iter(lambda: f.read(1024**2), b""):
                    digest.update(block)
            if digest.hexdigest() != expected:
                raise ValueError(f"Inconsistent existing {name}. Use a fresh directory.")
            print(f"Verified {name}", flush=True)
            continue
        url = f"https://huggingface.co/{spec.REPO}/resolve/{spec.REVISION}/{name}"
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
    parser.add_argument("--model", choices=tuple(MODELS), default="qwen")
    args = parser.parse_args()
    fetch(args.output, args.model)
