"""Cross-check the public name against the actual packagers, client and download links."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import runpy
import struct
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
GAME = ROOT / "Agents Arena/Assets/FordFlat"
SITE = ROOT / "web/frontend/ford"


class DownloadLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = {}
        self.assets = set()
        self.dialogs = set()
        self.openers = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for attr in ("src", "href"):
            link = attrs.get(attr, "")
            if link.startswith("./"):
                self.assets.add(urlsplit(link).path)
        if tag == "dialog":
            self.dialogs.add(attrs["id"])
        if tag == "a" and attrs.get("aria-haspopup") == "dialog":
            self.openers.add(urlsplit(attrs["href"]).fragment)
        if tag == "a" and "data-platform" in attrs:
            self.files[attrs["data-platform"]] = urlsplit(attrs["href"]).path


def test_desktop_layout_matches_installer_and_game():
    mac = runpy.run_path(str(ROOT / "scripts/ford-macos/package-release.py"))
    win = runpy.run_path(str(ROOT / "scripts/ford-windows/package.py"))
    release = (GAME / "FordRelease.cs").read_text()
    product = re.search(r'const string Product = "([^"]+)";', release)[1]
    assert product == "Vigil"
    assert mac["PRODUCT"] == product + ".app"
    assert win["FOLDER"] == product and win["EXE"] == product + ".exe"
    layout = (GAME / "FordWindowsUpdateLayout.cs").read_text()
    assert f'Game = "{win["EXE"]}"' in layout
    assert f'Folder = "{win["FOLDER"]}"' in layout
    assert f'Product = @"{product}"' in (GAME / "Editor/FordMacUpdater.m.txt").read_text()
    for platform in ["FordAndroidRelease", "FordFlatBuild"]:
        assert "FordRelease.Product" in (GAME / f"Editor/{platform}.cs").read_text()


def test_exported_building_scene_carries_the_public_name():
    model = ROOT / "art/ford-flat/models/Ford-Buildings.glb"
    with model.open("rb") as src:
        magic, version, size, length, kind = struct.unpack("<4sIII4s", src.read(20))
        assert (magic, version, size, kind) == (b"glTF", 2, model.stat().st_size, b"JSON")
        assert 0 < length < size - 20 and length % 4 == 0
        manifest = json.loads(src.read(length))
    scene = manifest["scenes"][manifest["scene"]]
    assert scene["name"] == "Vigil – building maquettes"
    assert len(scene["nodes"]) == 9


def test_website_client_and_release_share_download_channel():
    links = DownloadLinks()
    html = (SITE / "index.html").read_text()
    links.feed(html)
    version = re.search(r'const string VersionName = "([^"]+)";', (GAME / "FordRelease.cs").read_text())[1]
    sequence = re.search(r'const int Sequence = (\d+);', (GAME / "FordRelease.cs").read_text())[1]
    assert links.files == {
        "android": f"/android/{version}/vigil-android.apk",
        "windows": f"/downloads/ford/releases/{sequence}/vigil-windows-x64.zip",
        "macos": f"/macos/{version}/vigil-macos.zip",
    }
    signer = (ROOT / "deploy/ford/sign_release.py").read_text()
    updater = (GAME / "FordGameUpdate.cs").read_text()
    nginx = (ROOT / "deploy/ford/website.conf").read_text()
    for stem in ("vigil-stable-", "vigil-"):
        assert all(stem in source for source in (signer, updater, nginx))
    assert "vigil-stable/$1" in nginx
    mobile_update = "/downloads/ford/vigil-android.apk"
    assert mobile_update in nginx and mobile_update in (GAME / "FordOnlineLobby.cs").read_text()
    assert f'{links.files["android"]}.sha256' in html
    assert f'{links.files["macos"]}.sha256' in html
    assert "root /srv/ford-web/site-current;" in nginx


def test_download_page_identifies_the_shipped_game():
    source = (GAME / "FordRelease.cs").read_text()
    version = re.search(r'const string VersionName = "([^"]+)";', source)[1]
    product = re.search(r'const string Product = "([^"]+)";', source)[1]
    html = (SITE / "index.html").read_text()
    assert f'<span class="version">{version}</span>' in html
    assert f'<title>{product} ' in html
    for asset in ("vigil-wordmark.svg", "vigil.svg"):
        assert f'"./art/{asset}"' in html
        svg = ElementTree.parse(SITE / "art" / asset)
        assert svg.findtext("{http://www.w3.org/2000/svg}title") == product


def test_download_page_ships_its_dialogs_and_artwork():
    links = DownloadLinks()
    links.feed((SITE / "index.html").read_text())
    assert links.dialogs == links.openers == {"guide", "gallery", "install"}
    assert {"./scenes/square.png", "./scenes/mill.png", "./scenes/council.png"} <= links.assets
    for path in links.assets:
        assert (SITE / path).is_file(), path
