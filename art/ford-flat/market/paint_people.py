"""Paint Ford extensions from the original game cels on the 32 px tile grid."""
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from draw_buildings import meta
from export_drawings import texture_meta

DOCUMENTS = ROOT / 'art/ford-flat/cels/Market'
OUTPUT = ROOT / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Creatures'
ACTORS = ROOT / 'Agents Arena/Assets/Art/Ford/Actors'
EDITOR = os.environ.get('ASEPRITE', str(Path.home() / 'Applications/Aseprite.app/Contents/MacOS/aseprite'))
DIRECTIONS = ('South', 'East', 'North', 'West')
GRAY_BEARD = {
    'o': '#473b3e', 'd': '#6a5d5c', 'm': '#958583', 's': '#b6a5a0',
    'l': '#d0c0b3', 'h': '#e2cfc0', 'i': '#3b2c30', 'r': '#805947',
}
WITCH_HOOD = {
    'o': '#23212b', 'd': '#322d39', 'm': '#4b414d', 's': '#615361',
    'l': '#786777', 'h': '#8c7780', 'a': '#705451', 'b': '#a47d64',
    'i': '#cf9870',
}
WOOD = ('#29232b', '#403035', '#52403e', '#654b42', '#795549', '#8f6553', '#a47960')
FUR = ('#29252a', '#3b3034', '#514548', '#5f5150', '#75635d', '#907969', '#ad947a')
PAW = ('#2b2629', '#3b3133', '#584746', '#6e5950', '#8b735f', '#b0977a', '#c1aa8e')
CAPE = ('#252026', '#34262e', '#443038', '#583a44', '#6a454e', '#795155', '#906760')


class Cel:
    def __init__(self, size, anchor):
        self.base = Image.new('RGBA', size)
        self.detail = Image.new('RGBA', size)
        self.paint = ImageDraw.Draw(self.base)
        self.tip = ImageDraw.Draw(self.detail)
        self.anchor = anchor

    def absolute(self, points):
        x, y = self.anchor
        return [(round(x + px), round(y + py)) for px, py in points]

    def composite(self, patch, x, y, detail=False):
        target = self.detail if detail else self.base
        target.alpha_composite(patch, self.absolute([(x, y)])[0])

    def paint_shape(self, vertices, palette, grain=0.24, shade=0):
        """Dithered colour clusters follow the planes of a hand-drawn silhouette."""
        points = self.absolute(vertices)
        mask = Image.new('L', self.base.size)
        ImageDraw.Draw(mask).polygon(points, fill=255)
        interior = mask.filter(ImageFilter.MinFilter(3))
        xmin, ymin, xmax, ymax = mask.getbbox()
        mask_px = mask.load()
        inside = interior.load()
        pixels = self.base.load()
        colors = [(*ImageColor.getrgb(pigment), 255) for pigment in palette]
        for y in range(ymin, ymax):
            for x in range(xmin, xmax):
                if not mask_px[x, y]:
                    continue
                u = (x - xmin) / max(xmax - xmin - 1, 1)
                v = (y - ymin) / max(ymax - ymin - 1, 1)
                if not inside[x, y]:
                    color = int(u < .36 and v < .78)
                else:
                    plane = 2.7 + 2.8 * (1 - u) + .34 * math.cos(v * 9 + u * 4)
                    weave = grain * math.sin(u * 33 + v * 23) + grain * math.cos(u * 8 - v * 28)
                    color = int(plane + weave - v * .8 + shade)
                pixels[x, y] = colors[max(0, min(6, color))]

    def line(self, points, fill, width=1, detail=True):
        (self.tip if detail else self.paint).line(self.absolute(points), fill=fill, width=width)

    def dab(self, x, y, color):
        self.tip.point(self.absolute([(x, y)])[0], fill=color)

    def stamp(self, rows, colors, x, y, mirror=False, detail=True):
        target = self.tip if detail else self.paint
        for j, row in enumerate(rows):
            for i, pixel in enumerate(row):
                if pixel in colors:
                    point = (x - i if mirror else x + i, y + j)
                    target.point(self.absolute([point])[0], fill=colors[pixel])


class OriginalCels:
    """Read the approved animation drawings with Aseprite and preserve the painted texture."""
    def __init__(self, name, path):
        png, spec = path / (name + '.png'), path / (name + '.json')
        subprocess.run([EDITOR, '-b', str(ACTORS / (name + '.aseprite')), '--list-tags', '--sheet', str(png),
                        '--data', str(spec), '--format', 'json-array'], check=True)
        data = json.loads(spec.read_text())
        self.sheet = Image.open(png).convert('RGBA')
        self.frames = data['frames']
        self.tags = {tag['name']: (tag['from'], tag['to'] + 1) for tag in data['meta']['frameTags']}

    def sample(self, name, phase):
        start, end = self.tags[name]
        i = start + min(int((end-start) * phase), end-start-1)
        return self.crop(i)

    @lru_cache(maxsize=130)
    def crop(self, i):
        c = self.frames[i]['frame']
        return self.sheet.crop((c['x'], c['y'], c['x'] + c['w'], c['y'] + c['h']))


def colorize(pixel, multiplier, lifts=(0, 0, 0)):
    return tuple(max(0, min(255, round(p * m + l))) for p, m, l in zip(pixel, multiplier, lifts)) + (pixel[3],)


def tint_original(source, name, head_y):
    body = source.copy()
    pixels = body.load()
    x0, y0, x1, y1 = body.getbbox()
    for y in range(y0, y1):
        for x in range(x0, x1):
            p = pixels[x, y]
            r, g, b, a = p
            if not a:
                continue
            if (name == 'Witch' and y < head_y + 10 or
                    name in ('WatchGuard','Vampire') and y < head_y + 8):
                pixels[x, y] = (0, 0, 0, 0)
                continue
            if max(r, g, b) < 45:
                continue
            skin = r > 94 and r > g * 1.22 and g > b * 1.13
            if name == 'Witch':
                if skin and (y < head_y + 16 or y > head_y + 20 and abs(x - 47) >= 5):
                    pixels[x, y] = colorize(p, (.89, .85, .89), (12, 9, 10))
                elif y >= head_y + 15:
                    dye = (.71, .70, .82) if b > r * .9 else (.51, .56, .68)
                    pixels[x, y] = colorize(p, dye, (12, 8, 9))
            elif name == 'Engineer':
                if y < head_y + 9:
                    pixels[x, y] = colorize(p, (.73, .67, .52), (20, 16, 9))
                elif head_y + 15 <= y < head_y + 30 and not skin:
                    pixels[x, y] = colorize(p, (.81, .87, .93), (5, 9, 11))
            elif name == 'Vampire':
                if skin:
                    pixels[x, y] = colorize(p, (.73, .83, .97), (24, 14, 13))
                elif y >= head_y + 12:
                    pixels[x, y] = colorize(p, (.70, .48, .57), (20, 14, 18))
                else:
                    pixels[x, y] = colorize(p, (.70, .73, .78), (10, 6, 4))
            elif name == 'WatchGuard' and not skin:
                if y < head_y + 11:
                    pixels[x, y] = colorize(p, (1.00, .96, .85), (28, 24, 23))
                elif g > r * .8 and y < head_y + 31:
                    pixels[x, y] = colorize(p, (.93, .67, .70), (13, 11, 12))
    return body


def paint_old_engineer(cel, direction, head, flutter):
    # Overlapping locks retain the carved cheek and nose under the gray hair.
    if direction == 'North':
        cel.stamp(('..dddmm....', '.dmlsmmd...', '..mslmdmd..', '.dmlsdmmdo.',
                   '..dsmmddo..', '..ddmddo...', '....ooo....'), GRAY_BEARD, -6, head+7)
        cel.dab(-4, head+12, '#9b8d85')
        cel.line([(6,head+24),(6,head+27),(7+flutter,head+32)], '#4f3e37', 2)
        cel.line([(6,head+25),(7+flutter,head+30)], '#927157')
        cel.dab(7+flutter, head+28, '#b39a7f')
        return
    if direction in ('East', 'West'):
        reverse = direction == 'West'
        cel.stamp(('..dm....','..dmd...', '.dmmsr..', '.msmlsd.', 'dmshslm.',
                   '.dlhloo.', '.mhsdoo.', '..ssdo..', '...mdo..'), GRAY_BEARD,
                  4 if reverse else -5, head+9, reverse)
        cel.dab(-1 if reverse else 0, head+18+flutter, '#a28d83')
        return
    cel.stamp(('..md...dm..','...dr.rd...', '..dlsrsld..', '.dlsmlshso.',
               '.dmhlslsdo.', '..dshhldo..', '...msmdo...', '...dsdo....',
               '....mdo....', '....ooo....'), GRAY_BEARD, -6, head+11)
    cel.dab(-4, head+9, '#9b8175')
    cel.dab(2, head+9, '#836961')
    cel.dab(-1+flutter, head+20, '#8a7670')
    cel.line([(3,head+24),(4,head+23),(6,head+23),(7,head+25)], '#ad815b')
    cel.dab(5, head+25+flutter, '#806553')


def paint_witch(cel, direction, head, flutter):
    if direction in ('East', 'West'):
        reverse = direction == 'West'
        cel.stamp((
            '........oood....', '.......odmmdo...', '.......odssdmd..', '......odsmlmo...',
            '.....odmsslsmdo.', '....odmmslssmdo.', '...odmslssmmdodo', '...odmsslsssd.doo',
            '..odmsslmmmdmood.', '.odmssmmmdmdo..', 'odmmdmmddoomo...', '.odddoddoooo....',
            '..ooooodsmd.....', '....odmdmmdo....', '.....odmmmdo....', '......oddmo.....',
            '......odmo......', '.......oo.......'),
            WITCH_HOOD, 9 if reverse else -9, head - 6, reverse)
    else:
        hair_or_hood = '...odmmssdddo...' if direction == 'North' else '...odmm..dddo...'
        cel.stamp((
            '.........o......', '.......oddo.....', '......odmdo.....', '......odmsdo....',
            '.....odmslmo....', '.....omsllmdo...', '....odmslmsdo...', '....odmslsmmo...',
            '...odmsslmsddo..', '..odmssmldmdddo.', '.odmmssmmdmmddo.', 'odmmmsmdmdmddooo',
            '.odddmmddddoooo.', '..oodddoodddo...', hair_or_hood, '...odmo...odo...',
            '....oo.....o....'),
            WITCH_HOOD, -9 if direction == 'North' else -8, head - 6)
        if direction == 'South':
            cel.stamp(('.abia.', '..i...'), WITCH_HOOD, -3, head + 17)

    if direction != 'North':
        s = -1 if direction == 'East' else 1
        cel.stamp(('.o..', 'oddo', 'omso', 'odmo', '.oo.'),
                  {'o':'#393032','d':'#624b42','m':'#826450','s':'#ac8d68'}, 6*s, head+25+flutter, s < 0)
    else:
        cel.line([(-1,head+12),(0,head+15),(-2,head+18),(0,head+21)], '#77616d')
        cel.dab(flutter, head+20, '#95796c')


def paint_night_cloak(cel, direction, head, flutter, kind, phase):
    profile = direction in ('East', 'West')
    sign = -1 if direction == 'West' else 1
    pull = round(5 * math.sin(math.pi * phase) ** 2) if kind == 'Lunge' else 0
    if profile:
        points = [(-4,head+12),(2,head+15),(4,head+22),(3,head+28),(-2,head+32),
                  (-5,head+32),(-7,head+34),(-10-flutter-pull,head+33),(-12-flutter-pull,head+35),
                  (-10-pull,head+26),(-8,head+19)]
    else:
        points = [(-7,head+13),(6,head+12),(9,head+17),(10,head+23),(11+flutter,head+28),
                  (13+flutter,head+33),(8+flutter,head+34),(5,head+33),(-1,head+35),
                  (-7,head+34),(-11-pull,head+35),(-10,head+28),(-9,head+23)]
    cel.paint_shape([(x*sign,y) for x,y in points], CAPE, .38, -.3)


def paint_vampire(cel, direction, head, flutter, kind, phase):
    profile = direction in ('East', 'West')
    side = -1 if direction == 'West' else 1
    palette = {'n':'#28232d','d':'#3e3341','m':'#574450','s':'#6b535e','r':'#754957',
               'l':'#90616a','h':'#ba877e','b':'#b39da0','p':'#cebab0','g':'#a38a76'}
    if direction == 'North':
        cel.stamp(('....dddmmd....','...dmsmmmsd...','..dmmssssmmd..','..mssmsmmssd..',
                   '.dmssmmmssmdd.','.dmmssmmsmmmd.','..ddmmmmmddd..','.nddddddddnn.'),
                  palette, -7, head+1)
        cel.stamp(('...mmrmlm....','..mmlmlmrd...','.dmrrmrmmrd..','.drrmrmmrrmd.'),
                  palette, -7, head+14)
        cel.line([(-6,head+24),(-5,head+29),(-5-flutter,head+32)], '#72515c')
        cel.dab(-8, head+29, '#664650')
        return

    if profile:
        cel.stamp(('...nddmndd..','..ndmssmnn..','.ndmsssmmd..','ndssmssmmd..',
                   '.ndmsmmmmm..','..ndmmnmbb..','..dmmnnbppp.','..ddn..nbbp.',
                   '..dn.....b..'), palette, 7 if side < 0 else -7, head+1, side < 0)
        cel.stamp(('n...','dn..','mrn.','drrn','.drn','..dn'),
                  palette, 7 if side < 0 else -7, head+11, side < 0)
        cel.line([(side*-6,head+16),(side*-7,head+23),(side*(-8-flutter),head+29)], '#78515b')
        cel.dab(side*4, head+12, '#c8ad9d')
        cel.dab(side*5, head+11, '#523139')
    else:
        cel.stamp(('....nddmnd....','...ndmssmdn...','..ndssmmsmdn..','.ndmsmsmmsmdn.',
                   '.ndmddmmdmddn.','..ndpmdmppdn..','..nbppnppbbn..',
                   '..nbpbbppbpn..','...nbbpbbbn...'),
                  palette, -7, head+1)
        cel.stamp(('dn..........n','drn........nr','drrn......nrr','.drrn....nrrd','..drdn..ndrd.','...drrddrrd..'),
                  palette, -7, head+11)
        cel.stamp(('.p.p.', '..d..'), palette, -3, head+13)
        cel.dab(-1, head+18, '#b99a79')
        cel.dab(0, head+19, '#806252')
        cel.line([(-7,head+21),(-8,head+26),(-7-flutter,head+31)], '#79545b')
        cel.dab(-3, head+8, '#6e5257')
        cel.dab(1, head+8, '#6e5257')
    if kind == 'Lunge' and .20 < phase < .82:
        extension = round(10 * math.sin(math.pi * (phase-.20)/.62))
        x, y = (side*(6+extension), head+17-extension//4) if profile else (6+extension//2, head+21+extension)
        cel.line([(side*5,head+20),(side*6,head+22),(x,y)], '#332730', 5)
        cel.line([(side*6,head+20),(side*6,head+22),(x,y)], '#66505c', 3)
        cel.line([(side*6,head+20),(x,y)], '#856b76')
        cel.dab(x, y, '#ceb4a5')
        cel.dab(x-1, y+1, '#ad9697')


def paint_guard(cel, direction, head, kind, phase):
    profile = direction in ('East', 'West')
    side = -1 if direction == 'West' else 1
    palette = {'o':'#282731','d':'#433d47','m':'#5a5460','s':'#766e75','l':'#948a8c',
               'h':'#ad9f9b','i':'#89717a','b':'#63493c','j':'#a78364'}
    cel.stamp(('.....oood....','...oodsddo...','..odmsllsdo..','.odmllhlssdo.',
               '.odmshslmmdo.','.odmssmmsmdo.','odmmmmmmmdmoo','odlsssmddmdoo',
               '.oddmmddmddo.'), palette, 7 if side < 0 else -7, head + 1, side < 0)
    if direction == 'North':
        cel.stamp(('.dmslmmmd.','.dmdsmmd..','..dmdmd...','...ddd....'), palette, -5, head+10)
    else:
        cel.line([(-7,head+9),(-2,head+10),(3,head+9),(5,head+8)], '#797077')
    if profile:
        cel.dab(side*-3, head+11, '#8f7977')
    cel.stamp(('.jb.', 'ijj.', '.b..'), palette, -4 if direction != 'West' else 3, head+18)

    # Bow and stock share the same anchor as the front forearm. Follow-through
    # pushes the shoulder back one pixel, then the guard lowers it to wind.
    firing = kind in ('Aim', 'Fire', 'Reload')
    reach = round(math.sin(min(phase*math.pi, math.pi/2)) * 6) if kind == 'Aim' else 6
    if kind == 'Fire':
        reach -= 2 if phase < .38 else 1
    elif kind == 'Reload':
        reach = max(0, round(6 * (1-phase*3)))
    elif not firing:
        reach = 0
    y = head + (19 if firing else 25)
    if kind == 'Aim':
        y += round((1-phase)**2 * 4)
    elif kind == 'Fire' and phase < .38:
        y -= 1
    elif kind == 'Reload':
        y += min(8, round(phase * 15))
    elif kind == 'Walk':
        y += round(math.sin(math.tau * (phase+.13)))
    if profile:
        end_x, end_y = (8+reach)*side, y - (2 if reach else 0)
        if firing:
            cel.line([(-2*side,head+20),(0,head+23),(side*(3+reach//2),y+3)], '#34272d', 4)
            cel.line([(-2*side,head+20),(0,head+23),(side*(3+reach//2),y+3)], '#654953', 3)
            cel.dab(side*(2+reach//2),y+2,'#927164')
        cel.line([(side*-4,y+6),(side,y+4),(end_x,end_y)], '#30272a', 3)
        cel.line([(side*-3,y+5),(side*2,y+3),(end_x,end_y)], '#856552', 2)
        if reach:
            cel.line([(end_x-side*3,end_y-3),(end_x,end_y),(end_x-side*2,end_y+3)], '#453238', 2)
            cel.line([(end_x-side*3,end_y-3),(end_x,end_y),(end_x-side*2,end_y+2)], '#a48365')
            cel.dab(side*3, y+2, '#c5a28b')
            cel.dab(side*4, y+2, '#a98270')
    elif direction == 'South' or firing:
        facing = -1 if direction == 'North' else 1
        tip = (1 if firing else 5, y+round(facing*(4+reach*.5)))
        cel.line([(-3,y-1),(-1,y+1),tip], '#352c2c', 3)
        cel.line([(-3,y-1),(-1,y+1),tip], '#88644e', 1)
        cel.line([(tip[0]-5,tip[1]-1),(tip[0]-2,tip[1]+1),tip,(tip[0]+2,tip[1]+1),(tip[0]+5,tip[1]-1)],
                 '#ac8a6a', 1)
        if firing:
            cel.line([(-8,head+23),(-6,y+2),(-2,y+1)], '#413039', 3)
            cel.line([(7,head+23),(5,y+3),(2,y+2)], '#47333b', 3)
            cel.dab(-2, y+1, '#a98671')
            cel.dab(2, y+2, '#a5806b')
    else:
        cel.line([(-7,y-6),(-7,y-1),(-5,y+6)], '#634739', 2)
        cel.dab(-7, y-5, '#94725a')


def human_cel(source, name, direction, kind, phase):
    layout = {'Witch': ((52,58),(26,51)), 'Engineer': ((52,52),(26,45)),
              'Vampire': ((64,64),(32,54)), 'WatchGuard': ((52,60),(26,51))}
    size, pivot = layout[name]
    cel = Cel(size, pivot)
    if kind in ('Idle','Walk'):
        old_action = kind
    elif kind == 'Run':
        old_action = 'Walk'
    elif kind == 'Lunge':
        old_action = 'Walk'
    else:
        old_action = 'Idle'
    original = source.sample(old_action + direction, phase)
    head = original.getbbox()[1] - 46
    flutter = round(math.sin(math.tau * (phase+.13))) if kind != 'Idle' else 0
    if name == 'Vampire':
        paint_night_cloak(cel, direction, head, flutter, kind, phase)
    cel.composite(tint_original(original, name, head+46), -48, -46)
    if name == 'Witch':
        paint_witch(cel, direction, head, flutter)
    elif name == 'Engineer':
        paint_old_engineer(cel, direction, head, flutter)
    elif name == 'Vampire':
        paint_vampire(cel, direction, head, flutter, kind, phase)
    else:
        paint_guard(cel, direction, head, kind, phase)
    return cel


def wolf_head(source, direction, phase):
    original = source.sample('Idle' + direction, phase)
    crop = {'South': (34,6,62,33), 'North': (35,2,62,23),
            'East': (56,8,75,27), 'West': (21,8,40,27)}[direction]
    head = original.crop(crop)
    size = (21,21) if direction == 'South' else (19,17) if direction == 'North' else (18,18)
    head = head.resize(size, Image.Resampling.NEAREST)
    # The old wolf had a ground-facing chest highlight. Shift the same fur shades
    # just far enough to read as a face above upright shoulders.
    pixels = head.load()
    for y in range(size[1]):
        for x in range(size[0]):
            p = pixels[x,y]
            if p[3]:
                pixels[x,y] = colorize(p, (1.02,.96,.97), (0,0,3))
    return head


def werewolf(source, direction, kind, phase):
    cel = Cel((64,64), (32,54))
    profile = direction in ('East','West')
    side = -1 if direction == 'West' else 1
    rear = direction == 'North'
    moving = kind in ('Walk','Run')
    running = kind == 'Run'
    stride = math.sin(math.tau*phase) if moving else 0
    cadence = math.cos(math.tau*phase) if moving else 0
    crouch = 0
    reach = 0
    if kind == 'Lunge':
        # Load on the rear knee, then open the shoulder before the recovery.
        crouch = round(4 * math.sin(math.pi*min(phase/.36, 1))) - round(4 * math.sin(math.pi*max(0,phase-.22)/.78))
        reach = round(11 * math.sin(math.pi*max(0,phase-.19)/.81) ** 3)
    h = round(abs(stride)*1.65 + math.sin(math.tau*phase*2)*.3) if moving else round(math.sin(math.tau*phase))
    h += crouch
    lean = (4 if running else 1 if moving else 0) + round(reach*.38) if profile else 0
    sweep = round(stride * (6 if running else 4))

    def point(x, y):
        return side * x, y

    def shape(points, colors, shade=0):
        cel.paint_shape([point(x,y) for x,y in points], colors, .3, shade)

    def leg(root, foot, raise_heel, dark):
        knee = (root*2+foot)//3
        height = -raise_heel
        shape([(root-3,-19+h),(root+3,-18+h),(knee+4,-11+h//2),(foot+2,-8+height),
               (foot+2,-5+height),(foot+4,-2+height),(foot+4,height),
               (foot-4,height),(foot-4,-3+height),(foot-2,-5+height),
               (knee-4,-11+h//2),(root-4,-14+h)], PAW, -1.2 if dark else -.18)
        if dark:
            cel.line([point(foot-2,height-2),point(foot+2,height-1)], '#756052')
        else:
            cel.line([point(foot-2,height-3),point(foot+1,height-1),point(foot+3,height-1)], '#b19a80')
            cel.dab(*point(foot-2,height-1), '#887466')

    lead_leg = (sweep if profile else round(stride)) - (1 if rear else 0)
    if profile:
        leg(-1+lean//2,-sweep-3,round(max(0,cadence)*2), True)
        leg(-2+lean//2,lead_leg+1,round(max(0,-cadence)*3), False)
        tail_end = -13-round(abs(stride)*2)
        shape([(-4,-23+h),(-8,-23+h),(-11,-17+h),(tail_end,-14+h),
               (tail_end-2,-12+h),(tail_end+3,-12+h),(-9,-13+h),(-5,-17+h)], FUR, -.9)
    else:
        leg(5,6+lead_leg,round(max(0,-stride)*3), True)
        leg(-6,-7+lead_leg,round(max(0,stride)*3), False)

    def forearm(shoulder, elbow, hand, shadow):
        def segment(start, end, top, bottom, shade):
            dx, dy = end[0]-start[0], end[1]-start[1]
            length = math.hypot(dx,dy) or 1
            px, py = dy/length, -dx/length
            ax, ay = start
            bx, by = end
            shape([(ax+px*top,ay+py*top),(ax-px*top,ay-py*top),
                   (bx-px*bottom,by-py*bottom),(bx+px*bottom,by+py*bottom)], PAW, shade)
        segment(shoulder, elbow, 4.1, 3.05, shadow)
        segment(elbow, hand, 3.25, 2.45, shadow+.15)
        x, y = hand
        ex, ey = elbow
        cel.line([point(ex-2,ey),point(ex-1,ey+1),point(ex-1,ey+2)], '#796359')
        shape([(x-2,y-2),(x+2,y-2),(x+3,y+1),(x+2,y+3),(x,y+2),(x-1,y+3),
               (x-3,y+1)], PAW, shadow+.15)
        if shadow > -1:
            cel.line([point(x-2,y-1),point(x-1,y+2)], '#a48b74')
            cel.dab(*point(x+1,y+1), '#8f7866')

    far = lean + (5 if profile else 9)
    attack_y = 0 if profile else round(reach * (-.9 if rear else .72))
    far_hand = far + sweep + reach if profile else far + 1 + round(reach*.31)
    far_y = -13+h+attack_y-round(reach*.6 if profile else 0)
    forearm((far,-31+h), ((far+far_hand)//2+1,-22+h+attack_y//3), (far_hand,far_y), -1.12)

    body_y = h-1
    body = [(-9,-33),(-4,-37),(3,-38),(10,-34),(12,-30),(10,-25),(8,-21),
            (7,-17),(2,-15),(-4,-16),(-7,-18),(-10,-24),(-12,-29)]
    if profile:
        body = [(-9,-32),(-5,-36),(3,-36),(8,-33),(10,-28),(8,-24),
                (5,-19),(0,-17),(-5,-17),(-8,-20),(-9,-25),(-11,-28)]
    shape([(x+lean,y+body_y) for x,y in body], FUR, .08)
    if rear:
        shape([(1,-27+h),(5,-25+h),(4,-18+h),(2,-12+h),(-1,-9+h),(-3,-11+h),
               (-4,-17+h),(-3,-24+h)], FUR, -.5)
    else:
        # Irregular pale locks turn into the shaded forearm, so the ruff reads
        # as fur rather than a tunic collar.
        lock_x = 1+lean if profile else 0
        shape([(lock_x-6,-34+h),(lock_x+5,-34+h),(lock_x+6,-29+h),
               (lock_x+4,-25+h),(lock_x+2,-27+h),(lock_x,-22+h),
               (lock_x-2,-24+h),(lock_x-4,-23+h),(lock_x-6,-28+h)], PAW, -.53)

    near = lean - (2 if profile else 10)
    near_hand = (lean-sweep-3+round(reach*.75) if profile else near-1+round(reach*.34))
    near_y = -13+h+attack_y-round(reach*.46 if profile else 0)
    forearm((near,-32+h), ((near+near_hand)//2-2,-23+h+attack_y//3), (near_hand,near_y), -.28)
    if not rear:
        for x, y in ((near-3,-29),(near-2,-27),(near,-28)):
            cel.dab(*point(x,y+h), '#907668')

    head = wolf_head(source, direction, phase)
    head_x = side*(lean+4 if profile else 0) - head.width//2
    head_y = -42 + h + (2 if profile else 0)
    if not profile:
        for ear in (-1,1):
            x = ear*(7 if rear else 8)
            tip_y = head_y-3 if ear == -1 else head_y-2
            cel.paint_shape([(x-3,head_y+4),(x-2,head_y),(x+ear,tip_y),
                             (x+2*ear,tip_y),(x+3,head_y+3),(x+3,head_y+6)], FUR, .31)
    cel.composite(head, head_x, head_y)
    if direction == 'South':
        cel.line([(-6,head_y+14),(-3,head_y+17),(2,head_y+17),(5,head_y+15)], '#4d3d3b')
        cel.line([(-3,head_y+18),(0,head_y+18),(3,head_y+17)], '#827063')
    if rear:
        cel.line([(-7,head_y+10),(-4,head_y+9),(0,head_y+10),(3,head_y+8),(6,head_y+9)], '#8b7668')
        cel.line([(-3,head_y+15),(0,head_y+13),(2,head_y+14),(3,head_y+13)], '#695951')
    if profile:
        muzzle = side*(lean+12)
        cel.dab(muzzle-side*4, -34+h, '#b59a76')
    if kind == 'Lunge' and .44 < phase < .69:
        cel.dab(side*(lean+13 if profile else 3), -26+h, '#b39c84')
    return cel


def bat_shape(cel, x, y, scale, phase, tilt=0, close=False):
    stretch = math.sin(math.tau*phase)
    height = math.cos(math.tau*phase)
    membrane = ('#2b2631','#39313e','#4a3b48','#594653','#6a5260','#7a606a','#8e7476')
    body = ('#2a252d','#3c333e','#50434c','#645257','#786565','#8c7471','#a0887f')
    for side in (-1,1):
        lift = height*.86 + side*tilt*.27
        elbow = (8+1.1*abs(stretch), -4+5*lift)
        wrist = (15+2*abs(stretch), -6+10*lift)
        tip = (24+2*abs(stretch), -3+16*lift)
        ex,ey = elbow
        wx,wy = wrist
        tx,ty = tip

        def wing(points):
            return [(x+side*px*scale, y+py*scale) for px,py in points]

        cel.paint_shape(wing([(2,-2),(ex,ey),(wx,wy),(tx,ty),(tx-3,ty+5),
            (tx-6,ty+3),(tx-10,ty+9),(wx-5,wy+8),(ex-2,ey+10),
            (ex-3,ey+6),(4,7),(2,5)]), membrane, .42, -.2 if side==1 else .06)
        if close:
            cel.line(wing([(4,-1),elbow,(wx,wy+1),(tx-2,ty+1)]), '#8b7278')
            cel.line(wing([(ex,ey+1),(ex+1,ey+5),(ex-1,ey+8)]), '#826773')
            cel.line(wing([wrist,(wx+1,wy+3),(tx-9,ty+8)]), '#735965')
            cel.dab(x+side*wx*scale,y+wy*scale,'#a18482')

    def body_points(points):
        return [(x+px*scale, y+py*scale) for px,py in points]

    cel.paint_shape(body_points([(-4,2),(-5,-2),(-5,-6),(-6,-10),(-4,-9),(-2,-6),
        (2,-6),(4,-9),(5,-10),(5,-5),(4,-3),(5,1),(3,5),(2,8),(0,10),(-2,8),(-3,5)]),
        body, .38, .12)
    if close:
        cel.line(body_points([(-3,-1),(-2,-2),(-1,-1)]), '#b29881')
        cel.dab(x+2*scale,y-2*scale,'#c0a186')
        cel.dab(x-2*scale,y+3*scale,'#9b8882')
        cel.dab(x+2*scale,y+3*scale,'#8f7979')
    elif scale > .27:
        cel.dab(x-1,y-1,'#9e8075')


def bat(t):
    cel = Cel((84,58),(42,37))
    for index in (2,5,1,4,0,3):
        radius = 7 + (index % 3) * 5 + t*11
        angle = 4*t + index*math.tau/6
        x, y = math.cos(angle)*radius, math.sin(angle)*(radius*.52) - 1 - t*9
        scale = .25 + (math.sin(angle)+1)*.07
        bat_shape(cel, x, y, scale, t*2 + index*.23, math.sin(angle))
    return cel


def swoop(t):
    cel = Cel((58,54),(29,24))
    bat_shape(cel, 0, 1.7 * math.sin(t*math.tau), .99, t, .34, close=True)
    return cel


def sign():
    cel = Cel((43,29),(21,26))
    cel.paint_shape([(-3,1),(-2,-20),(1,-22),(2,0),(1,1)], WOOD, .4)
    cel.paint_shape([(-18,-20),(-16,-22),(-9,-22),(-4,-23),(3,-22),(11,-22),(16,-21),
                     (18,-21),(19,-18),(18,-12),(16,-10),(6,-11),(2,-10),(-5,-11),
                     (-13,-10),(-17,-11),(-18,-13)], WOOD, .32, -.45)
    cel.line([(-16,-20),(-9,-20),(-5,-21),(1,-21),(9,-20),(14,-20),(16,-19)], '#a47960')
    cel.line([(-17,-13),(-12,-13),(-8,-12),(-2,-13),(1,-12),(7,-13),(16,-12)], '#493638')
    cel.line([(-16,-12),(-11,-12),(-9,-11),(-5,-12)], '#835f4c')
    cel.line([(13,-21),(12,-20),(13,-19)], '#644641')
    cel.line([(-17,-18),(-15,-18)], '#926d58')
    cel.line([(0,-9),(-1,-5),(-1,-2)], '#89664e')
    letters = {
        'З':('111','001','011','001','111'), 'А':('010','101','111','101','101'),
        'К':('101','110','100','110','101'), 'Р':('110','101','110','100','100'),
        'Ы':('1001','1001','1101','1011','1101'), 'Т':('111','010','010','010','010'),
        'О':('010','101','101','101','010'),
    }
    x = -13
    for char in 'ЗАКРЫТО':
        cel.stamp(letters[char], {'1':'#c0a681'}, x, -19)
        x += len(letters[char][0]) + 1
    for x, y in [(-16,-17),(16,-17),(-4,-21),(5,-12)]:
        cel.dab(x, y, '#ad9581')
        cel.dab(x, y+1, '#473733')
    return cel


def painted(signature, references):
    if signature == 'BatFlight':
        return [('Flight', .052, [bat(i/12) for i in range(12)])]
    if signature == 'BatSwoop':
        return [('Flight', .045, [swoop(i/8) for i in range(8)])]
    if signature == 'ClosedNotice':
        return [('Still', 1, [sign()])]
    if signature in ('Vampire','Werewolf'):
        patterns = [('Idle',8,.127),('Walk',12,.056),('Run',16,.047),('Lunge',13,.044)]
    else:
        patterns = [('Idle',8,.155),('Walk',10,.065)]
    if signature == 'WatchGuard':
        patterns += [('Aim',8,.100),('Fire',6,.075),('Reload',12,.100)]
    return [(kind+direction, seconds, [
        werewolf(references[signature], direction, kind, i/divisor)
        if signature == 'Werewolf'
        else human_cel(references[signature], signature, direction, kind, i/divisor)
        for i in range(count)])
        for direction in DIRECTIONS for kind,count,seconds in patterns
        for divisor in [count-1 if kind in ('Lunge','Aim','Fire','Reload') else count]]


def render():
    DOCUMENTS.mkdir(parents=True,exist_ok=True)
    OUTPUT.mkdir(parents=True,exist_ok=True)
    meta(OUTPUT,'directory')
    rows = []
    with tempfile.TemporaryDirectory() as staging:
        sketches = Path(staging)
        references = {signature: OriginalCels(legacy, sketches) for signature, legacy in [
            ('Witch','Herbalist'), ('Engineer','Carpenter'), ('Werewolf','Wolf'),
            ('Vampire','BellKeeper'), ('WatchGuard','Miller')]}
        for name in (*references, 'BatFlight','BatSwoop','ClosedNotice'):
            anim = painted(name, references)
            first = anim[0][2][0]
            width, height = first.base.size
            pivot_x, pivot_y = first.anchor
            count = sum(len(frames) for _,_,frames in anim)
            data = dict(name=name, width=width, height=height, columns=min(12,count), pivotX=pivot_x,
                        pivotY=pivot_y, frameCount=count, clips=[])
            offset = 0
            for clip, seconds, frames in anim:
                data['clips'].append(dict(name=clip,start=offset,count=len(frames),seconds=seconds))
                for j, cel in enumerate(frames, offset+1):
                    cel.base.save(sketches/f'{name}{j}-base.png')
                    cel.detail.save(sketches/f'{name}{j}-detail.png')
                offset += len(frames)
            rows.append(data)
        job = sketches/'job.json'
        job.write_text(json.dumps(dict(drawings=rows,documents=str(DOCUMENTS),input=staging,output=str(OUTPUT))))
        subprocess.run([EDITOR,'-b','--script-param',f'job={job}', '--script',str(HERE/'assemble.lua')],check=True)
    for data in rows:
        path = OUTPUT/(data['name']+'.png')
        texture_meta(path)
        importer = Path(str(path)+'.meta')
        importer.write_text(importer.read_text().replace('isReadable: 1','isReadable: 0'))
    path = OUTPUT/'Drawings.json'
    if path.exists():
        updated = {row['name'] for row in rows}
        rows.extend(row for row in json.loads(path.read_text())['drawings'] if row['name'] not in updated)
    path.write_text(json.dumps(dict(drawings=rows),indent=2)+'\n')
    meta(path,'text')


if __name__ == '__main__':
    render()
