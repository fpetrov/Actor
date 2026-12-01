"""Compose painted HUD fittings at the village's native pixel pitch. Source faces come from frame zero in Aseprite."""
import json, os, subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth'
ink='#31272d'; seam='#4b3839'; hide='#795546'; tan='#a17857'; brass='#aa8159'; gilt='#dbb77b'; sun='#f4db9e'
steel='#716b6d'; spruce='#55635d'; jade='#a5baa1'; plum='#76515a'
art={}
def tile(name,w,h):
    global img,d
    img=art[name]=Image.new('RGBA',(w,h));d=ImageDraw.Draw(img)
def poly(points,fill,outline=None): d.polygon(points,fill=fill,outline=outline)
def line(points,color): d.line(points,fill=color)
def dot(x,y,color): d.point((x,y),fill=color)
def px(rect,color):d.rectangle(rect,fill=color)
def riv(x,y): 
    px((x,y,x+2,y+2),ink);dot(x,y,brass);dot(x+1,y,gilt);dot(x,y+1,tan)

# Wide wooden scale in a chased brass frame, tied to two visible ears.
tile('Compass',177,29)
poly([(0,11),(3,8),(9,8),(14,3),(25,3),(28,1),(148,1),(152,3),(162,3),(168,8),(173,8),(176,11),(176,17),(173,20),(168,20),(163,25),(152,25),(148,27),(29,27),(25,25),(14,25),(9,20),(4,20),(0,17)],ink)
poly([(3,11),(11,10),(15,5),(27,5),(30,3),(147,3),(151,5),(162,5),(166,10),(174,11),(174,16),(166,18),(161,23),(151,23),(146,25),(29,25),(24,23),(15,23),(10,18),(3,17)],hide)
poly([(15,7),(26,7),(30,4),(146,4),(152,7),(162,7),(165,10),(165,17),(160,21),(150,21),(146,24),(30,24),(25,21),(15,21),(12,18),(12,10)],'#413332')
line([(16,6),(26,6),(29,4)],tan);line([(33,3),(144,3)],brass)
line([(31,24),(146,24)],'#705247');line([(45,22),(95,22)],'#4b3a36')
for mirrored in (False,True):
    def flip(points): return [(176-x,y) if mirrored else (x,y) for x,y in points]
    poly(flip([(0,12),(3,9),(10,9),(13,7),(15,7),(12,12),(12,17),(14,20),(10,19),(3,19),(0,16)]),brass,ink)
    line(flip([(2,12),(4,10),(9,10)]),gilt);line(flip([(3,16),(5,17),(10,17)]),hide)
    x=170 if mirrored else 4;riv(x,13)
poly([(84,0),(92,0),(93,2),(91,5),(88,8),(85,5),(83,2)],ink)
poly([(85,1),(91,1),(91,3),(88,6),(85,3)],brass); line([(85,1),(90,1)],sun); dot(88,4,gilt)

# Leather pocket recess. The buttoned side gussets leave the cargo silhouette unobstructed.
tile('Pocket',38,39)
poly([(1,6),(4,4),(7,3),(9,1),(28,1),(30,3),(35,4),(37,7),(37,30),(34,34),(30,35),(28,38),(10,38),(8,36),(4,35),(1,31)],ink)
poly([(3,7),(6,5),(32,5),(35,7),(35,29),(32,33),(27,36),(11,36),(5,33),(3,30)],hide)
poly([(5,9),(9,6),(29,6),(33,9),(32,29),(29,32),(24,34),(12,34),(7,31)],'#443537')
poly([(6,8),(10,6),(29,6),(33,8),(31,11),(8,11)],'#30272e')
line([(5,7),(9,4),(28,4),(32,6)],tan);line([(10,5),(28,5)],'#aa805c')
line([(6,12),(7,29),(10,32),(15,33)],'#6a4b40');line([(32,13),(31,28),(28,31)],'#5e423d')
line([(10,35),(14,36),(25,36),(30,33)],'#96705a')
for x,y in [(9,31),(12,33),(16,34),(20,34),(24,34),(28,32)]:line([(x,y),(x+1,y)],'#b28c65')
riv(3,8);riv(32,8)
tile('Belt',222,26)
poly([(0,10),(4,6),(21,5),(27,2),(195,2),(201,5),(216,6),(221,10),(221,16),(216,20),(200,20),(193,23),(27,23),(20,20),(4,19),(0,16)],ink)
poly([(2,10),(6,8),(24,7),(28,4),(194,4),(199,7),(215,8),(219,10),(219,15),(215,17),(198,17),(192,20),(29,20),(23,17),(6,17),(2,15)],hide)
line([(4,10),(8,8),(21,8)],tan);line([(200,8),(214,9),(218,11)],tan)
for x in range(8,214,7):line([(x,15),(x+2,15)],tan)
for x in (4,214):riv(x,11)

tile('Seal',58,31)
poly([(0,10),(2,6),(5,5),(7,2),(23,2),(26,0),(48,1),(53,3),(55,8),(57,10),(57,23),(53,27),(49,27),(46,30),(9,29),(7,27),(2,26),(0,23)],ink)
poly([(2,11),(5,7),(8,4),(25,4),(28,2),(47,3),(51,5),(54,11),(54,22),(51,25),(46,27),(11,27),(4,24),(2,21)],'#4e4a48')
line([(3,12),(4,9),(9,4),(24,4)],'#999286');line([(26,3),(45,3),(49,5)],'#7b7870')
line([(3,21),(6,24),(13,26),(45,26),(48,24)],'#625955')
for i in range(3):
    x=6+i*16
    poly([(x,10),(x+4,5),(x+9,6),(x+12,10),(x+11,19),(x+8,23),(x+3,22),(x,18)],'#383638',ink)
    line([(x+1,10),(x+4,7),(x+8,7)],'#776c64');line([(x+3,21),(x+8,22),(x+10,19)],'#655951')
# Warm brass journal with an oxblood cover and signet clasp.
tile('Book',28,31)
poly([(2,7),(5,3),(18,1),(24,3),(26,6),(26,24),(23,27),(8,29),(3,27)],ink)
poly([(4,7),(7,4),(21,3),(24,5),(24,23),(22,25),(7,27),(4,25)],'#b59a78')
line([(7,24),(20,22),(23,22)],'#6f574d');line([(7,26),(21,24)],'#e1c9a1')
poly([(3,6),(6,3),(19,1),(23,3),(23,20),(20,22),(6,24),(3,22)],'#865959',ink)
poly([(7,6),(19,4),(21,5),(21,18),(19,20),(7,22)],'#69464d');line([(6,5),(6,22)],'#bc8b73')
line([(8,6),(17,5)],'#9f6d61');line([(9,20),(18,19)],'#563c43')
poly([(23,9),(26,9),(26,14),(24,15),(18,15),(16,13),(16,11)],brass,ink)
line([(18,11),(23,10)],gilt);dot(19,13,sun)
poly([(10,12),(13,8),(16,11),(13,15)],'#aa815f');line([(13,10),(12,13)],sun)
px((4,5,5,7),brass);px((4,19,5,21),brass)

tile('Dial',36,39)
poly([(5,9),(9,5),(14,3),(14,1),(17,0),(21,0),(23,2),(23,4),(28,6),(32,10),(35,16),(35,25),(32,30),(26,35),(23,36),(21,38),(15,38),(13,36),(8,34),(3,30),(0,23),(1,15)],ink)
d.ellipse((2,4,34,36),fill=brass,outline=seam);d.arc((3,5,32,34),175,297,fill=gilt,width=2)
d.ellipse((5,7,31,33),fill='#51443f',outline=ink);d.ellipse((7,9,29,31),fill='#514448',outline='#846e60')
for x,y in [(18,8),(28,14),(28,24),(18,31),(8,24),(8,15)]:dot(x,y,gilt)
for x,y in [(15,12),(22,13),(10,20),(25,17),(19,26),(12,23)]:dot(x,y,'#968478')
line([(8,23),(12,20),(16,22),(19,19),(23,22),(27,19)],'#78675e')
line([(12,25),(16,23),(19,25),(22,23),(25,24)],'#6d625b')
px((16,1,20,2),brass);dot(17,1,gilt);line([(15,37),(21,37)],hide)

tile('Hand',20,20)
poly([(2,10),(4,9),(7,11),(6,7),(6,5),(8,5),(9,8),(9,3),(11,3),(12,7),(12,4),(14,4),(15,8),(15,6),(17,6),(17,12),(14,16),(13,18),(7,18),(6,16),(4,15)],'#b18a6c',ink)
line([(7,7),(8,11)],'#dfb993');line([(10,4),(10,9)],'#e0c3a1');line([(13,5),(13,8)],'#d8b48f');line([(3,11),(5,12),(6,14)],'#e0bd99');line([(7,16),(13,16)],seam)
tile('Focus',20,20)
for points in [[(1,7),(1,3),(6,3)],[(14,3),(18,3),(18,7)],[(18,13),(18,17),(14,17)],[(6,17),(1,17),(1,13)]]:
    line(points,gilt)
poly([(7,6),(9,5),(11,5),(13,7),(12,10),(10,11),(8,10)],'#c1b59c',ink)
poly([(5,15),(7,12),(12,11),(15,14),(15,15)],'#716769',ink)
tile('Flame',20,20)
poly([(8,1),(13,5),(13,8),(15,6),(17,10),(17,13),(14,16),(8,17),(4,15),(3,12),(5,7),(7,9)],'#a45241',ink)
poly([(8,4),(11,7),(11,10),(14,8),(15,11),(14,14),(10,16),(6,14),(6,11),(8,9)],'#d8874e')
poly([(9,8),(11,11),(13,10),(13,13),(10,15),(8,14),(8,12)],'#f1ba69');dot(10,13,sun)
line([(5,16),(14,16)],steel);line([(7,18),(12,18)],brass)
tile('Rune',20,20)
poly([(3,8),(7,2),(12,1),(16,6),(17,13),(13,18),(7,18),(3,15)],'#58675e',ink)
line([(4,8),(8,3),(11,3)],'#9faf96');line([(10,5),(10,14)],jade);line([(10,10),(13,7)],'#d1e1ad');line([(10,12),(7,9)],'#c5d3aa')

tile('Fang',20,20)
poly([(3,5),(6,5),(10,2),(14,2),(18,4),(17,8),(15,12),(12,15),(8,17),(7,17),(9,12),(9,9),(6,10),(4,9)],'#998a80',ink)
poly([(8,5),(12,3),(15,3),(16,5),(14,8),(12,9),(11,12),(9,14),(10,9),(9,6)],'#d5c5a7')
line([(11,4),(14,4)],sun);line([(14,7),(13,9),(12,11)],'#a59784')
line([(4,7),(6,7),(9,5)],'#b87c68')

# Embossed job portraits use the exact face, hat and coat pixels from the game scene.
roles=['Lamplighter','Baker','Herbalist','Miller','BellKeeper','Carpenter','Wolf']
ase=os.environ.get('ASEPRITE',str(Path.home()/'Applications/Aseprite.app/Contents/MacOS/aseprite'))
work=Image.open(OUT/'Workshop.png').convert('RGBA') if (OUT/'Workshop.png').exists() else None
with tempfile.TemporaryDirectory() as tmp:
    for i,role in enumerate(roles):
        dest=Path(tmp)/(role+'.png')
        subprocess.run([ase,'-b','--frame-range','0,0',str(ROOT/'Agents Arena/Assets/Art/Ford/Actors'/(role+'.aseprite')),'--save-as',str(dest)],check=True)
        face=Image.open(dest).convert('RGBA')
        tile('Face'+str(i),49,42)
        poly([(1,16),(4,9),(10,5),(14,2),(24,1),(28,4),(33,5),(38,10),(40,19),(39,28),(34,33),(30,37),(22,40),(15,39),(9,36),(4,32),(1,26)],ink)
        d.ellipse((3,3,38,37),fill=brass,outline=seam);d.arc((4,4,37,36),150,287,fill=gilt,width=2)
        d.ellipse((6,6,35,34),fill='#473a3e',outline=ink);d.ellipse((8,8,33,32),fill='#66524c')
        for x,y in [(10,16),(13,12),(29,16),(26,12),(11,26),(15,30)]:dot(x,y,'#806659')
        if i<6: cut=face.crop((35,9,60,34)); fx,fy=9,8
        else: cut=face.crop((52,8,77,32)); fx,fy=10,9
        m=Image.new('L',img.size);ImageDraw.Draw(m).ellipse((7,7,34,33),fill=255)
        body=Image.new('RGBA',img.size);body.alpha_composite(cut,(fx,fy));img.paste(Image.composite(body, img,m),(0,0),body)
        # Opaque crops must stay inside the bezel.
        for y in range(34,39):
            for x in range(8,33):
                if body.getpixel((x,y))[3]:dot(x,y,seam)
        poly([(28,22),(32,18),(38,17),(44,19),(47,22),(48,30),(44,35),(38,37),(32,36),(28,31)],brass,ink)
        d.ellipse((30,19,46,35),fill='#453635',outline=tan)
        if i<6 and work:
            cell=[0,1,2,5,6,7][i]; crop=work.crop(((cell%4)*32,(cell//4)*32,(cell%4+1)*32,(cell//4+1)*32)); bb=crop.getbbox()
            if bb:
                crop=crop.crop(bb);crop.thumbnail((13,13),Image.Resampling.NEAREST);img.alpha_composite(crop,(38-crop.width//2,27-crop.height//2))
        else: img.alpha_composite(art['Rune'].resize((14,14),Image.Resampling.NEAREST),(31,21))
        riv(17,2);dot(18,38,gilt)

# A single HUD ink sheet also lets the inventory share authored sources with held/world drawings.
for n in ('Oil','Bread','Bandage','Flour','Crossbow','Bolt','Snare','WispSalt'):
    art[n]=Image.open(OUT/(n+'.png')).convert('RGBA')
# Shelf pack on whole pixels; record top-down coordinates for the IMGUI cutouts.
sheet=Image.new('RGBA',(256,256));entries=[];sx=sy=row=0
for name,t in art.items():
    if sx+t.width>sheet.width: sx=0;sy+=row+1;row=0
    assert sy+t.height<=sheet.height
    sheet.alpha_composite(t,(sx,sy));entries.append(dict(name=name,x=sx,y=sy,w=t.width,h=t.height));sx+=t.width+1;row=max(row,t.height)
def encode(v):
    v=v/255.
    return round(255*(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4))
r,g,b,a=sheet.split()
# IMGUI expands RGB through the project's output transfer function. Store the linear
# version only for these GUI samples; the in-world sprites retain their painted sRGB.
sheet.save(OUT/'Fittings.png')
Image.merge('RGBA',(r.point(encode),g.point(encode),b.point(encode),a)).save(OUT/'FittingsLinear.png')
(OUT/'FittingsCuts.json').write_text(json.dumps(dict(cuts=entries),separators=(',',':'))+'\n')
