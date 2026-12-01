"""Compare complete Bell at the Ford frame-zero paintings with the demo at equal world scale."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from landscape import ase_frame


ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = ROOT / "Agents Arena/Assets/Art/Ford"
CELS = ROOT / "Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Cels"
ORIGINAL_PPU = 32  # FordVillageBuilder.ReadDrawing, all structures and props
PPU = 52           # one world unit on the sheet; orbit architecture uses 2× native pixels
BACKGROUND = "#302b31"
PANEL = "#383137"
LINE = "#51434a"
TEXT = "#f1e6d3"
MUTED = "#c7b7a4"

# These are visual relatives in the original game, not homonymous locations.
BUILDINGS = [
    ("Постоялый двор", "Пекарня", "Buildings/Bakehouse", "Wayfarers-Inn", 0),
    ("Красильня", "Дом травницы", "Buildings/HerbCottage", "Dyers-House", 0),
    ("Навес дровосека", "Столярня", "Buildings/Carpentry", "Woodcutters-Shed", 4),
]
PROPS = [
    ("Колодец", "Колодец", "Objects/Well", "Ford-Well", 0),
    ("Телега", "Телега", "Objects/Cart", "Market-Cart", 0),
    ("Мост", "Мост", "Objects/Footbridge", "Reeves-bridge", 0),
    ("Ограда двора", "Секция ограды", "Objects/Fence", "Inn-yard-fence", 0),
    ("Лесная ограда", "Секция ограды", "Objects/Fence", "Coppice-fence", 0),
    ("Жаровня", "Факел", "Objects/OilTorch", "BrazierStand", 0),
]


def font(size, bold=False):
    path = Path("/System/Library/Fonts/Supplemental") / ("Arial Bold.ttf" if bold else "Arial.ttf")
    return ImageFont.truetype(str(path) if path.is_file() else ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"), size)


def art_size(im, native_ppu):
    # Remove empty margins only. Equal world-space ruler, never fit each individual silhouette.
    occupied = im.getchannel("A").getbbox()
    if not occupied:
        raise ValueError("Blank sprite in visual comparison")
    crop = im.crop(occupied)
    return crop.resize(tuple(round(k * PPU/native_ppu) for k in crop.size), Image.Resampling.NEAREST)


def capture(row, manifest):
    current, relative, path, stem, index = row
    sources = [(relative,path)]
    if stem == "Woodcutters-Shed":
        sources.append(("Дом паромщика","Buildings/FerryHouse"))
    refs = [(f"{label} · {local.split('/')[-1]}",
             art_size(ase_frame(ORIGINAL / (local + ".aseprite")), ORIGINAL_PPU))
            for label, local in sources]
    with Image.open(CELS / (stem + ".png")) as image:
        width, height = image.width//4, image.height//2
        native_ppu = 32 if stem == "BrazierStand" else manifest["pixelsPerUnit"]
        views = []
        for bearing in (index, (index+1)%8):
            x,y = (bearing%4)*width, (bearing//4)*height
            views.append(art_size(image.convert("RGBA").crop((x,y,x+width,y+height)), native_ppu))
    return current, index, refs, views


def assemble(rows, target, title, manifest):
    captured = [capture(row, manifest) for row in rows]
    column = max(245, max(im.width for *_, imgs in captured for im in imgs) + 26)
    source_width = max(column, max(sum(image.width+12 for _,image in refs) for _,_,refs,_ in captured)+10)
    margin, gap = 18, 4
    width = 2*margin+source_width+2*column+2*gap
    header, tail = 84, 36
    heights = [max([im.height for _,im in refs]+[im.height for im in views])+37 for _,_,refs,views in captured]
    canvas = Image.new("RGB", (width, header+sum(heights)+tail), BACKGROUND)
    draw = ImageDraw.Draw(canvas)
    large, regular, small = font(22,True),font(14,True),font(12)
    draw.text((margin,12),title,font=large,fill=TEXT)
    captions = ["Спрайты основной игры", "Рисунок для демо", "Поворот на 45°"]
    offsets = [margin, margin+source_width+gap, margin+source_width+column+2*gap]
    for left,label in zip(offsets,captions):
        draw.text((left,54),label,font=regular,fill=MUTED)
    y=header
    for (name,index,refs,views), height in zip(captured,heights):
        draw.rectangle((margin,y,margin+source_width-1,y+height-5),fill=PANEL)
        span=sum(image.width+12 for _,image in refs)-12
        ink_x=margin+(source_width-span)//2
        for label,image in refs:
            draw.text((ink_x if len(refs)>1 else margin+8,y+5),label,font=small,fill=MUTED)
            canvas.paste(image,(ink_x,y+height-12-image.height),image)
            ink_x+=image.width+12
        for i,im in enumerate(views):
            x=offsets[i+1]
            draw.rectangle((x,y,x+column-1,y+height-5),fill=PANEL)
            caption = f"{name} · {(index+i)%8*45}°"
            draw.text((x+8,y+5),caption,font=small,fill=MUTED)
            canvas.paste(im,(x+(column-im.width)//2,y+height-12-im.height),im)
        y+=height
    draw.line((margin,y+15,margin+PPU,y+15),fill=TEXT,width=2)
    for x in (margin,margin+PPU):
        draw.line((x,y+11,x,y+19),fill=TEXT,width=1)
    draw.text((margin+PPU+9,y+7),"1 единица мира · единый масштаб для всех столбцов",font=small,fill=MUTED)
    target.parent.mkdir(parents=True,exist_ok=True)
    canvas.save(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    drawings=json.loads((CELS/"Drawings.json").read_text())
    assemble(BUILDINGS,args.output/"original-and-eight-view.png","Дома основной деревни и демо",drawings)
    assemble(PROPS,args.output/"original-props-and-eight-view.png","Предметы основной деревни и демо",drawings)
