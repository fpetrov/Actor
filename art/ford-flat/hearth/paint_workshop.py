"""Worktable instruments and botanicals, drawn on the village's native pixel grid."""
from pathlib import Path
from PIL import Image, ImageDraw

paper, straw, ochre = '#e3c795', '#c7a275', '#a07a55'
ink, shadow, worn, wood = '#302932', '#57444a', '#785950', '#916c52'
green, leaf, moss, berry = '#637366', '#89977b', '#a6b196', '#ab6b68'
iron, tin, bright = '#69656a', '#a49a8e', '#d8cbb0'
out = Path(__file__).resolve().parents[3] / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth/Workshop.png'
sheet = Image.new('RGBA',(128,128))
tiles = []
def start():
    tile = Image.new('RGBA',(32,32))
    tiles.append(tile)
    return ImageDraw.Draw(tile)
def poly(points,fill,edge=ink):
    d.polygon(points,fill=fill,outline=edge)
def line(points,fill):
    d.line(points,fill=fill)
def ellipse(box,fill,edge=None):
    d.ellipse(box,fill=fill,outline=edge)

# Wrought iron tap screwed into a banded cooper's barrel.
d=start()
ellipse((2,3,23,24),wood,ink); ellipse((4,4,21,23),worn,shadow)
for x in (7,12,17):
    line([(x,6),(x,21)],shadow)
for y in (7,16):
    line([(3,y),(9,y+2),(19,y+2),(22,y)],tin)
    line([(3,y+1),(9,y+3),(19,y+3),(22,y+1)],iron)
poly([(11,13),(16,10),(20,12),(20,15),(17,18),(13,18)],ochre)
line([(13,14),(16,12),(18,12)],straw)
poly([(16,14),(24,14),(27,17),(27,21),(23,21),(23,18),(16,18)],iron)
line([(17,15),(23,15),(25,17)],bright)
line([(20,14),(20,10)],ink); line([(21,14),(21,10)],tin)
poly([(17,9),(23,8),(25,9),(24,11),(18,12)],worn)
line([(18,10),(23,9)],straw)
# Floured rye boule, with enough uninterrupted crust for the scoring pattern.
d=start()
poly([(1,17),(3,12),(8,8),(15,5),(21,5),(26,8),(30,14),(31,20),(28,25),(22,28),(12,29),(5,26),(1,22)],wood)
poly([(3,17),(6,12),(13,8),(19,7),(24,9),(28,14),(29,18),(27,22),(20,26),(11,26),(5,23)],ochre,ochre)
line([(4,16),(8,11),(14,8),(19,7),(23,8)],straw)
line([(4,22),(7,25),(13,27),(18,27)],worn)
for x,y in [(6,17),(9,12),(13,10),(22,10),(24,12),(25,15),(6,21),(24,22),(17,24)]:
    line([(x,y),(x+1,y)],straw)
# Wormwood: paired powder-green leaflets, deeply cut at the tip.
d=start()
line([(11,29),(14,23),(16,16),(19,10),(21,4)],ink)
line([(12,28),(15,22),(17,15),(20,8)],leaf)
for x,y,sgn in [(14,22,-1),(15,20,1),(16,16,-1),(18,13,1),(19,10,-1),(20,7,1)]:
    poly([(x,y),(x+sgn*6,y-1),(x+sgn*8,y-4),(x+sgn*6,y-4),(x+sgn*7,y-6),(x+sgn*3,y-5)],green)
    line([(x+sgn,y-1),(x+sgn*4,y-3),(x+sgn*5,y-4)],moss)
# Rowan: twig, serrated fern leaf and dense red winter clusters.
d=start()
line([(7,28),(12,21),(16,15),(20,6)],wood)
line([(11,22),(8,13),(3,7)],green)
for x,y in [(6,10),(8,14),(10,18)]:
    line([(x,y),(x-4,y-1),(x-5,y-3)],leaf)
    line([(x,y),(x+1,y-3),(x,y-5)],green)
line([(16,15),(22,14),(27,17)],wood);line([(18,11),(24,10),(26,12)],wood)
for x,y in [(17,15),(21,13),(25,14),(15,18),(19,18),(24,18),(18,21),(22,21)]:
    ellipse((x-2,y-2,x+2,y+2),berry,ink); d.point((x-1,y-1),fill='#d49680')
# Angelica: forked root and the remaining stalk wrapped in twine.
d=start()
poly([(15,6),(17,4),(19,5),(18,10),(21,14),(20,19),(16,21),(15,26),(12,29),(13,23),(13,20),(9,24),(6,25),(9,20),(12,17),(11,14),(14,10)],straw)
line([(14,11),(17,10),(19,12)],worn);line([(12,15),(16,16),(19,15)],ochre)
line([(15,23),(17,20),(19,18)],worn); line([(10,21),(13,17)],paper)
line([(16,6),(16,3),(19,1)],leaf);line([(17,7),(21,4),(24,4)],green)
line([(13,10),(18,11),(20,10)],iron)
# Millwheel, iron axle and wet paddles. The dial overlay moves independently.
d=start()
ellipse((2,3,28,29),worn,ink);ellipse((5,6,25,26),None,straw);ellipse((6,7,24,25),ink,ink)
for a,b in [((15,5),(15,27)),((4,16),(26,16)),((7,8),(23,24)),((7,24),(23,8))]:
    line([a,b],wood)
for a,b in [((5,6),(10,4)),((19,4),(24,7)),((26,11),(27,16)),((25,22),(21,26)),((12,28),(6,25)),((2,19),(2,12))]:line([a,b],straw)
ellipse((11,12,19,20),iron,ink);ellipse((13,14,17,18),wood,shadow);d.point((14,15),fill=paper)
# Bronze bell with cast lip, clapper and black timber yoke.
d=start()
poly([(8,3),(22,3),(24,5),(23,7),(8,7),(6,5)],wood)
line([(9,4),(22,4)],straw)
ellipse((13,6,17,11),iron,ink);ellipse((13,24,18,30),ochre,ink)
poly([(13,9),(18,9),(21,12),(22,18),(24,22),(28,24),(27,26),(22,28),(9,28),(5,26),(4,24),(8,22),(10,18),(11,12)],ochre)
poly([(13,12),(16,10),(18,11),(17,14),(17,20),(19,23),(12,24),(11,21)],straw,straw)
line([(13,12),(14,11),(16,11)],paper);line([(7,24),(12,25),(21,25),(25,24)],paper)
line([(12,17),(19,17),(21,16)],wood);line([(8,26),(12,27),(21,27)],shadow)
# Stout beech mallet with a leather thong.
d=start()
poly([(5,26),(7,28),(21,14),(19,12)],wood);line([(8,25),(19,14)],straw)
poly([(12,8),(16,3),(18,2),(29,11),(28,14),(24,18),(21,17)],wood)
poly([(13,8),(17,4),(20,5),(16,11)],straw,worn)
line([(18,7),(24,12),(26,12)],ochre);line([(19,10),(23,13)],worn)
line([(6,27),(3,28),(3,30),(6,30),(8,27)],worn)

# Folded oil lantern with pin-hinged glass, bail and wick.
d=start()
line([(11,10),(10,6),(12,3),(18,2),(21,5),(20,10)],ink)
line([(11,8),(11,6),(13,4),(17,3)],straw)
poly([(6,11),(12,7),(20,7),(26,11),(26,13),(6,13)],iron)
line([(7,11),(12,9),(18,8),(22,10)],tin)
poly([(8,13),(23,13),(22,25),(19,28),(11,28),(8,25)],'#504a4a')
poly([(10,14),(15,14),(15,25),(12,25),(10,23)],'#77664d',shadow)
poly([(16,14),(21,14),(21,23),(18,25),(16,25)],'#665747',shadow)
line([(11,15),(11,20)],straw);line([(18,15),(19,14)],tin)
line([(9,24),(12,26),(19,26),(22,24)],ochre)
poly([(8,27),(22,27),(24,29),(23,30),(8,30),(7,29)],iron)
# Baker's curved scoring blade, copper bolster and leather-wrapped haft.
d=start()
poly([(3,25),(10,14),(17,12),(22,11),(22,13),(15,17),(9,20),(6,25)],tin)
line([(5,23),(10,16),(17,14)],bright)
poly([(17,13),(21,8),(26,3),(29,3),(29,6),(24,10),(20,15)],wood)
line([(22,9),(27,4)],straw);line([(20,10),(22,12)],ochre)
# Speckled granite mortar, bronze lip and bruised herb leaves.
d=start()
poly([(20,14),(24,5),(26,3),(28,4),(29,7),(24,17)],wood)
line([(23,12),(27,5)],straw)
ellipse((2,13,28,21),tin,ink);ellipse((4,14,26,20),shadow,iron)
for x,y in [(7,16),(9,15),(12,17),(15,15),(17,18),(21,17)]:
    line([(x,y),(x+2,y-1)],leaf)
poly([(3,18),(8,21),(19,22),(27,18),(25,24),(19,28),(11,28),(5,24)],iron)
line([(5,19),(11,21),(19,21),(25,19)],bright)
line([(10,25),(12,26),(17,26)],tin);line([(21,23),(23,22)],shadow)
line([(10,28),(20,28),(22,30),(8,30),(9,29)],shadow)
# The wheel's little gate handle and index wheel.
d=start()
poly([(9,10),(22,8),(26,12),(25,23),(12,25),(7,21)],iron)
line([(10,12),(21,10),(23,11)],tin)
ellipse((9,12,21,24),worn,ink);ellipse((11,14,19,22),ochre,shadow)
poly([(14,18),(15,15),(24,6),(26,7),(17,19)],tin)
poly([(21,7),(26,2),(28,2),(30,5),(29,7),(25,10)],wood);line([(23,6),(26,4),(28,4)],straw)
# A small dark wax tablet used as a bell keeper's score.
d=start()
poly([(2,9),(6,5),(27,5),(30,8),(30,26),(27,29),(5,29),(2,26)],wood)
poly([(4,10),(7,8),(26,8),(28,10),(28,25),(26,27),(5,27),(4,25)],shadow)
for y in (12,17,22): line([(7,y),(25,y)],'#82675a')
line([(2,13),(6,13),(7,12)],straw);line([(2,22),(6,22),(7,21)],straw)
# Rolled plank gauge with a notched iron corner and a carpenter's tiny nail punch.
d=start()
poly([(3,18),(20,2),(23,3),(28,8),(9,28),(5,27)],ochre)
line([(5,19),(20,4)],straw)
for x,y in [(9,18),(13,14),(17,10),(21,6)]:line([(x,y),(x+3,y+3)],worn)
line([(6,23),(8,25),(13,20)],iron)
# Folded recipe parchment, rusty wax and a dog-eared corner.
d=start()
poly([(2,3),(22,3),(28,8),(29,27),(25,29),(4,29),(2,26)],straw)
poly([(4,5),(21,5),(26,9),(27,26),(23,27),(6,27),(4,25)],paper,paper)
line([(21,4),(21,9),(26,9)],ochre)
line([(5,7),(8,7)],straw);line([(20,25),(24,25)],straw)
ellipse((2,23,6,27),'#965f54',shadow)
for i,tile in enumerate(tiles):
    sheet.paste(tile,((i%4)*32,(i//4)*32))
sheet.save(out)

# Native worktops sit behind the actual moving tools. Draw knots and grain by hand,
# leaving the broad working area quiet enough to read the oil marks and incisions.
benches=Image.new('RGBA',(220,56*6))
for trade in range(6):
    plate=Image.new('RGBA',(220,56));d=ImageDraw.Draw(plate)
    base=['#453638','#514039','#3f3c38','#3e373a','#423638','#4a3836'][trade]
    seam=['#342d31','#403337','#323235','#323135','#352e33','#362e31'][trade]
    grain=['#52413e','#5c4940','#49463f','#4b4241','#51403c','#58433c'][trade]
    poly([(0,4),(4,0),(215,0),(219,4),(219,52),(215,55),(4,55),(0,51)],base,seam)
    for y in (3,19,37,52):
        line([(4,y),(36+trade,y),(47+trade,y+1),(102,y+1),(115,y),(172,y),(180,y-1),(215,y-1)],grain)
    for x,y in ((12,12),(78,10),(18,29),(144,35),(89,49),(175,46),(198,23)):
        x=(x+trade*11)%207+3
        line([(x,y),(x+4,y-1),(min(215,x+15),y-1)],grain)
    for x,y in ((4,4),(214,4),(4,49),(214,49)):
        d.rectangle((x,y,x+1,y+1),fill=seam); d.point((x,y),fill='#71574a')
    if trade==0: # A spill, wick cuttings and a loop of twine.
        ellipse((8,38,20,42),'#413238');line([(11,39),(16,39)],'#685039')
        for x,y in ((147,47),(153,48),(159,47)):line([(x,y),(x+2,y-1),(x+4,y)],'#967b59')
        ellipse((190,8,204,13),None,'#78624e');ellipse((194,10,208,15),None,'#685540')
    if trade==1: # Broad folded baker's cloth and scattered flour.
        poly([(1,34),(12,31),(32,34),(44,40),(42,52),(5,54),(2,51)],'#686052','#564d47')
        for y in (39,43,48):line([(2,y),(12,y-2),(25,y),(41,y+5)],'#8b7564')
        for x,y in ((13,15),(16,13),(20,14),(69,45),(72,46),(77,44),(109,28),(111,26),(182,48),(184,46),(188,47)):d.point((x,y),fill='#9e8d71')
    if trade==2: # Crushed sage and a sprig left at the lip of the board.
        for x,y in ((6,40),(8,43),(12,41),(102,47),(105,48),(198,9),(200,8),(207,11)):
            line([(x,y),(x+2,y-1)],'#6e7966')
        line([(180,50),(188,47),(199,40)],'#606a57')
        for x,y in ((187,47),(191,45),(195,42)):line([(x,y),(x+3,y),(x+5,y-1)],'#73836d')
    if trade==3: # Iron clamping straps, droplets and a cool water stain.
        for x in (8,204):
            d.rectangle((x,2,x+4,52),fill='#555258');line([(x,3),(x,50)],'#77706c')
            for y in (7,45):d.rectangle((x+1,y,x+2,y+1),fill=seam)
        for x,y in ((29,44),(34,43),(103,13),(105,14),(169,43),(177,46),(179,44)):line([(x,y),(x+2,y)],'#687778')
    if trade==4: # A timber lintel and patinated wall hooks from which the ropes descend.
        poly([(1,2),(216,2),(218,4),(217,8),(2,8)],'#694d40',seam)
        line([(5,3),(212,3)],'#8b6e52')
        for x in (33,78,124):line([(x,3),(x+1,5),(x+4,5),(x+4,3)],'#a28d71')
    if trade==5: # Wood shavings, a bench dog and square rule.
        for x,y in ((10,42),(15,44),(22,42),(176,10),(182,9),(187,12)):
            line([(x,y),(x+3,y-2),(x+6,y-1),(x+5,y+1)],'#9c7856')
        poly([(203,33),(207,33),(207,48),(190,48),(190,45),(203,45)],'#6d6866',seam)
        line([(204,34),(204,46),(192,46)],'#918578')
    benches.paste(plate,(0,56*trade))
benches.save(out.with_name("Workbenches.png"))

# IMGUI composites into the linear colour buffer while preserving editor pixel art.
# Bake the display pigments once, so opening the first workstation never reads back a texture.
def gui_channel(v):
    s = v / 255
    return round(255 * (s / 12.92 if s <= .04045 else ((s+.055)/1.055)**2.4))
for art, name in ((sheet, "WorkshopLinear.png"), (benches, "WorkbenchesLinear.png")):
    r,g,b,a = art.split()
    Image.merge("RGBA",(r.point(gui_channel),g.point(gui_channel),b.point(gui_channel),a)).save(out.with_name(name))
