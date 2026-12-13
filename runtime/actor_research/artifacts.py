"""Write-once run directories for explicit, offline experiments."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile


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


def verify_weights(folder, expected):
    """Check the complete local snapshot before importing any model or tokenizer."""
    folder = Path(folder)
    if (not folder.is_dir() or folder.is_symlink()
            or {p.name for p in folder.iterdir() if p.name != ".DS_Store"} != set(expected)):
        raise ValueError("Use a dedicated, complete local model directory")
    for name, (size, digest) in expected.items():
        p = folder / name
        if p.is_symlink() or not p.is_file() or p.stat().st_size != size or checksum(p) != digest:
            raise ValueError(f"Inconsistent local {name}")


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
    with Path(path).open("x", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, sort_keys=True, allow_nan=False, ensure_ascii=False)
        f.write("\n")


def check_plan(path, expected):
    """Check a published plan without initialising a missing one at scoring time."""
    path = Path(path)
    if (path.is_symlink() or not path.is_file()
            or canonical(read_json(path)) != canonical(expected)):
        raise ValueError("The study plan, executable or source changed")


def pin_plan(path, expected):
    """Publish a shared plan before any shard starts, with no partial reads or replacement."""
    path = Path(path)
    if not path.exists() and not path.is_symlink():
        # A private staging file on the same volume makes publication a single
        # create-if-absent operation. A losing writer must check the winner.
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=".plan-") as folder:
            stage = Path(folder) / "plan.json"
            save(stage, expected)
            check_plan(stage, expected)
            try:
                os.link(stage, path)
            except FileExistsError:
                pass
    check_plan(path, expected)


class Run:
    """A failed experiment leaves evidence and never gets a success manifest."""
    def __init__(self, path, config):
        self.path = Path(path)
        self.path.mkdir(parents=True, mode=0o700, exist_ok=False)
        save(self.path / "config.json", config)
        self.config = digest(config)

    def records(self, name):
        """Use the same wire bytes for bilingual trajectories on every OS."""
        return (self.path / name).open("x", encoding="utf-8", newline="\n")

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


def _hashmap(values, *, filenames):
    if type(values) is not dict:
        raise ValueError("Expected a checksum table")
    for name, expected in values.items():
        if (type(name) is not str or not name or len(name) > 255 or not name.isprintable()
                or filenames and (name in {".", "..", "manifest.json"} or Path(name).name != name
                                  or "\\" in name or ":" in name)
                or type(expected) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected)):
            raise ValueError("Invalid study checksum record")
    return values


def _verify_archive(manifest, files):
    """The published partition must reconstruct the original manifest exactly.

    This checks consistency with the saved digest. It neither authenticates
    a publisher nor verifies the actual bytes of files kept private.
    """
    source = dict(manifest)
    expected = source.pop("source_manifest_sha256", None)
    omitted = _hashmap(source.pop("omitted_sha256", None), filenames=True)
    if files.keys() & omitted.keys():
        raise ValueError("A published file cannot also be omitted")
    source["files_sha256"] = {**files, **omitted}
    raw = json.dumps(source, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    # Earlier Windows producers used the platform text newline.
    if expected != sha256(raw.encode()).hexdigest() and not (
            source.get("system") == "Windows"
            and expected == sha256(raw.replace("\n", "\r\n").encode()).hexdigest()):
        raise ValueError("Archived hashes do not reconstruct the original manifest")


def verify(path):
    folder = Path(path)
    doc = folder / "manifest.json"
    if doc.is_symlink():
        raise ValueError("Invalid study manifest")
    manifest = read_json(doc)
    if not isinstance(manifest, dict) or manifest.get("spec") != "actor.study.v1":
        raise ValueError("Unknown manifest protocol")
    files = _hashmap(manifest.get("files_sha256"), filenames=True)
    _hashmap(manifest.get("source_sha256"), filenames=False)
    if not {"report.json", "config.json"} <= set(files):
        raise ValueError("Missing study inputs or results")
    if "source_manifest_sha256" in manifest or "omitted_sha256" in manifest:
        _verify_archive(manifest, files)
    for name, expected in files.items():
        item = folder / name
        if item.is_symlink() or not item.is_file() or checksum(item) != expected:
            raise ValueError("Study artifact mismatch")
    if digest(read_json(folder / "config.json")) != manifest.get("config_sha256"):
        raise ValueError("Study configuration mismatch")
    return manifest


def match(reference, replay, *, include=()):
    """Check a deterministic replay, including selected regenerated rows."""
    original, actual = verify(reference), verify(replay)
    expected = {**original.get("omitted_sha256", {}), **original["files_sha256"]}
    keys = {"config.json", "report.json", *include}
    if (not keys.issubset(expected)
            or any(actual["files_sha256"].get(name) != expected[name] for name in keys)):
        raise ValueError("Study replay differs from the selected reference files")
    return len(keys)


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
        "source_manifest_sha256": manifest.get("source_manifest_sha256") or checksum(Path(path) / "manifest.json"),
    })
    return verify(folder)
