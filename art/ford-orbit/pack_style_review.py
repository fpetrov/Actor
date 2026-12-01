"""Compare identical Unity camera positions and inspect the live torch on two bearings."""

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def contact_sheet(tiles, columns, output):
    width, height = tiles[0][1].size
    gap, heading = 8, 28
    rows = (len(tiles) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * (width + gap) + gap,
                              rows * (height + heading + gap) + gap), "#252128")
    draw = ImageDraw.Draw(sheet)
    mac_font = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
    try:
        font = ImageFont.truetype(str(mac_font) if mac_font.is_file() else "DejaVuSans.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    for i, (label, frame) in enumerate(tiles):
        if frame.size != (width, height):
            raise ValueError(f"Frame size changed for {label}")
        x = gap + i % columns * (width + gap)
        y = gap + i // columns * (height + heading + gap)
        draw.text((x, y + 3), label, font=font, fill="#e7d9be")
        sheet.paste(frame, (x, y + heading))
    sheet.save(output)


def load(folder, name):
    with Image.open(folder / (name + ".png")) as frame:
        return frame.convert("RGB")


def compare_original_cels(bake, output):
    """Show the neutral orthographic exposure and the corresponding final Aseprite cel."""
    cels = Path(__file__).resolve().parents[2] / "Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Cels"
    objects = {v["name"]: v for v in json.loads((cels / "Drawings.json").read_text())["views"]}
    tiles = []
    for name, title in (("Wayfarers Inn","Постоялый двор"), ("Dyers House","Красильня")):
        drawing = objects[name]
        for suffix, folder, label in (("-Neutral", bake, "3D-заготовка"), ("", cels, "Рисунок Aseprite")):
            with Image.open(folder / (drawing["texture"] + suffix + ".png")) as im:
                w, h = im.width//4, im.height//2
                target = (drawing["width"], drawing["height"])
                # The baker supersamples the same frame; put both pictures on the exact
                # game's texel grid before the integer enlargement for inspection.
                cel = im.convert("RGBA").crop((w,0,2*w,h)).resize(target,Image.Resampling.BOX)
                cel = cel.resize((target[0]*2,target[1]*2),Image.Resampling.NEAREST)
                paper = Image.new("RGB", (322,330), "#342f33")
                paper.paste(cel, ((paper.width-cel.width)//2, (paper.height-cel.height)//2), cel)
                tiles.append((f"{title} · {label} · 45°", paper))
    contact_sheet(tiles, 2, output / "paint-before-after.png")


def review(before, after, output):
    output.mkdir(parents=True, exist_ok=True)
    contact_sheet([("До", load(before, "street-1")),
                   ("После", load(after, "street-1"))], 2, output / "before-after.png")
    for name in ("street", "midturn"):
        views = []
        for i in range(8):
            frame = load(after, f"{name}-{i}")
            angle = i * 45 + (22.5 if name == "midturn" else 0)
            views.append((f"{angle:g}°", frame.resize((frame.width // 2, frame.height // 2),
                                                      Image.Resampling.NEAREST)))
        contact_sheet(views, 4, output / f"eight-{name}.png")
    states = []
    for i in range(2):
        for suffix, label in (("unlit", "Погашен"), ("lit", "Зажжён")):
            frame = load(after, f"torch-{i}-{suffix}")
            # Centre every crop on the camera target. Keep actual display pixels.
            w, h = frame.size
            crop = frame.crop((w // 2 - 215, h // 2 - 122, w // 2 + 215, h // 2 + 140))
            states.append((f"{45 * i}°   {label}", crop))
    contact_sheet(states, 2, output / "torch-on-off.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bake", type=Path, help="Also compare the source exposures and finished paintings.")
    args = parser.parse_args()
    review(args.before, args.after, args.output)
    if args.bake:
        compare_original_cels(args.bake, args.output)
