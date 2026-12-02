"""Fit the tall directional sheets into a 4096-pixel mobile texture without resampling."""
import json
from pathlib import Path
import sys

from PIL import Image


def pack_mobile_atlases(project):
    if not (project / ".ford-android-build").is_file():
        raise ValueError("Atlas packing requires an isolated Ford Android build directory")
    root = project / "Assets/FordFlat/Resources/FordFlat"
    for manifest in sorted(root.glob("*/Drawings.json")):
        for plate in json.loads(manifest.read_text())["views"]:
            width, height = plate["width"], plate["height"]
            phases = plate.get("phases", 1)
            if height * phases * 2 <= 4096:
                continue
            destination = (width * 8, height * phases)
            if max(destination) > 4096:
                raise ValueError(f"{plate['name']} needs a different sheet layout")
            # These layers sample the same sprite UVs. The turn lookup textures have
            # an independent tile layout and must keep their original addresses.
            for suffix in ("", "-Emission", "-LightFoot", "-NorthRail", "-SouthRail"):
                path = manifest.parent / (plate["texture"] + suffix + ".png")
                if suffix and not path.exists():
                    continue
                with Image.open(path) as original:
                    if original.size == destination:
                        continue
                    if original.mode != "RGBA" or original.size != (width * 4, height * phases * 2):
                        raise ValueError(f"Unexpected artist sheet at {path}")
                    packed = Image.new("RGBA", destination)
                    for row in range(phases * 2):
                        strip = original.crop((0, row * height, original.width, (row + 1) * height))
                        packed.paste(strip, ((row % 2) * original.width, (row // 2) * height))
                packed.save(path)


if __name__ == "__main__":
    pack_mobile_atlases(Path(sys.argv[1]))
