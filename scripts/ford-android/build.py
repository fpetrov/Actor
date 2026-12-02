"""Build and sign an ARM64 APK in an isolated Unity project on macOS."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from zipfile import ZipFile

from PIL import Image
from pack_atlases import pack_mobile_atlases

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Agents Arena"
EDITOR = Path("/Applications/Unity/Hub/Editor/6000.6.4f1")
KEY_ALIAS = "ford-android"


def stage(project):
    project.mkdir(exist_ok=True)
    marker = project / ".ford-android-build"
    if not marker.exists():
        if any(project.iterdir()):
            raise ValueError("Specify an empty directory for the first isolated build.")
        marker.write_text(str(SOURCE.resolve()))
    if marker.read_text() != str(SOURCE.resolve()):
        raise ValueError("This workspace belongs to another project.")
    for name in ("Assets", "Packages", "ProjectSettings"):
        target = project / name
        if not target.exists():
            subprocess.run(["cp", "-cR", SOURCE / name, target], check=True)
        else:
            subprocess.run(["rsync", "-rt", "--delete", str(SOURCE / name) + "/", str(target) + "/"], check=True)
    # UPM resolves file: dependencies relative to Packages. Vendor these in the private project.
    manifest_path = project / "Packages/manifest.json"
    lock_path = project / "Packages/packages-lock.json"
    manifest = json.loads(manifest_path.read_text())
    lock = json.loads(lock_path.read_text())
    local = project / ".ford-packages"
    local.mkdir(exist_ok=True)
    for name, reference in list(manifest["dependencies"].items()):
        if reference.startswith("file:"):
            source = (SOURCE / "Packages" / reference[5:]).resolve()
            subprocess.run(["rsync", "-rt", "--delete", str(source) + "/", str(local / name) + "/"], check=True)
            manifest["dependencies"][name] = lock["dependencies"][name]["version"] = "file:../.ford-packages/" + name
    manifest_path.write_text(json.dumps(manifest, indent=2))
    lock_path.write_text(json.dumps(lock, indent=2))
    pack_mobile_atlases(project)
    icons = project / "Assets/Editor/FordAndroidIcons"
    icons.mkdir(exist_ok=True)
    icon = Image.open(ROOT / "web/frontend/ford/art/bell.png").convert("RGBA")
    bell = icon.resize((320, 320), Image.Resampling.NEAREST)
    background = Image.new("RGBA", (512, 512), (30, 37, 36, 255))
    background.save(icons / "backplate.png")
    foreground = Image.new("RGBA", background.size)
    foreground.alpha_composite(bell, (96, 96))
    foreground.save(icons / "glyph.png")
    Image.alpha_composite(background, foreground).save(icons / "bell.png")


def signing_files(directory, keytool):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = directory / "android-release.p12"
    password = directory / "android-release.pass"
    if store.exists() != password.exists():
        raise ValueError("Restore the original Android keystore and password together.")
    if store.exists():
        return store, password
    # Generate in a private directory so failed key generation cannot replace an installed signing identity.
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        temp = Path(temp)
        new_pass = temp / password.name
        new_store = temp / store.name
        new_pass.write_text(secrets.token_urlsafe(48) + "\n")
        new_pass.chmod(0o600)
        subprocess.run([keytool, "-genkeypair", "-alias", KEY_ALIAS, "-keyalg", "RSA", "-keysize", "3072",
                        "-validity", "14000", "-storetype", "PKCS12", "-keystore", new_store,
                        "-storepass:file", new_pass, "-keypass:file", new_pass,
                        "-dname", "CN=Bell at the Ford Android, O=ACTOR"], check=True)
        new_store.chmod(0o600)
        os.link(new_store, store)
        os.link(new_pass, password)
    return store, password


def verify_package(apk, tools, java):
    subprocess.run([tools / "apksigner", "verify", "--verbose", "--print-certs", apk], env=java, check=True)
    subprocess.run([tools / "zipalign", "-c", "-P", "16", "4", apk], check=True)
    badging = subprocess.check_output([tools / "aapt", "dump", "badging", apk], text=True)
    required = ("package: name='com.actor.ford.flat'", "sdkVersion:'26'", "targetSdkVersion:'36'",
                "native-code: 'arm64-v8a'", "uses-permission: name='android.permission.INTERNET'",
                "launchable-activity:")
    missing = [field for field in required if field not in badging]
    if missing or "application-debuggable" in badging:
        raise ValueError(f"Unexpected Android release metadata: missing {missing} or a debuggable application.")
    with ZipFile(apk) as archive:
        files = set(archive.namelist())
        if not {"lib/arm64-v8a/libil2cpp.so", "lib/arm64-v8a/libunity.so"} <= files:
            raise ValueError("Missing ARM64 IL2CPP runtime.")
        if any(name.endswith((".p12", ".keystore", ".jks", ".pdb")) for name in files):
            raise ValueError("An unexpected signing or debug artifact is in the APK.")
    for line in badging.splitlines():
        if line.startswith(("package:", "sdkVersion:", "targetSdkVersion:", "native-code:", "uses-permission:")):
            print(line)


def build(project, editor, output, keys):
    stage(project)
    engine = editor / "PlaybackEngines/AndroidPlayer"
    jdk = Path(os.environ.get("JAVA_HOME", engine / "OpenJDK")).resolve()
    sdk = Path(os.environ.get("ANDROID_HOME", engine / "SDK")).resolve()
    tools = sdk / "build-tools/36.0.0"
    java = {**os.environ, "JAVA_HOME": str(jdk)}
    output.parent.mkdir(parents=True, exist_ok=True)
    raw = project / "ford-unsigned.apk"
    raw.unlink(missing_ok=True)
    log = output.parent / "unity-android.log"
    subprocess.run([editor / "Unity.app/Contents/MacOS/Unity", "-batchmode", "-quit", "-projectPath", project,
                    "-buildTarget", "Android", "-executeMethod", "Actor.Presentation.FordFlat.Editor.FordAndroidRelease.Build",
                    "-logFile", log], check=True, env=java)
    store, password = signing_files(keys, jdk / "bin/keytool")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        apk = Path(temp) / output.name
        subprocess.run([tools / "apksigner", "sign", "--ks", store, "--ks-key-alias", KEY_ALIAS,
                        "--ks-pass", "file:" + str(password),
                        "--v1-signing-enabled", "false", "--v2-signing-enabled", "true",
                        "--v3-signing-enabled", "true", "--v4-signing-enabled", "false",
                        "--out", apk, raw], env=java, check=True)
        verify_package(apk, tools, java)
        apk.replace(output)
    print("Signed APK:", output, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor", type=Path, default=EDITOR)
    parser.add_argument("--output", type=Path, default=ROOT / "build/ford-android-release/bell-at-the-ford-android.apk")
    parser.add_argument("--keys", type=Path, default=Path.home() / ".local/share/ford-release")
    parser.add_argument("--work", type=Path, help="Keep this isolated project and its import cache for another build.")
    args = parser.parse_args()
    if args.work:
        build(args.work.resolve(), args.editor.resolve(), args.output.resolve(), args.keys.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="FordAndroidRelease.") as temp:
            build(Path(temp) / "Agents Arena", args.editor.resolve(), args.output.resolve(), args.keys.resolve())


if __name__ == "__main__":
    main()
