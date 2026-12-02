"""Pixel-sized fittings for the bell dial, birch-bark messages and ballot bowl."""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[3] / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth'
INK, RUST, BRONZE, GOLD, GLINT = '#31272d', '#795546', '#aa8159', '#dbb77b', '#f4db9e'
WOOD, MOSS, PALE = '#4b3839', '#55635d', '#a5baa1'
sheet = Image.new('RGBA', (7 * 20, 20))


def bell(tilt=0, muted=False):
    tile = Image.new('RGBA', (20, 20))
    d = ImageDraw.Draw(tile)
    deep, body, rim, sun = (WOOD, '#655956', '#998574', '#b09a82') if muted else (RUST, BRONZE, GOLD, GLINT)

    def p(x, y):
        return x + round((y - 3) * tilt / 8), y

    def line(points, color):
        d.line([p(*point) for point in points], fill=color)

    def face(points, color):
        d.polygon([p(*point) for point in points], fill=color)

    d.rectangle((7, 0, 12, 2), fill=INK)
    d.line((8, 1, 11, 1), fill=BRONZE)
    face([(8,2),(11,2),(11,4),(13,5),(14,9),(15,12),(17,14),(16,16),(4,16),(2,14),(4,12),(5,8),(6,5),(8,4)], INK)
    face([(8,5),(12,5),(13,8),(13,10),(15,13),(4,14),(6,10),(6,7)], deep)
    face([(7,6),(10,5),(12,6),(12,10),(13,12),(6,13),(7,10)], body)
    line([(8,6),(7,8),(7,10)], rim)
    line([(8,5),(10,5)], sun)
    line([(5,12),(9,11),(13,11)], deep)
    line([(4,14),(7,13),(13,13),(15,14)], rim)
    line([(5,14),(7,13)], sun)
    line([(6,15),(14,15)], body)
    d.rectangle((9 - tilt, 16, 11 - tilt, 18), fill=INK)
    d.point((9 - tilt,16), fill=rim)
    return tile


def bark():
    tile = Image.new('RGBA', (20,20))
    d = ImageDraw.Draw(tile)
    d.polygon([(2,6),(11,3),(15,4),(18,13),(9,17),(5,16)], fill=INK)
    d.polygon([(3,7),(12,4),(15,5),(16,10),(7,14),(5,14)], fill='#d0b995')
    d.polygon([(5,10),(11,12),(16,6),(16,8),(12,14),(7,15)], fill='#9d8066')
    d.line([(4,7),(10,10),(14,5)], fill='#795e54')
    d.line([(7,15),(11,16),(17,13)], fill=BRONZE)
    d.line([(4,7),(9,5)],fill='#eddebd')
    return tile


def bowl():
    tile = Image.new('RGBA', (20,20))
    d = ImageDraw.Draw(tile)
    d.polygon([(2,10),(5,8),(13,7),(18,9),(18,12),(15,16),(10,18),(5,16),(2,13)], fill=INK)
    d.polygon([(3,10),(7,9),(14,8),(17,10),(13,12),(6,13)], fill=RUST)
    d.line([(3,11),(7,12),(13,11),(17,10)],fill=GOLD)
    d.line([(4,13),(7,15),(10,16),(14,14)],fill=BRONZE)
    d.polygon([(7,5),(9,2),(13,2),(14,4),(12,7),(8,8)],fill=INK)
    d.line([(8,5),(10,3),(12,3)],fill='#eee0bc')
    d.line([(8,6),(11,5),(12,4)],fill=PALE)
    return tile


def blank():
    tile = Image.new('RGBA', (20,20))
    d = ImageDraw.Draw(tile)
    d.polygon([(3,11),(5,7),(9,4),(14,4),(17,7),(17,11),(13,15),(7,16),(3,14)],fill=INK)
    d.polygon([(4,11),(8,7),(10,5),(14,5),(16,7),(14,11),(10,14),(5,14)],fill='#9b9990')
    d.polygon([(5,10),(9,6),(13,5),(15,6),(11,9),(7,11)],fill='#dbd1ba')
    d.line([(6,9),(10,6),(12,6)],fill='#efdec0')
    d.line([(7,14),(11,13),(14,11)],fill=MOSS)
    return tile


for i, image in enumerate((bell(-1), bell(), bell(1), bell(muted=True), bark(), bowl(), blank())):
    sheet.alpha_composite(image, (i * 20, 0))

def linear(v):
    v /= 255
    return round(255 * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4))

sheet.save(OUT / 'CouncilStamps.png')
r, g, b, a = sheet.split()
Image.merge('RGBA', (r.point(linear), g.point(linear), b.point(linear), a)).save(OUT / 'CouncilStampsLinear.png')
