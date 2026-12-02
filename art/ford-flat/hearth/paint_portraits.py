"""Paint the named council likenesses on a 24 px grid, in the order of the village trades."""
from pathlib import Path

from PIL import Image, ImageDraw


HEARTH = Path(__file__).resolve().parents[3] / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth'
CELL = 24
INK = '#342a30'
# The four fabric inks are the turned edge, shade, local colour and window-side light.
CRIMSON = ('#582d38', '#793741', '#a45050', '#be6b5c')
CREAM = ('#817172', '#b29b90', '#d8bfab', '#f0d9be')
INDIGO = ('#414258', '#555778', '#747ba3', '#9c9db8')
FLAX = ('#6e6269', '#91838a', '#b4a39e', '#d1c0b4')
OCHRE = ('#654336', '#85583f', '#a87550', '#c09063')
SLATE = ('#423b4a', '#554b5b', '#716371', '#92848a')
MOSS = ('#4b4c46', '#66665a', '#828172', '#9b9781')
HIDE = ('#5a3d37', '#785045', '#9a6852', '#b58a67')
BRASS = '#d2a775'


def shoulders(d, cloth):
    edge, shade, local, light = cloth
    shape = [(1,21),(2,19),(4,17),(8,16),(10,15),(15,15),(16,16),
             (20,17),(22,19),(22,21),(20,22),(3,22)]
    d.polygon(shape, fill=INK)
    d.polygon([(2,20),(4,18),(9,16),(15,16),(20,18),(21,20),(21,21),(3,21)], fill=shade)
    d.polygon([(3,19),(6,17),(10,16),(12,18),(10,21),(3,21)], fill=local)
    d.line([(4,19),(6,18),(8,17)], fill=light)
    d.line([(20,18),(19,19),(18,21)], fill=edge)
    d.line([(5,21),(6,19)], fill=shade)


def apron(d, cloth):
    edge, shade, local, light = cloth
    d.line([(7,16),(8,18),(8,20)], fill=edge, width=2)
    d.line([(8,16),(9,18),(9,19)], fill=light)
    d.line([(16,16),(16,19)], fill=edge, width=2)
    d.line([(16,17),(16,18)], fill=local)
    d.polygon([(7,19),(17,19),(18,21),(7,21)], fill=local)
    d.line([(8,19),(13,19)], fill=light)
    d.line([(16,20),(17,21)], fill=shade)


def corded_cloak(d, cloth):
    edge, shade, local, light = cloth
    d.polygon([(7,16),(10,16),(13,19),(10,20),(5,18)], fill=local)
    d.line([(6,18),(10,20),(12,19)], fill=edge)
    d.line([(6,17),(9,18)], fill=light)
    d.polygon([(16,16),(19,18),(16,20),(13,19)], fill=shade)
    d.line([(14,19),(16,20),(18,19)], fill=edge)
    d.point((12,19), fill=BRASS)
    d.line((12,20,11,21), fill=edge)


def face(d, skin, hair):
    shadow, tone, light, blush = skin
    deep, strand = hair
    d.polygon([(7,7),(10,6),(16,6),(18,8),(18,13),(16,16),(14,17),
               (10,17),(8,15),(6,14),(5,12),(6,10)], fill=deep)
    d.polygon([(9,14),(15,14),(14,18),(11,18),(9,16)], fill=shadow)
    d.line([(11,16),(13,17),(14,16)], fill=tone)
    d.polygon([(8,8),(15,7),(17,9),(17,13),(16,15),(14,16),(11,16),
               (9,15),(8,13),(7,13),(6,12),(7,11),(8,11)], fill=shadow)
    d.polygon([(9,9),(15,8),(16,9),(16,11),(17,12),(16,13),(16,14),
               (14,15),(12,15),(10,14),(9,12)], fill=tone)
    d.polygon([(9,9),(14,8),(16,9),(14,10),(11,11),(10,13),(9,12)], fill=light)
    d.point((7,12), fill=blush)
    d.line((10,10,11,10), fill=strand)
    d.point((11,11), fill=INK)
    d.point((15,11), fill=deep)
    d.line((13,11,13,12), fill=light)
    d.point((14,13), fill=shadow)
    d.line((10,13,11,13), fill=blush)
    d.line((13,14,14,14), fill=shadow)
    d.point((15,15), fill=tone)


def cap(d, contour, body, middle, gleam, cloth):
    edge, shade, local, light = cloth
    d.polygon(contour, fill=INK)
    d.polygon(body, fill=shade)
    d.polygon(middle, fill=local)
    d.line(gleam, fill=light)


def watch_cap(d):
    cap(d, [(4,9),(5,6),(7,4),(10,2),(14,2),(18,4),(19,7),(18,10),
            (14,9),(10,9),(6,11),(4,11)],
        [(5,9),(6,6),(10,3),(14,3),(17,5),(18,7),(17,9),(13,8),(8,9),(5,10)],
        [(6,7),(8,5),(10,3),(14,3),(16,4),(16,6),(13,6),(9,8)],
        [(8,6),(10,4),(13,4)], CRIMSON)
    d.line([(5,9),(9,7),(14,6),(17,7)], fill=CRIMSON[0])
    d.line([(6,9),(9,8),(12,7)], fill=CRIMSON[2])
    d.point((16,7), fill=CRIMSON[2])


def baker_coif(d):
    cap(d, [(4,7),(4,5),(6,3),(8,3),(9,2),(15,2),(17,3),(19,5),(19,7),
            (17,9),(15,9),(10,8),(6,10),(5,9)],
        [(5,7),(5,5),(7,4),(10,3),(14,3),(17,4),(18,6),(16,8),(11,7),(7,9)],
        [(6,6),(7,4),(10,3),(14,3),(16,4),(17,5),(15,6),(10,7),(7,7)],
        [(7,5),(9,4),(12,4)], CREAM)
    d.point((15,4), fill=CREAM[3])
    d.line([(6,8),(10,7),(14,7),(17,8)], fill=CREAM[0])
    d.line([(8,8),(11,7),(13,7)], fill=CREAM[2])
    d.line([(5,9),(5,12),(4,14)], fill=CREAM[1])
    d.point((5,13), fill=CREAM[0])
    d.point((4,15), fill=CREAM[0])


def hood(d, cloth):
    cap(d, [(4,15),(5,10),(5,7),(7,4),(10,2),(13,1),(16,3),(18,6),
            (19,10),(18,15),(19,17),(16,16),(17,12),(16,10),(14,8),(11,8),(8,10),(8,14),(10,16),(8,17)],
        [(5,15),(6,10),(6,7),(8,4),(11,3),(13,2),(16,4),(17,7),(18,10),
         (18,15),(17,15),(17,10),(15,8),(14,7),(11,7),(8,9),(7,12),(8,15),(8,16)],
        [(6,10),(7,6),(10,4),(12,3),(14,3),(16,5),(17,8),(15,7),(13,6),(10,7),(8,8)],
        [(7,7),(9,5),(12,4)], cloth)
    d.line([(7,10),(9,8),(11,7),(14,7)], fill=cloth[1])
    d.line([(5,15),(6,13),(6,11)], fill=cloth[2])


def mill_cap(d):
    cap(d, [(4,6),(5,4),(8,3),(10,2),(14,2),(18,3),(20,5),(19,7),
            (16,9),(12,9),(8,10),(5,9)],
        [(5,6),(6,5),(9,3),(14,3),(18,4),(19,5),(18,6),(14,7),(9,8),(6,8)],
        [(6,6),(8,4),(11,3),(14,3),(16,4),(17,5),(14,6),(10,7),(7,7)],
        [(8,5),(11,4),(13,4)], FLAX)
    d.line([(6,8),(10,7),(17,6),(18,6)], fill=FLAX[0])
    d.line([(8,9),(12,8),(17,7)], fill=FLAX[2])
    d.point((6,7), fill=FLAX[3])


def brimless_cap(d):
    cap(d, [(4,8),(5,5),(7,3),(10,2),(15,2),(18,4),(18,6),(19,8),
            (18,10),(16,9),(13,8),(9,9),(7,10),(5,10)],
        [(5,8),(6,5),(9,3),(14,3),(17,4),(17,7),(18,8),(16,8),(13,7),(8,8),(6,9)],
        [(6,7),(7,5),(10,3),(14,3),(16,4),(16,6),(12,6),(9,7)],
        [(8,5),(10,4),(13,4)], SLATE)
    d.line([(6,9),(9,7),(13,6),(16,7),(17,8)], fill=SLATE[0])
    d.line([(7,9),(9,8),(12,7)], fill=SLATE[2])


# Cropped shoulders instead of a round trade badge; each face keeps the same eye line.
FAIR = ('#986a57','#c99879','#e6be97','#cc9379')
WARM = ('#895841','#b8805f','#d6a57c','#bd8067')
ROSY = ('#a16b60','#d39a83','#edc4a6','#d38e7a')
BRONZED = ('#895c52','#ba846c','#d7a68b','#bf8274')
EARTH = ('#553e3a','#8d6653')
CHESTNUT = ('#563731','#8b5944')
GREY = ('#555054','#8b7e79')


HONEY = ('#73503d','#ad7f58','#d2ae7c')
ASH = ('#61585b','#a1958b','#c9b9a3')
AUBURN = ('#663e37','#99614c','#bf8260')
PEAT = ('#47383b','#6a5050','#94736a')
OLIVE = ('#855c4c','#ac7a63','#d1a483','#bc7e69')


def pointed_beard(d, hair):
    edge, local, light = hair
    d.polygon([(8,12),(10,14),(12,14),(13,13),(15,13),(16,14),
               (16,16),(14,18),(12,18),(10,17),(9,15)], fill=edge)
    d.polygon([(9,13),(10,14),(12,15),(15,14),(15,16),(13,17),
               (12,17),(11,16)], fill=local)
    d.line([(9,13),(11,15),(12,15)], fill=light)
    d.point((14,14), fill=light)
    d.point((13,17), fill=light)


def moustache(d, hair):
    edge, local, light = hair
    d.line([(10,14),(11,13),(13,13),(14,14),(15,13),(16,14)], fill=edge)
    d.line([(10,14),(11,14),(12,13)], fill=local)
    d.point((15,13), fill=light)


def side_lock(d, hair):
    edge, local, light = hair
    d.line([(7,9),(6,10),(7,11),(7,13),(8,14)], fill=edge, width=2)
    d.line([(7,9),(6,10),(7,11),(7,13)], fill=local)
    d.point((7,10), fill=light)


def braid(d, x, y, hair, ribbon):
    edge, local, light = hair
    d.line([(x,y),(x+1,y+2),(x,y+4),(x+1,y+7)], fill=edge, width=3)
    d.line([(x,y),(x+1,y+2),(x,y+3),(x+1,y+4),(x,y+5)], fill=local)
    d.point((x,y+1), fill=light)
    d.point((x,y+4), fill=light)
    d.line((x,y+6,x+1,y+6), fill=ribbon)


def neckerchief(d, cloth):
    edge, shade, local, light = cloth
    d.polygon([(8,16),(10,17),(14,17),(17,15),(16,18),(12,20),(9,19)], fill=edge)
    d.polygon([(9,17),(12,18),(16,16),(15,18),(12,19),(10,18)], fill=local)
    d.line([(10,17),(12,18),(14,17)], fill=light)
    d.line([(13,19),(15,20),(16,20)], fill=shade)


def paint(trade, person):
    cell = Image.new('RGBA', (CELL, CELL))
    d = ImageDraw.Draw(cell)
    if trade == 'Lamplighter':
        shoulders(d, SLATE)
        apron(d, OCHRE)
        face(d, (WARM,FAIR,OLIVE)[person], CHESTNUT)
        d.line([(8,14),(10,15),(12,16),(15,16),(16,15)], fill=CHESTNUT[0])
        d.line([(9,14),(11,15),(13,15)], fill=CHESTNUT[1])
        d.point((13,14), fill=WARM[2])
        if person == 1:  # Fadey wears his grey whiskers over a dark neck cloth.
            neckerchief(d, SLATE)
            side_lock(d, ASH)
            moustache(d, ASH)
            d.line((11,16,14,16), fill=ASH[1])
        elif person == 2:
            neckerchief(d, CRIMSON)
            pointed_beard(d, PEAT)
        watch_cap(d)
        if person == 1:
            d.line([(14,3),(16,5),(16,6)], fill=CRIMSON[0])
        elif person == 2:
            d.line([(5,8),(8,6),(12,6)], fill=CRIMSON[3])
    elif trade == 'Baker':
        shoulders(d, SLATE)
        apron(d, CREAM)
        face(d, (FAIR,OLIVE,ROSY)[person], EARTH)
        d.line([(7,9),(6,10),(6,11)], fill=EARTH[1])
        d.point((15,13), fill=FAIR[3])
        d.point((14,14), fill=EARTH[1])
        baker_coif(d)
        if person == 1:  # Timofey, the dark-bearded baker with the wine scarf.
            neckerchief(d, CRIMSON)
            pointed_beard(d, PEAT)
            d.line([(8,10),(8,12),(9,13)], fill=PEAT[1])
            d.line([(6,5),(8,4),(10,4)], fill=CREAM[3])
        elif person == 2:
            neckerchief(d, OCHRE)
            side_lock(d, ASH)
            moustache(d, ASH)
            d.line([(8,3),(9,4),(9,5)], fill=CREAM[1])
    elif trade == 'Herbalist':
        shoulders(d, INDIGO)
        corded_cloak(d, INDIGO)
        face(d, (ROSY,OLIVE,FAIR)[person], CHESTNUT)
        d.line([(9,8),(9,10),(8,12),(8,15),(9,16)], fill=CHESTNUT[1])
        d.point((13,14), fill='#aa695f')
        hood(d, INDIGO)
        if person == 1:
            braid(d, 7, 12, AUBURN, CRIMSON[2])
            d.line([(8,11),(9,10),(9,9)], fill=AUBURN[1])
            d.point((12,19), fill=CRIMSON[3])
        elif person == 2:
            braid(d, 16, 12, HONEY, INDIGO[3])
            d.line([(9,9),(11,8),(13,8)], fill=HONEY[1])
            d.line((12,18,13,18), fill=CREAM[2])
    elif trade == 'Miller':
        shoulders(d, SLATE)
        apron(d, FLAX)
        face(d, (ROSY,WARM,FAIR)[person], GREY)
        d.line((8,10,8,13), fill=GREY[1])
        d.line([(11,14),(12,13),(13,13),(14,14),(15,13)], fill=GREY[1])
        d.line((10,15,12,16), fill=GREY[0])
        if person == 1:
            neckerchief(d, SLATE)
            pointed_beard(d, AUBURN)
        elif person == 2:
            side_lock(d, ASH)
            pointed_beard(d, ASH)
        mill_cap(d)
        if person == 1:
            d.line([(6,6),(7,5),(10,4)], fill=FLAX[1])
        elif person == 2:
            d.line([(15,4),(17,5),(18,5)], fill=CREAM[2])
    elif trade == 'BellKeeper':
        shoulders(d, MOSS)
        corded_cloak(d, MOSS)
        face(d, (BRONZED,FAIR,WARM)[person], EARTH)
        d.line([(9,13),(10,15),(12,16),(14,16),(16,14)], fill=EARTH[0])
        d.line([(10,14),(12,15),(14,15)], fill=EARTH[1])
        hood(d, OCHRE)
        if person == 1:
            pointed_beard(d, ASH)
            d.line([(8,9),(8,11),(9,12)], fill=ASH[1])
        elif person == 2:
            neckerchief(d, FLAX)
            moustache(d, PEAT)
            d.line([(7,13),(8,15),(9,15)], fill=PEAT[1])
    elif trade == 'Carpenter':
        shoulders(d, FLAX)
        apron(d, HIDE)
        face(d, (ROSY,WARM,OLIVE)[person], CHESTNUT)
        d.line([(7,11),(8,12),(8,13)], fill=CHESTNUT[1])
        d.point((14,14), fill='#975f52')
        brimless_cap(d)
        if person == 1:
            neckerchief(d, CREAM)
            pointed_beard(d, AUBURN)
            side_lock(d, AUBURN)
        elif person == 2:
            neckerchief(d, INDIGO)
            side_lock(d, PEAT)
            moustache(d, PEAT)
            d.line([(6,8),(8,7),(11,7)], fill=SLATE[3])
    return cell


def to_linear(value):
    value /= 255
    return round(255 * (value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4))


def main():
    jobs = ('Lamplighter','Baker','Herbalist','Miller','BellKeeper','Carpenter')
    sheet = Image.new('RGBA', (CELL * len(jobs), CELL * 3))
    for index, job in enumerate(jobs):
        for person in range(3):
            cell = paint(job, person)
            left, top, right, bottom = cell.getbbox()
            assert left == 1 and right == 23 and 1 <= top <= 2 and bottom == 23, job
            assert cell.getpixel((11,11))[3] and cell.getpixel((15,11))[3], job
            sheet.paste(cell, (CELL * index, CELL * person))
    sheet.save(HEARTH / 'CouncilPortraits.png', optimize=True)
    r, g, b, a = sheet.split()
    Image.merge('RGBA', (r.point(to_linear), g.point(to_linear), b.point(to_linear), a)).save(
        HEARTH / 'CouncilPortraitsLinear.png', optimize=True)


if __name__ == '__main__':
    main()
