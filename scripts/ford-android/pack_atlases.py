"""Fit the tall directional sheets into a 4096-pixel mobile texture without resampling."""
import json
from pathlib import Path
import sys

from PIL import Image, ImageChops


GARDEN_PLATES = {"HerbCottage", "FerryHouse", "Shrine"}


def mark_turn_garden_motion(folder, plate):
    path = folder / (plate["texture"] + "-TurnIndex.png")
    with Image.open(path) as image:
        columns, rows = image.size
        words = bytearray(image.transpose(Image.Transpose.FLIP_TOP_BOTTOM).convert("RGBA").tobytes())
    # The registered phases contain 128 pages each, with a 16-texel apron on all sides.
    tile_columns = (plate["width"] + 32 + 7) // 8
    tile_rows = (plate["height"] + 32 + 7) // 8
    page_words = tile_columns * tile_rows * 4
    phase_words = page_words * 128
    if columns != 1024 or not 0 <= len(words) - 2 * phase_words < columns * 4:
        raise ValueError(f"{plate['name']}: unexpected turn index layout")
    for page in range(0, phase_words, page_words):
        changed_rows = [0] * tile_rows
        for row in range(tile_rows):
            offset = page + row * tile_columns * 4
            for column in range(tile_columns):
                at = offset + column * 4
                if words[at:at+3] != words[at+phase_words:at+phase_words+3]:
                    changed_rows[row] |= 1 << column
        for row in range(tile_rows):
            reach = 0
            # Maximum rotation correction plus filtering and five texels of sway is
            # 15 texels, even at the extreme range of the encoded registration.
            for near in range(max(0, row - 2), min(tile_rows, row + 3)):
                reach |= changed_rows[near]
            reach |= (reach << 2) | (reach << 1) | (reach >> 1) | (reach >> 2)
            offset = page + row * tile_columns * 4 + 3
            for column in range(tile_columns):
                at = offset + column * 4
                flag = 64 if reach & (1 << column) else 0
                words[at] = (words[at] & ~64) | flag
                words[at + phase_words] = (words[at + phase_words] & ~64) | flag
    Image.frombytes("RGBA", (columns, rows), bytes(words)).transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(path)


def mark_garden_motion(folder, plate):
    name = plate["texture"]
    width, height = plate["width"], plate["height"]
    with Image.open(folder / (name + ".png")) as source, Image.open(folder / (name + "-LightFoot.png")) as registration:
        ink = source.convert("RGBA")
        foot = registration.convert("RGBA")
    columns = ink.width // width
    rows = 8 // columns
    bare_y = rows * height
    if plate["phases"] != 2 or foot.size != ink.size or ink.height != bare_y * 2:
        raise ValueError(f"{name}: garden needs eight planted and eight bare cels")
    # The low bits encode height. The classic shader ignores this channel for native
    # cels; intermediate turn registrations have their own separate, unmodified sheets.
    height_channel = foot.getchannel("B")
    low_bits = [n & 127 for n in range(256)]
    is_changed = [0] + [128] * 255
    for bearing in range(8):
        x, y = bearing % columns * width, bearing // columns * height
        box = (x, y, x + width, y + height)
        bare_box = (x, y + bare_y, x + width, y + height + bare_y)
        difference = ImageChops.difference(ink.crop(box), ink.crop(bare_box))
        r, g, b, a = difference.split()
        changes = ImageChops.lighter(ImageChops.lighter(r, g), ImageChops.lighter(b, a))
        # Keep the native depth and light registration of the bare cel where it differs.
        r, g, _, a = ImageChops.difference(foot.crop(box), foot.crop(bare_box)).split()
        changes = ImageChops.lighter(changes, ImageChops.lighter(ImageChops.lighter(r, g), a))
        changes = changes.point(is_changed)
        motion = changes
        # Largest stroke movement is five texels (gust + contact + half a snow gust).
        # Translate within this cel, with black outside its edges instead of wrapping.
        for dx in (-5, -4, -3, -2, -1, 1, 2, 3, 4, 5):
            shifted = Image.new("L", changes.size)
            shifted.paste(changes, (dx, 0))
            motion = ImageChops.lighter(motion, shifted)
        height_channel.paste(ImageChops.add(height_channel.crop(box).point(low_bits), motion), (x, y))
    r, g, _, a = foot.split()
    Image.merge("RGBA", (r, g, height_channel, a)).save(folder / (name + "-LightFoot.png"))


def pack_mobile_atlases(project):
    if not (project / ".ford-android-build").is_file():
        raise ValueError("Atlas packing requires an isolated Ford Android build directory")
    root = project / "Assets/FordFlat/Resources/FordFlat"
    for manifest in sorted(root.glob("*/Drawings.json")):
        album = json.loads(manifest.read_text())
        # Character clip albums contain ordinary sprite sheets, not directional views.
        if "drawings" in album and "views" not in album:
            continue
        for plate in album["views"]:
            width, height = plate["width"], plate["height"]
            phases = plate.get("phases", 1)
            if plate["name"] in GARDEN_PLATES:
                mark_garden_motion(manifest.parent, plate)
                mark_turn_garden_motion(manifest.parent, plate)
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
