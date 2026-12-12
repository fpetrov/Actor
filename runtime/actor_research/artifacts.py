"""Write-once run directories for explicit, offline experiments."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(data):
    return sha256(canonical(data).encode()).hexdigest()


def checksum(path):
    h = sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path, limit=1_048_576):
    with Path(path).open("rb") as src:
        payload = src.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("Configuration or checkpoint exceeds its byte budget")

    def unique(pairs):
        record = {}
        for key, value in pairs:
            if key in record:
                raise ValueError("Ambiguous repeated key")
            record[key] = value
        return record

    return json.loads(payload.decode(), object_pairs_hook=unique)


def save(path, data):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True, allow_nan=False, ensure_ascii=False)
        f.write("\n")


class Run:
    """A failed experiment leaves evidence and never gets a success manifest."""
    def __init__(self, path, config):
        self.path = Path(path)
        self.path.mkdir(parents=True, mode=0o700, exist_ok=False)
        save(self.path / "config.json", config)
        self.config = digest(config)

    def finish(self, report, modules, *, timing=None):
        save(self.path / "report.json", report)
        if timing is not None:
            save(self.path / "profile.json", timing)
        code = {mod.__name__: checksum(mod.__file__) for mod in modules}
        files = {p.name: checksum(p) for p in self.path.iterdir() if p.is_file()}
        manifest = {
            "spec": "actor.study.v1", "python": sys.version.split()[0],
            "system": platform.system(), "architecture": platform.machine(),
            "config_sha256": self.config, "source_sha256": code, "files_sha256": files,
        }
        # Write this file last. A reader can distinguish a completed run from a
        # killed process without treating a partial trajectory as a loss.
        stage = self.path / ".manifest.partial"
        save(stage, manifest)
        os.replace(stage, self.path / "manifest.json")
        return manifest


def verify(path):
    folder = Path(path)
    manifest = read_json(folder / "manifest.json")
    if manifest["spec"] != "actor.study.v1":
        raise ValueError("Unknown manifest protocol")
    files = manifest["files_sha256"]
    if not {"report.json", "config.json"} <= set(files):
        raise ValueError("Missing study inputs or results")
    for name, expected in files.items():
        item = folder / name
        if (Path(name).name != name or item.is_symlink() or not item.is_file()
                or checksum(item) != expected):
            raise ValueError("Study artifact mismatch")
    if digest(read_json(folder / "config.json")) != manifest["config_sha256"]:
        raise ValueError("Study configuration mismatch")
    return manifest


def archive(path, destination, *, include=()):
    """Copy explicitly selected files. Preserve hashes of regenerable or private rows."""
    manifest = verify(path)
    files = manifest["files_sha256"]
    keep = set(include) | {"config.json", "report.json"}
    if not keep.issubset(files) or "manifest.json" in keep:
        raise ValueError("Only checksummed study artifacts may be archived")
    folder = Path(destination)
    folder.mkdir(parents=True, mode=0o700, exist_ok=False)
    for name in sorted(keep):
        with (Path(path) / name).open("rb") as source, (folder / name).open("xb") as output:
            for block in iter(lambda: source.read(65536), b""):
                output.write(block)
        if checksum(folder / name) != files[name]:
            raise ValueError("Artifact changed during selection")
    omitted = dict(manifest.get("omitted_sha256", {}))
    omitted.update({k: v for k, v in files.items() if k not in keep})
    save(folder / "manifest.json", {
        **manifest, "files_sha256": {k: files[k] for k in keep}, "omitted_sha256": omitted,
        "source_manifest_sha256": checksum(Path(path) / "manifest.json"),
    })
    return verify(folder)
