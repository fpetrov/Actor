"""Read archived Python sources from Git as data, without checking them out."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import re
from pathlib import Path
import subprocess

from actor_research import artifacts

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = {"pettingzoo.classic.tictactoe.tictactoe", "pettingzoo.classic.rps.rps",
            "pettingzoo.utils.conversions"}
PANEL_FOLDERS = ("runtime/actor_runtime/", "runtime/actor_autonomy/", "runtime/actor_vigil/",
                 "runtime/actor_research/", "generated/python/extensions/vigil/")


def module_path(module, meta):
    if module in EXTERNAL:
        return None
    if module == "__main__":
        entry = meta.get("entry", "")
        if not re.fullmatch(r"scripts/[a-z_0-9]+\.py", entry):
            raise ValueError("Expected the measurement entry point")
        return entry
    if not re.fullmatch(r"[a-z_0-9]+(\.[a-z_0-9]+)*", module):
        raise ValueError("Unexpected module name")
    if module == "actor_pettingzoo":
        return "runtime/actor_pettingzoo/__init__.py"
    if module.startswith("actor_minilm."):
        return "classifiers/minilm/src/" + module.replace(".", "/") + ".py"
    script = module.startswith("vigil_") or module in ("verify_research", "play_vigil")
    return ("scripts/" if script else "runtime/") + module.replace(".", "/") + ".py"


def panel_source(paths):
    """Reproduce the file set of the v1 runner, including its early channels variant."""
    scripts = ["room", "study", "learning", "social", "matrix"]
    if "scripts/vigil_guides.py" in paths:
        scripts.append("guides")
    keys = {"scripts/vigil_" + key + ".py" for key in scripts}
    keys.update(("deploy/ford/room_broker.py", "runtime/actor_vigil/rules.json"))
    keys.update(k for k in paths if k.startswith(PANEL_FOLDERS) and k.endswith(".py")
                or k.startswith("generated/python/extensions/vigil/metadata/vigil.v1."))
    return keys


def tree(code):
    if not re.fullmatch(r"[0-9a-f]{40}", code):
        raise ValueError("Expected a full Git revision")
    lines = subprocess.check_output(["git", "ls-tree", "-r", code, "--", "runtime", "scripts",
                                     "generated/python", "deploy/ford", "classifiers/minilm/src"], cwd=ROOT)
    files = {}
    for row in lines.decode().splitlines():
        meta, name = row.split("\t", 1)
        mode, kind, oid = meta.split()
        if mode in ("100644", "100755") and kind == "blob":
            files[name] = oid
    return files


def digests(oids):
    """Hash bytes from one batch of ordinary Git blobs, without filters or execution."""
    keys = sorted(set(oids))
    data = subprocess.check_output(["git", "cat-file", "--batch"], cwd=ROOT,
                                   input="".join(key + "\n" for key in keys).encode("ascii"))
    reader = BytesIO(data)
    result = {}
    for key in keys:
        header = reader.readline().decode("ascii").split()
        if len(header) != 3 or header[:2] != [key, "blob"]:
            raise ValueError("Missing source blob")
        result[key] = sha256(reader.read(int(header[-1]))).hexdigest()
        if reader.read(1) != b"\n":
            raise ValueError("Incomplete source blob")
    return result


def check(entries, manifests, configs):
    snapshots = {entry["code"]: None for entry in entries.values()}
    # A common measuring script can be newer than both frozen pilot policies.
    # Only that script is read from the second tree. Check every hash as usual.
    for entry in entries.values():
        if "entry_code" in entry:
            if entry["status"] != "pilot" or not entry.get("entry"):
                raise ValueError("Expected a pilot entry point")
            snapshots[entry["entry_code"]] = None
    for code in snapshots:
        snapshots[code] = tree(code)
    modules, panels, oids = {}, {}, set()
    external = 0
    for name, meta in entries.items():
        sources = manifests[name]["source_sha256"]
        paths = snapshots[meta["code"]]
        if ("__main__" in sources) != ("entry" in meta):
            raise ValueError(f"{name} entry point mismatch")
        modules[name] = {}
        for mod in sources:
            key = module_path(mod, meta)
            if key is None:
                external += 1
                continue
            source = snapshots[meta["entry_code"]] if mod == "__main__" and "entry_code" in meta else paths
            if key not in source:
                raise ValueError(f"{name} missing {key}")
            modules[name][mod] = source[key]
            oids.add(source[key])
        if meta["status"] == "panel" or configs.get(name, {}).get("study") in (
                "vigil.checks.v1", "vigil.morning.v1", "vigil.practice.v1"):
            panels[name] = {key: paths[key] for key in panel_source(paths)}
            oids.update(panels[name].values())
    hashes = digests(oids)
    exact = gaps = 0
    for name, data in modules.items():
        sources = manifests[name]["source_sha256"]
        missing = sorted(k for k, oid in data.items() if hashes[oid] != sources[k])
        if missing != entries[name].get("unresolved", []):
            raise ValueError(f"Unexpected source differences for {name} {missing}")
        exact += len(data) - len(missing)
        gaps += len(missing)
    for name, data in panels.items():
        if configs[name]["source"] != artifacts.digest({key: hashes[oid] for key, oid in data.items()}):
            raise ValueError(f"Whole runner mismatch in {name}")
    return dict(modules=exact, external=external, unresolved=gaps, runner_trees=len(panels))
