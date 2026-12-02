"""Package the Unity Windows player with its current-user update helper."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
FOLDER = "Bell at the Ford"
EXE = "Bell at the Ford 2D.exe"
HELPER = "FordUpdater.exe"
INVENTORY = "FordReleaseFiles.txt"
HEADER = "Ford Windows player files v1"
SDK = Path("/Applications/Unity/Hub/Editor/6000.6.4f1/Unity.app/Contents/Resources/Scripting/MonoBleedingEdge")


def compile_helper(sdk, output, tests=False):
    source = ROOT / "scripts/ford-windows"
    files = [source / "FordUpdater.cs", ROOT / "Agents Arena/Assets/FordFlat/FordWindowsUpdateLayout.cs"]
    dotnet = sdk.parent / "DotNetSdk"
    csc, = (dotnet / "sdk").glob("*/Roslyn/bincore/csc.dll")
    refs = sdk / "lib/mono/4.7.2-api"
    args = [str(dotnet / "dotnet"), str(csc), "-noconfig", "-nostdlib+", "-nologo", "-deterministic+",
            "-define:FORD_UPDATE_HELPER", "-target:exe", "-optimize+", "-out:" + str(output)]
    args.extend("-r:" + str(refs / name) for name in (
        "mscorlib.dll", "System.dll", "System.Core.dll", "System.IO.Compression.dll"))
    if tests:
        args.extend(["-main:FordInstallerTests", str(source / "FordInstallerTests.cs")])
    else:
        args.extend(["-platform:x64", "-win32manifest:" + str(source / "FordUpdater.manifest")])
    subprocess.run(args + [str(f) for f in files], check=True)


def package(player, output, sdk):
    expected = [EXE, "UnityPlayer.dll", "Bell at the Ford 2D_Data/Managed/Assembly-CSharp.dll",
                "Bell at the Ford 2D_Data/globalgamemanagers"]
    if not all((player / f).is_file() for f in expected):
        raise ValueError("A complete Ford Windows x64 player is required")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        tmp = Path(temp)
        helper = tmp / HELPER
        compile_helper(sdk, helper)
        files = {}
        for path in player.rglob("*"):
            rel = path.relative_to(player)
            if (rel.parts[0].endswith("_BackUpThisFolder_ButDontShipItWithYourGame") or
                    rel.parts[0].endswith("_BurstDebugInformation_DoNotShip") or path.name == ".DS_Store"):
                continue
            if path.is_symlink():
                raise ValueError("Unexpected link in the player: " + str(rel))
            if path.is_file():
                files[rel.as_posix()] = path
        files[HELPER] = helper
        if INVENTORY in files or len({s.casefold() for s in files}) != len(files):
            raise ValueError("Conflicting files in the release")
        inventory = [HEADER]
        for name, path in sorted(files.items()):
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            inventory.append(digest + "\t" + name)
        staging_zip = tmp / "release.zip"
        with zipfile.ZipFile(staging_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for name, path in sorted(files.items()):
                archive.write(path, FOLDER + "/" + name)
            archive.writestr(FOLDER + "/" + INVENTORY, "\n".join(inventory) + "\n")
        with zipfile.ZipFile(staging_zip) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError("Corrupt archive member: " + bad)
        staging_zip.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("player", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mono-sdk", type=Path, default=SDK, help="Unity MonoBleedingEdge directory")
    options = parser.parse_args()
    package(options.player, options.output, options.mono_sdk)
