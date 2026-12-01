"""Bake Galmuri11 at its native 12 ppem. Pass the upstream Galmuri11.ttf as argv[1].
https://github.com/quiple/galmuri · OFL 1.1 (notice ships beside the bitmap).
"""
import json
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont

out = Path(__file__).resolve().parents[3] / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Hearth'
alphabet = ''.join(chr(i) for i in range(32, 127))
alphabet += ''.join(chr(i) for i in range(0x410,0x450))
alphabet += 'ЁёІіЇїЄєҐґ·—–«»…°×‹›'
outline = TTFont(sys.argv[1])
cmap = outline.getBestCmap()
assert all(ord(c) in cmap for c in alphabet), 'No silent fallback glyphs are allowed'
font = ImageFont.truetype(sys.argv[1], 12)
atlas = Image.new('RGBA', (256, ((len(alphabet)+15)//16)*16))
draw = ImageDraw.Draw(atlas)
widths=[]
for i, ch in enumerate(alphabet):
    x,y=i%16*16, i//16*16
    draw.text((x,y), ch, font=font, fill='white')
    widths.append(round(font.getlength(ch)))
assert set(atlas.getchannel('A').getdata()) <= {0,255}, 'The native pixel grid must stay intact'
atlas.save(out/'Lettering.png')
(out/'LetteringMetrics.json').write_text(json.dumps(dict(alphabet=alphabet, widths=widths),ensure_ascii=False)+'\n')
