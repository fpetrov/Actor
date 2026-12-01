"""Paint the fork's eight-way traveller atlas from the village lamplighter's four poses.

Run with python3 art/ford-orbit/traveller.py. Aseprite reads the original without saving it.
The diagonal drawings wrap the hood and coat around a rounded cross-section. The near cheek and collar stay visible,
while the lantern stays on the same hand through every direction.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import subprocess

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "Agents Arena/Assets"
ASEPRITE = os.environ.get("ASEPRITE", str(Path.home() / "Applications/Aseprite.app/Contents/MacOS/aseprite"))
TARGET = ASSETS / "FordOrbit/Resources/FordOrbit/Traveller.png"
CELL = (40, 48)
DIRECTIONS = ("North", "NorthEast", "East", "SouthEast", "South", "SouthWest", "West", "NorthWest")


def diagonal(front, side, rear, facing_right):
    out = Image.new("RGBA", CELL)
    sign = 1 if facing_right else -1
    crown = front.getbbox()[1]
    for y in range(CELL[1]):
        span = front.crop((0, y, CELL[0], y + 1)).getbbox()
        if not span:
            continue
        left, right = span[0], span[2] - 1
        middle = (left + right) / 2
        side_span = side.crop((0, y, CELL[0], y + 1)).getbbox()
        if not side_span or right - left < 3:
            out.paste(front.crop((0, y, CELL[0], y + 1)), (0, y))
            continue
        # Compress the far shoulder and stagger the cap relative to the coat.
        # Every slice retains the outline of the source at both ends.
        h = y - crown
        shift = 2 if h < 17 else 1 if h < 26 else 0
        width = .68 * (right - left) + .32 * (side_span[2] - side_span[0] - 1)
        first = round(middle - width / 2 + sign * shift)
        last = round(middle + width / 2 + sign * shift)
        feature_offset = 3.1 if 10 <= h < 17 else 1.8 if h < 24 else 1.2
        feature = max(first + 1, min(last - 1, round((first + last) / 2 + sign * feature_offset)))
        for x in range(first, last + 1):
            if x <= feature:
                sx = left + (middle - left) * (x - first) / (feature - first)
            else:
                sx = middle + (right - middle) * (x - feature) / (last - feature)
            colour = front.getpixel((round(sx), y))
            profile_fraction = (x-first) / max(1,last-first)
            if not facing_right:
                profile_fraction = 1-profile_fraction
            # The visible temple is in the profile portrait. With the head turned away,
            # keep a narrow strip, enough for the nose to break the hood's silhouette.
            cheek_start = .73 if rear else .54
            if 10 <= h <= 16 and profile_fraction >= cheek_start:
                left_profile, right_profile = side_span[0], side_span[2]-1
                px = round(left_profile + (right_profile-left_profile)*profile_fraction)
                profile_ink = side.getpixel((px,y))
                if profile_ink[3]: colour = profile_ink
            # The near boot breaks the hem lower than the far boot, especially in stride.
            shoe = 1 if h >= 30 and (x-middle)*sign < -1 else 0
            out.putpixel((x, y+shoe), colour)
    return out

def main():
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as scratch:
        sheet, metadata = (Path(scratch) / f for f in ("original.png", "poses.json"))
        subprocess.run([ASEPRITE, "-b", str(ASSETS / "Art/Ford/Actors/Lamplighter.aseprite"),
                        "--list-tags", "--sheet-columns", "12", "--sheet", str(sheet), "--data", str(metadata)], check=True)
        im = Image.open(sheet).convert("RGBA")
        data = json.loads(metadata.read_text())
        tags = {tag["name"]: tag["from"] for tag in data["meta"]["frameTags"]}
        frames = list(data["frames"].values())

        def pose(name, i):
            rect = frames[tags[name] + i]["frame"]
            x = rect["x"] + rect["w"] // 2 - CELL[0] // 2
            y = rect["y"] + rect["h"] - CELL[1]
            return im.crop((x, y, x + CELL[0], y + CELL[1]))

        atlas = Image.new("RGBA", (CELL[0] * 10, CELL[1] * 8))
        for row, face in enumerate(DIRECTIONS):
            for column in range(10):
                action = "Idle" if column < 4 else "Walk"
                i = column if column < 4 else column - 4
                if face in ("North", "South", "East", "West"):
                    frame = pose(action + face, i)
                else:
                    rear = face.startswith("North")
                    frame = diagonal(pose(action + ("North" if rear else "South"), i),
                                     pose(action + "East", i), rear, face.endswith("East"))
                atlas.paste(frame, (column * CELL[0], row * CELL[1]))
        atlas.save(TARGET, optimize=True)


if __name__ == "__main__":
    main()
