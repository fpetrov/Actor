"""Transfer the village's Aseprite brushwork onto the actual surfaces of the orbit set."""
from pathlib import Path
import random
import struct
import zlib

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[2]
BUILDINGS = ROOT / 'Agents Arena/Assets/Art/Ford/Buildings'
OUT = ROOT / 'Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Workshop.png'
CELL = 128
atlas = Image.new('RGBA', (CELL * 8, CELL * 4))
rng = random.Random(6073)


def painted_layer(name):
    """The opaque building and its painted details live on the first cel of frame zero."""
    data = (BUILDINGS / (name + '.aseprite')).read_bytes()
    pos = 144
    for _ in range(struct.unpack_from('<H', data, 134)[0]):
        length, kind = struct.unpack_from('<IH', data, pos)
        if kind == 0x2005:
            layer, x, y, opacity, kind = struct.unpack_from('<HhhBH', data, pos + 6)
            assert (layer, x, y, opacity, kind) == (0, 0, 0, 255, 2)
            size = struct.unpack_from('<HH', data, pos + 22)
            return Image.frombytes('RGBA', size, zlib.decompress(data[pos + 26:pos + length]))
        pos += length
    raise ValueError(f'Missing painted cel in {name}')


def put(slot, image):
    atlas.paste(image.resize((CELL, CELL), Image.Resampling.NEAREST), (slot % 8 * CELL, slot // 8 * CELL))


def surface(source, rect):
    patch = source.crop(rect)
    assert patch.getchannel('A').getextrema() == (255, 255), rect
    return patch.convert('RGB')


def repeat(tile, size, stagger=0):
    result = Image.new('RGB', size)
    w, h = tile.size
    for row, y in enumerate(range(0, size[1], h)):
        for x in range(-w + stagger * (row % 2), size[0], w):
            result.paste(tile, (x, y))
    return result


def grade(image, shadow, mid, light):
    # Preserve original contiguous brush clusters while making a second material.
    return ImageOps.colorize(ImageOps.grayscale(image), shadow, light, mid, blackpoint=37, midpoint=92, whitepoint=151)


def limewash():
    # Larger flaking patches expose lime in warm chalk and wood ash; keep most of it quiet.
    image = Image.new('RGB', (45, 45), '#97847a')
    pen = ImageDraw.Draw(image)
    for dark, light, x, y in [('#746968', '#b09a84', 2, 30), ('#877772', '#aa9582', 22, 9),
                                 ('#81716b', '#a18e7e', 28, 32), ('#837477', '#b39c86', 8, 17)]:
        for _ in range(12):
            u, v = x + rng.randrange(-5, 6), y + rng.randrange(-3, 4)
            length = rng.randrange(2, 7)
            pen.line((u, v, u+length, v), fill=dark)
            pen.line((u+1, v+1, u+length-1, v+1), fill=light)
    for k in range(65):
        x, y = rng.randrange(45), rng.randrange(45)
        pen.line((x, y, x + k%3, y), fill=rng.choice(('#9c8a7c', '#928079', '#a28c7a')))
    return image


def fabric(dyed, shadows, stripe):
    image = Image.new('RGB', (44, 40), dyed)
    pen = ImageDraw.Draw(image)
    for x in range(0, 44, 11):
        pen.polygon([(x, 0), (x+4, 0), (x+2, 16), (x+3, 28), (x+1, 39), (x, 39)], fill=shadows)
        pen.line([(x+5, 0), (x+4, 8), (x+4, 21)], fill=stripe)
    for y in [29, 35]:
        pen.line((0, y, 43, y), fill=stripe)
    for x in range(1, 44, 9):
        pen.line([(x, 32), (x+2, 30), (x+5, 33), (x+7, 31)], fill=stripe)
    return image


def sign():
    im = Image.new('RGB', (32, 32), '#38434a')
    d = ImageDraw.Draw(im)
    d.rectangle((1,1,30,30), outline='#a58d6b')
    d.rectangle((3,3,28,28), outline='#566661')
    d.polygon([(4,17),(8,19),(11,18),(14,16),(18,16),(20,15),(20,13),(17,11),(17,8),
               (19,6),(22,6),(24,8),(23,10),(21,10),(20,9),(19,10),(22,13),(23,17),
               (21,20),(17,22),(11,23),(7,21)], fill='#e3cf9e')
    d.polygon([(7,18),(10,19),(14,17),(17,17),(15,20),(11,21),(9,20)], fill='#a39783')
    d.polygon([(23,8),(27,10),(24,11),(22,10)], fill='#c99757')
    d.point((21,8), fill='#413943')
    d.line((7,25,22,25),fill='#78817b')
    return im


granary = painted_layer('Granary')
bakery = painted_layer('Bakehouse')
carpenter = painted_layer('Carpentry')
herbs = painted_layer('HerbCottage')
ferry = painted_layer('FerryHouse')
oil = painted_layer('OilHouse')

# Material slots follow FordOrbitBuildings.Paint. Source rectangles are in the native sprite grid.
log = surface(granary, (30, 52, 43, 67))
put(0, repeat(log, (39, 45), 6))
put(1, limewash())
stone = Image.new('RGB', (42, 32), '#463e47')
d = ImageDraw.Draw(stone)
for row in range(4):
    for col in range(-1,4):
        x,y = 14*col + 7*(row%2), 8*row
        base = rng.choice(('#74676d','#716470','#807079','#827473'))
        d.polygon([(x+2,y+1),(x+10,y),(x+13,y+2),(x+12,y+5),(x+9,y+7),(x+1,y+6),(x,y+4)],fill=base)
        d.line([(x+2,y+2),(x+4,y+1),(x+8,y+1)],fill='#9e8d89')
        d.line([(x+2,y+6),(x+8,y+6),(x+10,y+5)],fill='#5d5360')
put(2, stone)
def slate_courses(clay=False):
    # Sample the complexion of the original slates. Lay each cropped stone separately:
    # the lap on the flat front-view sprite would otherwise become a continuous stripe
    # when projected obliquely. Native dots are sized for seven courses at playing zoom.
    cast = random.Random(673 if clay else 663)
    image = Image.new('RGB',(104,50))
    pen = ImageDraw.Draw(image)
    if clay:
        seam, nick = '#59454a', '#a57c6c'
        stock = ['#7f615d','#80625f','#84645e','#83625c','#775b58']
        deposits = '#9b7665'
    else:
        seam, nick = '#4a4153', '#978797'
        stock = ['#726778','#786c7e','#72697c','#776b79','#696376']
        deposits = '#8d8190'
    image.paste(seam,(0,0,104,50))

    def tone(rgb, delta):
        values = bytes.fromhex(rgb[1:])
        return tuple(max(0,min(255,v+delta)) for v in values)

    for course in range(7,-2,-1):
        top = course*7 - 4
        start = -13 if course%2==0 else -7
        while start < 104:
            width = cast.choice([9,10,11,11,12,13])
            end = start + width
            bottom = top + cast.choice([7,8,8,8])
            chip = cast.choice([0,0,0,0,1])
            stone = cast.choice(stock)
            # The thin lip (the darkest colour) is under the plate. The two side edges
            # remain close to the stone value, so an oblique pitch reads as overlapping
            # slates instead of individual pieces of rounded paving.
            pen.rectangle((start,top,end-1,bottom),fill=tone(stone,-16))
            pen.line((start+1,bottom,end-3-chip,bottom),fill=seam)
            sample=cast.randrange(27,110)
            for y in range(top,bottom):
                sy=24+min(5, (y-top)*6//(bottom-top))
                for x in range(start,end):
                    pigment=carpenter.getpixel((sample+(x-start)%8,sy))[0]
                    grain=(pigment-109)//3
                    value=grain+(-14 if y<=top+2 else 2)
                    pen.point((x,y),fill=tone(stone,value))
            # A closed lap occasionally shows a fine fissure, strongest at its foot.
            pen.line((start,top+2,start,bottom-2),fill=tone(stone,-cast.choice([9,13,17,21])))
            if cast.random()<.48:
                pen.line((start,bottom-2,start,bottom-1),fill=tone(stone,-22))
            length=cast.randrange(3,max(4,width-3))
            x1=start+cast.choice([1,2,3])
            pen.line((x1,bottom-1,min(x1+length,end-2),bottom-1),fill=tone(stone,cast.choice([7,12,15])))
            if chip:
                pen.point((end-1,bottom-1),fill=seam)
            if cast.random()<.21:
                pen.line((x1,bottom-1,x1+2,bottom-1),fill=nick)
            if cast.random()<.12:
                pen.line([(end-5,top+4),(end-4,top+3),(end-2,top+3)],fill=deposits)
            start = end
    return image


put(3, slate_courses())
oak = surface(bakery, (71, 100, 79, 118))
put(4, repeat(oak, (32, 36), 3))
put(5, slate_courses(clay=True))
brick = surface(bakery, (40, 49, 54, 64))
put(6, repeat(brick, (42, 30), 7))
iron = Image.new('RGB',(24,24),'#494451')
d=ImageDraw.Draw(iron)
for x,y in [(2,4),(14,7),(6,18),(18,22)]:
    d.line((x,y,x+3,y),fill='#645c65')
    d.point((x+1,y-1),fill='#797077')
put(7, iron)
put(8, surface(ferry, (30, 21, 102, 46)))
beam = surface(oil, (72, 55, 76, 85))
put(9, repeat(beam, (12, 30)))
put(10, sign())
put(11, surface(herbs, (32, 69, 36, 73)))
put(12, fabric('#915650', '#683e43', '#c09275'))
put(13, fabric('#52616f', '#3b4958', '#93988b'))

endgrain = Image.new('RGB', (24,24), '#8e6c53')
d = ImageDraw.Draw(endgrain)
for box, c in [((1,0,23,23),'#5c4846'),((3,2,20,20),'#a48264'),((6,5,17,18),'#77594c'),
               ((6,7,15,17),'#ae8867'),((9,8,15,13),'#705147')]:
    d.arc(box, 112, 408, fill=c)
d.line([(12,12),(13,14),(13,16),(16,18),(17,23)],fill='#493b3e')
put(14, endgrain)
put(15, grade(repeat(oak, (32,36)), '#2d2935', '#4a3c42', '#6b5450'))
put(16, surface(oil, (47, 50, 72, 89)))        # Iron straps, knocker and reflected light
put(17, surface(herbs, (22, 67, 28, 81)))      # Weathered green shutters
put(18, surface(carpenter, (20, 50, 26, 56)))  # Pegged ends of the cornice
put(19, surface(herbs, (89, 94, 111, 101)))    # Planter staves
# Cut foliage along the strokes of the original cottage painting. Exclude wall between stems.
silhouette = [(0,15),(0,12),(2,12),(2,9),(5,10),(5,7),(6,7),(8,9),(8,5),(10,7),
              (10,11),(12,10),(13,8),(15,8),(15,5),(13,5),(13,3),(16,4),(17,3),
              (18,4),(18,1),(20,0),(21,3),(23,2),(24,3),(23,5),(25,5),(25,7),
              (23,8),(23,9),(25,9),(25,11),(23,11),(22,14),(20,14),(20,16),(1,16)]
blossoms = herbs.crop((84, 77, 110, 94))
mask = Image.new('L', blossoms.size)
ImageDraw.Draw(mask).polygon(silhouette, fill=255)
blossoms.putalpha(mask)
put(20, blossoms)
put(21, grade(beam, '#3c3038', '#6e4e4a', '#b18b6d'))
put(22, fabric('#55636c', '#374654', '#b6a183'))
# The miller's stamp and the axe marks on the coping are legible at a few screen pixels.
put(23, surface(bakery, (109, 113, 118, 124)))
crown = Image.new('RGB',(17,10),'#7c7179')
d=ImageDraw.Draw(crown)
d.polygon([(0,0),(16,0),(15,2),(9,3),(5,2),(1,4)],fill='#93818a')
d.polygon([(11,5),(15,3),(16,3),(16,9),(9,9),(12,8)],fill='#6b606c')
d.line([(2,4),(4,3),(8,3)],fill='#ab978e')
d.line([(0,1),(2,2),(3,4),(4,4)],fill='#665766')
d.line((8,7,11,7),fill='#91818a')
put(24, crown)
atlas.save(OUT, optimize=True)
