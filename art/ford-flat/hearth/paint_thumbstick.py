"""Embossed thumbstick with a translucent well and a separate movable leather cap."""
import math
from pathlib import Path
from PIL import Image, ImageDraw

out = Path(__file__).resolve().parents[3] / "Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth"
atlas = Image.new("RGBA", (256, 128))
pen = ImageDraw.Draw(atlas)
ink, hide, brass, light = "#31272d", "#795546", "#aa8159", "#dbb77b"
def rim(box, fill, outline):
    pen.ellipse(box, fill=fill, outline=outline)
def compass(cx, cy, size, color):
    pen.polygon([(cx, cy-size), (cx+2, cy-2), (cx+size, cy), (cx+2, cy+2),
                 (cx, cy+size), (cx-2, cy+2), (cx-size, cy), (cx-2, cy-2)], fill=color)

# The pad uses the brass bezel, warm edge light and hand stitching of the role medallions.
rim((1, 1, 81, 81), "#493a39e6", "#31272de6")
rim((3, 3, 79, 79), "#795546d5", "#aa8159ee")
pen.arc((3, 3, 79, 79), 205, 300, fill=light, width=1)
rim((6, 6, 76, 76), "#403638ad", "#382e33ee")
rim((10, 10, 72, 72), "#352c317a", "#856757c5")
for angle in range(0, 360, 15):
    a = math.radians(angle)
    x, y = round(41+32*math.cos(a)), round(41+32*math.sin(a))
    pen.line((x, y, x+1, y), fill="#b39371b0")
for quarter in range(4):
    a = quarter*math.pi/2
    dx, dy = math.cos(a), math.sin(a)
    def point(forward, side):
        return (round(41+forward*dx-side*dy), round(41+forward*dy+side*dx))
    pen.polygon([point(33, 0), point(38, -3), point(39, 0), point(38, 3)], fill=brass, outline=ink)
    pen.point(point(37, -1), fill=light)
# The cap is a separate atlas region. Highlights always face the same in-game light.
rim((89, 6, 119, 36), "#31272da6", "#31272d84")
rim((88, 3, 118, 33), brass, ink)
pen.arc((90, 5, 116, 31), 165, 287, fill=light, width=2)
rim((92, 7, 114, 29), "#6d4e45", "#493a39")
pen.arc((94, 9, 112, 27), 20, 127, fill="#936d55")
compass(103, 18, 7, ink)
compass(103, 17, 6, brass)
pen.line((103, 13, 103, 17), fill=light)
pen.point((102, 17), fill="#f4db9e")
# Each tool plate has its own aspect ratio; the compass ears keep the full invisible
# thumb hit region while their painted faces follow the much slimmer compass housing.
def plate(x, y, w, h, pressed):
    def outline(inset, cut):
        l, t, r, b = x+inset, y+inset, x+w-inset-1, y+h-inset-1
        return [(l+cut,t),(r-cut,t),(r,t+cut),(r,b-cut),(r-cut,b),(l+cut,b),(l,b-cut),(l,t+cut)]
    pen.polygon(outline(0,5), fill=ink)
    pen.polygon(outline(1,4), fill="#725447")
    pen.polygon(outline(3,3), fill="#523f3e" if pressed else "#443537")
    pen.line((x+6,y+1,x+w-9,y+1), fill="#9c775a")
    pen.line((x+6,y+h-4,x+w-7,y+h-4), fill="#6a4b40")
    pen.line((x+3,y+6,x+3,y+h-7), fill="#5e4540")
    for sx, sy in [(x+5,y+4),(x+w-6,y+4),(x+5,y+h-6),(x+w-6,y+h-6)]:
        pen.rectangle((sx-1,sy-1,sx+1,sy+1), fill="#473636")
        pen.point((sx-1,sy-1), fill=brass)
        pen.point((sx,sy), fill=light if pressed else "#9a7558")
    if pressed:
        pen.line((x+w//2-6,y+h-3,x+w//2+6,y+h-3), fill=light)
for pressed in (False, True):
    y = 61 if pressed else 3
    plate(125, y, 57, 42, pressed)
    plate(184, y, 42, 26, pressed)
    plate(1 if not pressed else 76, 86, 72, 42, pressed)
atlas.save(out/"Thumbstick.png")
def linear(channel):
    value = channel/255
    return round(255*(value/12.92 if value<=.04045 else ((value+.055)/1.055)**2.4))
r, g, b, a = atlas.split()
Image.merge("RGBA", (r.point(linear), g.point(linear), b.point(linear), a)).save(out/"ThumbstickLinear.png")
