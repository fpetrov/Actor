#!/usr/bin/env python3
"""Paint the HUD chart from the same terrain and layout used by Vigil."""

import json
from pathlib import Path
from random import Random

from PIL import Image, ImageDraw, ImageFilter


def main():
    assets = Path(__file__).resolve().parents[2] / "Agents Arena" / "Assets" / "FordFlat"
    village = json.loads((assets / "Map/Village.json").read_text())
    scale = 0.5
    size = (int(village["width"] * scale), int(village["height"] * scale))
    terrain = Image.open(assets / "Map/Ground.png").convert("RGB").resize(size, Image.Resampling.BILINEAR)
    softened = terrain.filter(ImageFilter.GaussianBlur(1.2))
    water = Image.new("L", size)
    water.putdata([255 if red + 5 < green and green + 6 < blue and blue < 95 else 0
                   for red, green, blue in softened.getdata()])
    water = water.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    shore = water.filter(ImageFilter.MaxFilter(5)).tobytes()
    random = Random(314)
    chart = Image.new("RGB", size)
    pixels = []
    for i, ((red, green, blue), river) in enumerate(zip(terrain.getdata(), water.tobytes())):
        shade = (red + green + blue - 210) * .20 + random.randint(-4, 4)
        pigment = (125, 157, 153) if river else (163, 154, 121) if shore[i] else (204, 178, 140)
        pixels.append(tuple(max(0, min(255, round(channel + shade))) for channel in pigment))
    chart.putdata(pixels)
    ink = ImageDraw.Draw(chart)

    def point(x, y):
        return round(x * scale), round(y * scale)

    for route in village["routes"]:
        points = [point(x, y) for x, y in route["points"]]
        width = max(2, round(route["width"] * scale * .53))
        ink.line(points, fill=(146, 109, 83), width=width + 3, joint="curve")
        ink.line(points, fill=(223, 194, 151), width=width, joint="curve")

    buildings = {"Belfry", "Bakehouse", "OilHouse", "Watermill", "HerbCottage", "Carpentry", "FerryHouse", "Shrine", "Granary"}
    for prop in village["objects"]:
        kind = prop["asset"]
        x, y = point(prop["x"], prop["y"])
        if kind in ("Fir", "BentFir", "Birch", "Oak", "Willow") and random.random() < .8:
            tint = (110, 125, 99) if kind in ("Fir", "BentFir") else (139, 139, 99)
            ink.polygon([(x - 4, y), (x, y - 9), (x + 4, y)], fill=tint)
            ink.line([(x, y - 2), (x, y + 2)], fill=(120, 95, 73))
        elif kind in buildings:
            ink.rectangle((x - 7, y - 5, x + 7, y + 4), fill=(154, 113, 84), outline=(91, 68, 58))
            ink.polygon([(x - 8, y - 4), (x, y - 11), (x + 8, y - 4)], fill=(134, 84, 70))
            ink.line([(x - 2, y + 4), (x - 2, y)], fill=(94, 70, 60), width=2)

    chart.save(assets / "Resources/FordFlat/Hearth/VillageChart.png", optimize=True)


if __name__ == "__main__":
    main()
