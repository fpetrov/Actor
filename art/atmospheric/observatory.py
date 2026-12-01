"""Editable SVG engraving for the four working decks of the observatory."""
import math


def stroke(d, ink, width=2):
    return f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"/>'


def disc(x, y, radius, fill, edge="none", width=1):
    return f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}" stroke="{edge}" stroke-width="{width}"/>'


def panel(x, y, w, h, fill, edge="none", radius=2):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{edge}" stroke-width="1.5"/>'


def dial(x, y, radius, ink, marks=48):
    parts = [disc(x, y, radius, 'none', ink, 2), disc(x, y, radius-7, 'none', ink, 1)]
    for n in range(marks):
        angle = math.tau*n/marks
        cs, sn = math.cos(angle), math.sin(angle)
        length = 10 if n % 4 == 0 else 4
        parts.append(stroke(f'M{x+(radius-length)*cs:.2f},{y+(radius-length)*sn:.2f} l{length*cs:.2f},{length*sn:.2f}', ink, 2 if n % 4 == 0 else 1))
    return ''.join(parts)


def grate(x, y, w, h, ink):
    parts = [panel(x, y, w, h, 'none', ink, 5)]
    for nx in range(7, w-5, 7):
        parts.append(stroke(f'M{x+nx},{y+5} v{h-10}', ink, 2.4))
    return ''.join(parts)


def deck_engravings(layout):
    """All instruments in this layer are flush inlays, clipped to each real room."""
    ink, brass, chalk = '#747f72', '#ae8950', '#f0e5c8'
    parts = []
    for floor in layout['floors']:
        room = floor['room_id']
        if room == 'east-corridor':
            continue
        polygon = ' '.join(f'{(p["x"]+4.5)*100:.1f},{(6.4-p["y"])*100:.1f}' for p in floor['physical_polygon'])
        parts.append(f'<clipPath id="deck-{room}"><polygon points="{polygon}"/></clipPath>')
    def deck(room, drawing):
        return f'<g clip-path="url(#deck-{room})">{drawing}</g>'

    tiles = '<pattern id="seams" width="98" height="82" patternUnits="userSpaceOnUse">'+stroke('M0 0 H98 M2 0 V73 L10 81 H98','#79877e',1.25)+stroke('M3 3 H55 M12 78 H60','#f3eee0',1.1)+disc(8,9,1.7,'#7d8980')+disc(89,72,1.7,'#7d8980')+'</pattern>'
    parts.append('<defs>'+tiles+'</defs><rect width="1410" height="1865" fill="url(#seams)" opacity=".62"/>')
    # Hall: a brass transit chart and a constellation with a dark enamel centre.
    h = dial(440,694,126,brass,72)+dial(440,694,96,ink,36)
    h += '<g transform="translate(440 694) rotate(-23)"><ellipse rx="86" ry="35" fill="none" stroke="#839688" stroke-width="2"/><ellipse rx="43" ry="77" fill="none" stroke="#8c9b8e"/></g>'
    for angle in (0,90,180,270):
        h += f'<g transform="rotate({angle} 440 694)"><path d="M440 561 l-5 12 5-3 5 3z" fill="{brass}"/></g>'
    h += stroke('M372 699 L404 682 431 709 453 660 490 681 509 655',ink,2)
    for x,y,r in [(372,699,3),(404,682,6),(431,709,4),(453,660,7),(490,681,4),(509,655,3)]:
        h += disc(x,y,r,brass,chalk,1.6)
    h += grate(201,706,53,23,ink)+grate(636,691,57,23,ink)
    # Recessed parallel service lines terminate at the two actual consoles.
    for off in (0,6):
        h += stroke(f'M{306+off} 681 v-44 l24-24 h41 M{591+off} 615 v-36 h72',ink,2)
    parts.append(deck('main-hall',h))
    # Engine plate: concentric torque ring, bolted access covers, three coolant pipes.
    eng = dial(451,1428,112,'#547d75',60)+dial(451,1428,91,brass,30)
    for angle in range(0,360,45):
        eng += f'<g transform="rotate({angle} 451 1428)">'+panel(446,1307,10,19,'#5f8177')+disc(451,1311,2,chalk)+'</g>'
    for off,c in [(0,ink),(7,'#5b968a'),(14,brass)]:
        eng += stroke(f'M230 {1510+off} h57 l32-32 v-45 l30-30 M509 {1287+off} h41 l51 51 v97 l32 32',c,3)
    eng += grate(369,1547,92,26,ink)+grate(532,1455,44,23,ink)
    parts.append(deck('engineering',eng))
    # Security: polar plot, graticule and punched recorder tape.
    sec = dial(1086,268,79,'#687b89',48)
    for r in (26,50):
        sec += disc(1086,268,r,'none','#89939a')
    sec += stroke('M1004 268 H1168 M1086 186 V351','#879396',1.5)
    sec += stroke('M1052 287 l14 -25 21 11 27 -33 13 8','#697d87',2)
    for x,y in [(1052,287),(1066,262),(1087,273),(1114,240),(1127,248)]:
        sec+=disc(x,y,3,brass)
    sec += panel(963,323,52,17,'#c2b9ad','#8f8990')
    for x in range(967,1012,6):
        sec+=disc(x,328,1.5,'#6d7484')
    sec += grate(1140,324,51,17,'#7b8190')
    parts.append(deck('security',sec))
    # Storage: inset roller tracks, scale platform and loading guides.
    st = panel(910,1271,143,100,'#bdaa90','#947957',8)
    for dx in range(9,140,14):
        st += panel(910+dx,1279,7,84,'#d4c3a7','#998975',3)
    for x in (909,1055):
        st += stroke(f'M{x} 1262 h20 M{x} 1262 v16 M{x} 1384 h20 M{x} 1384 v-16',brass,4)
    st += grate(981,1432,66,22,'#8a7c67')
    parts.append(deck('storage',st))
    # Lanes turn with the corridors; each hatch has a different orientation.
    for x,y,angle in [(449,1055,0),(684,1074,90),(850,1074,90),(1094,614,0),(1094,462,0),(984,1170,0),(895,655,90)]:
        parts.append(f'<g transform="translate({x} {y}) rotate({angle})">'+grate(-32,-10,64,20,'#889582')+stroke('M-40 -19 H-26 M27 -19 H39',brass,3)+'</g>')
    return ''.join(parts)


def terminal(kind):
    dark, line, steel, light = '#172d33','#30484a','#788882','#e4d7b2'
    brass, glass = '#d6a15e','#00ffff'
    shadow = '<ellipse cx="48" cy="61" rx="43" ry="8" fill="#273c37" opacity=".24"/>'
    # Separate castings and controls read even when the screen animation is frozen.
    if kind == 'meeting':
        body = '<path d="M9 43 21 20 43 12 69 15 88 36 82 55 65 61 25 59z" fill="#283c3d"/>'
        body += '<ellipse cx="48" cy="34" rx="30" ry="19" fill="#bb925c" stroke="#394946" stroke-width="3"/><ellipse cx="48" cy="33" rx="22" ry="13" fill="#405452"/>'
        body += '<path d="M31 34 Q37 8 50 8 Q66 14 67 34 Q51 43 31 34Z" fill="#d5b781" stroke="#5a6860" stroke-width="2"/>'
        body += stroke('M35 32 Q45 17 59 16 M44 37 Q50 23 62 23',light,2)+disc(51,20,3,glass)+panel(35,51,25,3,brass)
    elif kind == 'life-support':
        body=panel(8,48,79,13,dark,line,4)
        for x in (18,46):
            body+=panel(x,13,22,41,steel,dark,7)+panel(x+4,19,14,25,'#5a9283',dark,4)+stroke(f'M{x+7} 23 v14',glass,2)+panel(x+3,8,16,9,brass,dark)
        body+=stroke('M28 9 V5 H58 V9 M70 40 H82 V55',line,4)+disc(77,32,8,light,dark,2)+stroke('M77 32 l3 -4',dark,1.7)
    elif kind == 'records':
        body=panel(7,42,80,17,steel,dark,4)+panel(14,12,58,34,dark,line,4)+panel(20,17,46,23,'#245656',dark)
        body+=stroke('M22 29 h7 l4-7 6 13 5-8 5 2 h14',glass,2)
        body+=panel(66,40,14,19,light,dark)+stroke('M69 45 h8 M69 49 h8 M69 53 h5',line,1.5)
        for x in (19,29,39,49): body+=panel(x,48,6,4,brass)
    elif kind == 'storage':
        body=panel(7,43,81,16,dark,line,4)+panel(10,28,43,18,'#ab7955',dark)+panel(13,14,36,15,'#d5ab75',dark)
        body+=stroke('M28 14 v33 M34 14 v33',light,2)+panel(56,12,7,40,steel,dark)+panel(53,9,29,18,dark,line)
        body+=stroke('M57 19 h3 l3-5 4 7 5-4 h5',glass,2)
        for x in range(17,81,10): body+=panel(x,50,6,3,steel)
    else:
        body='<path d="M9 54 14 28 22 15 75 15 85 36 81 57 18 60z" fill="#415956" stroke="#233837" stroke-width="3"/>'
        body+=panel(23,19,49,17,dark,steel,2)+stroke('M26 29 h8 l4-6 6 7 7-5 h17',glass,2)
        for x in (25,42,59):
            body+=disc(x,45,6,light,dark,2)+stroke(f'M{x} 45 l3-3',line,2)
    return shadow+body
