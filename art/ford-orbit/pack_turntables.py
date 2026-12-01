"""Pack the eight Unity colour-buffer views of each prop on a shared, grounded pivot.

Run FordOrbitVerification in the editor first, then pass the proof folder here.
PNG and JSON use top-left origins. The pixel outlines from the GPU captures are
copied without interpolation. pixelsPerUnit restores the original game scale.
"""
import argparse
import csv
import json
from pathlib import Path

from PIL import Image


def pack(proof, output):
    source = proof / "cutouts"
    objects = {}
    with (source / "pivots.tsv").open(encoding="utf-8", newline="") as src:
        for row in csv.DictReader(src, delimiter="\t"):
            objects.setdefault(row["object"], []).append(row)
    if len(objects) != 8:
        raise ValueError(f"Expected eight landmarks, received {len(objects)}")

    output.mkdir(parents=True, exist_ok=True)
    atlas = {}
    for name, rows in objects.items():
        rows.sort(key=lambda row: int(row["bearing"]))
        if [int(r["bearing"]) for r in rows] != list(range(0, 360, 45)):
            raise ValueError(f"Incomplete turntable for {name}")
        scale = float(rows[0]["pixelsPerUnit"])
        cells = []
        for n, row in enumerate(rows):
            if abs(float(row["pixelsPerUnit"]) - scale) > .001:
                raise ValueError(f"Scale drift in {name} at {row['bearing']}")
            image = Image.open(source / f"{name}-{n}.png").convert("RGBA")
            box = image.getchannel("A").getbbox()
            if box is None:
                raise ValueError(f"Empty {name} at {row['bearing']}°")
            px, py = round(float(row["pivotX"])), round(float(row["pivotY"]))
            cells.append((image.crop(box), (box[0]-px, box[1]-py, box[2]-px, box[3]-py)))
        # Include the pivot even if the deck is elevated or a fenced corner is empty.
        left = min(0, *(b[0] for _, b in cells)) - 1
        top = min(0, *(b[1] for _, b in cells)) - 1
        right = max(1, *(b[2] for _, b in cells)) + 1
        bottom = max(1, *(b[3] for _, b in cells)) + 1
        w, h = right-left, bottom-top
        sheet = Image.new("RGBA", (4*w, 2*h))
        frames = []
        for n, (paint, b) in enumerate(cells):
            x, y = (n % 4) * w, (n // 4) * h
            corner = (x+b[0]-left, y+b[1]-top)
            sheet.paste(paint, corner)
            # Pixel/alpha round-trip; catches edge clipping and accidental double blending.
            recovered = sheet.crop((*corner, corner[0]+paint.width, corner[1]+paint.height))
            if recovered.tobytes() != paint.tobytes():
                raise ValueError(f"Lost painted pixels on {name} at {n*45}°")
            frames.append({"bearing": n*45, "rect": [x,y,w,h]})
        sheetname = name.replace("'","") + ".png"
        sheet.save(output / sheetname, optimize=True)
        atlas[name] = {"image": sheetname, "pixelsPerUnit": scale,
                       "pivotInEachCell": [-left,-top], "frames": frames}
    manifest = {"origin": "top-left, positive y down", "bearing": "camera yaw, 0 faces world +Z",
                "cellOrder": "left-to-right, top row first", "objects": atlas}
    (output / "turntables.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"{len(atlas)} grounded sheets; {sum(len(v['frames']) for v in atlas.values())} verified RGBA frames")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("proof", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    pack(args.proof, args.output)
