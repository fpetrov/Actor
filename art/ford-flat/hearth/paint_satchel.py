"""Hand-painted equipment icons. Geometry is authored in the same 20 px cell as a villager's hand props."""
from pathlib import Path
import sys
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[3]
out = root / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth'
ink = '#352932'
shade = '#55434a'
iron = '#77747a'
silver = '#b3aaa0'
light = '#e7d4ac'
cream = '#cbb48f'
brown = '#785547'
wood = '#a37655'
gold = '#c99a66'
sage = '#7f937c'
jade = '#acd2aa'
images = {}


def begin(name):
    global draw
    images[name] = Image.new('RGBA', (20, 20))
    draw = ImageDraw.Draw(images[name])


def poly(points, fill, edge=None):
    draw.polygon(points, fill=fill, outline=edge)


def line(points, color):
    draw.line(points, fill=color, width=1)


def dot(x, y, color):
    draw.point((x, y), fill=color)


begin('Oil')
# Ochre earthenware cruet with a loop handle, cork and wax seal.
poly([(11,6),(15,5),(17,6),(18,9),(17,11),(14,13),(12,12)], ink)
line([(13,7),(16,7),(16,9),(14,11)], gold)
line([(15,6),(16,6)], cream)
poly([(6,2),(10,2),(11,3),(11,6),(14,8),(15,12),(14,15),(12,17),(7,18),(4,16),(3,12),(4,9),(7,6)], wood,ink)
poly([(6,9),(9,7),(11,8),(12,11),(11,14),(8,16),(5,15),(5,11)],gold)
line([(6,10),(8,8),(9,8)],light)
line([(4,12),(5,15),(7,16)],cream)
line([(12,15),(11,16),(8,17)],brown)
line([(7,3),(10,3)],cream)
line([(7,5),(10,5)],shade)
line([(7,6),(10,6)],gold)
dot(12,10,'#a05e49')

begin('Bread')
poly([(1,12),(3,9),(4,7),(8,5),(10,4),(14,3),(17,4),(18,6),(18,10),(15,13),(12,14),(9,16),(5,17),(2,16)],wood,ink)
poly([(3,11),(5,8),(10,6),(13,5),(16,5),(17,7),(15,10),(12,12),(8,14),(4,15),(3,14)],gold)
line([(4,11),(6,9),(7,9)],light)
line([(8,7),(9,8),(10,10)],brown)
line([(7,7),(8,8),(9,10)],light)
line([(12,5),(13,6),(14,8)],brown)
line([(11,6),(12,6),(13,8)],light)
line([(4,11),(5,12),(6,14)],brown)
dot(15,5,light); dot(16,9,cream); dot(8,13,cream)
line([(6,16),(10,14),(13,13)],brown)

begin('Bandage')
poly([(2,13),(5,9),(9,6),(14,4),(17,6),(18,9),(17,11),(14,13),(16,15),(15,17),(12,17),(9,14),(7,16),(4,17),(2,16)],cream,ink)
poly([(8,8),(12,5),(15,5),(16,7),(13,8),(9,11)],light)
line([(11,8),(14,6),(15,6)],cream)
line([(9,8),(11,10),(12,13)],shade)
line([(12,8),(13,10),(14,11)],'#a69483')
poly([(3,12),(6,9),(8,9),(10,11),(10,13),(7,15),(5,16),(3,15)],light,shade)
line([(4,13),(6,11),(8,11),(8,13),(6,14),(5,13),(6,12)],'#998879')
line([(11,14),(13,16),(15,16)],'#a89788')
line([(15,12),(13,13),(15,15)],cream)

begin('Flour')
poly([(6,2),(9,3),(12,2),(13,3),(11,6),(13,8),(16,12),(17,15),(15,17),(10,18),(5,17),(3,15),(4,11),(7,7)],cream,ink)
poly([(7,8),(10,7),(12,9),(13,13),(12,16),(7,16),(5,15),(5,12)],light)
line([(7,4),(9,5),(12,4)],'#a3907d')
line([(7,6),(11,6),(13,7)],brown)
line([(14,10),(15,12),(15,15),(13,16)],'#a3907d')
line([(8,14),(11,10)],brown)
line([(8,12),(8,10),(9,11)],wood)
line([(9,13),(11,13),(12,12)],wood)
dot(12,9,gold)

begin('Crossbow')
# Curved steel limbs, thin bowstring, fletched bolt and forked stock.
line([(1,6),(5,3),(10,2),(13,3),(15,6),(16,12),(15,16)],ink)
line([(2,6),(6,4),(10,3),(13,4),(14,7),(15,12),(15,14)],iron)
line([(3,5),(7,3),(10,3)],silver)
line([(14,6),(15,10)],silver)
line([(2,7),(6,11),(10,14),(14,16)],shade)
line([(3,8),(6,10),(9,13),(14,15)],cream)
poly([(2,16),(6,12),(8,11),(12,5),(14,3),(15,4),(14,7),(10,12),(8,13),(5,17),(3,18)],wood,ink)
line([(4,16),(7,13),(9,12)],gold)
line([(9,10),(12,6),(14,4)],silver)
line([(9,13),(10,14),(11,13)],iron)
dot(9,11,light)

begin('Bolt')
line([(2,17),(16,3)],ink);line([(3,17),(17,3)],ink)
line([(4,15),(15,4)],wood)
line([(4,14),(14,4)],gold)
poly([(13,3),(15,1),(18,4),(16,6),(14,6),(13,5)],iron,ink)
line([(14,3),(15,2),(17,4)],silver)
poly([(2,13),(5,11),(6,12),(4,15),(1,17)],'#916c60',ink)
line([(2,15),(5,12)],cream)
line([(4,17),(7,16),(8,13)],brown)
dot(5,16,light)

begin('Snare')
# Waxed hemp loop and a split hazel ground peg. The drawn loop remains visible on dirt.
loop = [(5,13),(2,11),(2,8),(4,5),(7,3),(10,3),(13,4),(15,6),(15,9),(13,11),(9,13),(6,14)]
draw.line(loop,fill=ink,width=3)
line(loop,gold)
for x,y in [(3,8),(6,4),(10,3),(14,6),(14,10),(10,12),(4,12)]: dot(x,y,cream)
line([(5,12),(8,15),(11,15),(13,13),(13,11),(15,10),(17,11),(17,13)],brown)
line([(5,13),(8,16),(11,16),(14,13),(14,12),(15,11)],gold)
poly([(12,16),(16,9),(18,8),(19,10),(15,16),(13,18)],wood,ink)
line([(13,16),(17,10),(18,10)],gold)
line([(5,12),(5,15),(7,14),(7,12)],brown)
dot(6,13,cream)

begin('WispSalt')
# Stoppered apothecary phial in a knotted hemp sling. Salt catches a green light.
poly([(8,2),(12,2),(13,3),(12,5),(12,7),(15,8),(16,10),(16,15),(14,17),(7,18),(4,16),(4,11),(6,8),(8,7)],'#59736e',ink)
poly([(6,11),(8,10),(10,12),(13,10),(14,11),(14,15),(12,16),(7,16),(6,15)],sage)
line([(5,14),(5,11),(7,9)],'#c1d6b8')
line([(7,16),(10,17),(13,16)],'#51665f')
line([(9,3),(12,3)],gold)
line([(8,5),(12,5)],cream)
line([(7,7),(12,6),(14,7)],wood)
line([(13,7),(14,10),(15,12)],cream)
for x,y in [(7,13),(8,12),(9,14),(10,13),(12,12),(13,14)]: dot(x,y,jade)
dot(9,12,'#e1efc3');dot(12,11,light)

for name, image in images.items():
    image.save(out/(name+'.png'))
if '--preview' in sys.argv:
    sheet=Image.new('RGB',(len(images)*24,24),'#363036')
    for i,image in enumerate(images.values()):
        sheet.paste(image,(i*24+2,2),image)
    sheet.resize((sheet.width*4,96),Image.Resampling.NEAREST).save('/tmp/ford-satchel-items.png')
