"""Register original Ford village brushwork on the two orbit houses, then add an editable Aseprite layer.

    python3 art/ford-orbit/heritage_houses.py --preview
    python3 art/ford-orbit/heritage_houses.py --apply

An existing heritage layer is an artist's original and will never be replaced by this tool.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt

from apply_cel_layer import apply
from draw_eight_views import ASSET, ROOT, capture_positions
from landscape import ase_frame


BUILDINGS = ROOT / "Agents Arena/Assets/Art/Ford/Buildings"
HOUSES = ("Wayfarers-Inn", "Dyers-House")
LAYER = "Ford village - slate and joinery"


class Paint:
    """Native pixel coordinates in the flat game's original RGBA cels."""
    def __init__(self):
        self.source = {}
        for name in ("Carpentry","Granary","HerbCottage","Bakehouse","Watermill","OilHouse","Shrine"):
            im=np.asarray(ase_frame(BUILDINGS/(name+".aseprite")))
            # Slates along the top of the original silhouette have empty corners.
            # Sample the nearest actual painted pigment at those few positions.
            yy,xx=distance_transform_edt(im[:,:,3]==0,return_distances=False,return_indices=True)
            self.source[name]=im[yy,xx,:3]

    def at(self, name, x, y):
        source=self.source[name]
        i=np.clip(np.floor(x).astype(int),0,source.shape[1]-1)
        j=np.clip(np.floor(y).astype(int),0,source.shape[0]-1)
        return source[j,i].astype(float)

    def patch(self,name,rect,u,v):
        left,top,right,bottom=rect
        return self.at(name,left+np.clip(u,0,.9999)*(right-left),top+np.clip(v,0,.9999)*(bottom-top))

    def roof(self, inn, u, t, dormer, side):
        # Use the complete five stepped courses at their original relative
        # sizes. Each shingle carries the exact dark lower lip, worn amber
        # chip and plum-pink upper reflection from the village illustration.
        tx=np.clip(u,0,1); ty=np.clip(t,0,1)
        if inn:
            lo=18.-3.*ty; hi=129.+3.*ty
            sx=lo+(hi-lo)*tx
            sy=9.+ty*40
            # Preserve the original tough cap at the lower edge of a pitch.
            body=self.at("Carpentry",sx,sy)
            # Ridge-side repairs came from the darker hand-painted bakehouse.
            repair=(ty<.17)&(tx>.67)&(tx<.87)
            replacement=self.at('Bakehouse',78.+tx*32,33.+ty*44)
            body=np.where(repair[:,:,None],replacement,body)
        else:
            sx=19.-4.*ty+(97.+8.*ty)*tx
            sy=9.+ty*38.5
            # HerbCottage has a gable drawn over the middle of its front
            # pitch. Patch only its footprint with adjacent intact slates
            # from the *same course*. Avoid copying that gable into the roof.
            under_gable=(sy>31)&(abs(sx-67)<(sy-30)*.85+3)
            sx=np.where(under_gable,sx+35,sx)
            body=self.at('HerbCottage',sx,sy)
        # The dormer is under one metre across. A sample of two short
        # courses fits here; shrinking a full house roof would lose its chips.
        dormer_paint=self.at('Carpentry',68+np.clip(u,0,1)*28,17+np.clip(t,0,1)*13)
        body=np.where(dormer[:,:,None],dormer_paint,body)
        # Back pitch takes the blue, front pitch keeps the stock dusk glow.
        tint=np.where((side>0)[:,:,None],np.array([.87,.89,.96]),np.array([1.01,1.005,1.01]))
        return np.clip(body*tint,0,255)

    def logs(self,along,y,inside):
        # Broad native planks fitted one continuous course at a time. The
        # source's bright crown, split, edge-light and joints remain together.
        row=np.floor((2.10-y)*26/7).astype(int)
        col=np.floor(along*26).astype(int)
        flip=(row%3)==2
        stem=np.where(flip,-col,col)+3*row
        boardu=(stem%28)/28.
        boardu=np.where(boardu>.50,1-boardu,boardu)*2
        boardv=((2.10-y)*26/7)%1
        panel=self.patch('Granary',(29,55,44,61),boardu,boardv)
        alternate=self.patch('Granary',(77,61,92,67),boardu,boardv)
        face=np.where((row%3==1)[:,:,None],alternate,panel)
        # The old underside is the dark side of a carpentry beam, shown only
        # where the pitch and the sill cut off the light on the actual wall.
        return face*inside[:,:,None]

    def post(self,across,y):
        return self.patch('Carpentry',(19,57,26,96),across,(1.79-y)/1.6)

    def beams(self,along,across):
        return self.patch('Carpentry',(31,50,48,55),(along*1.52)%1,across)


def render(entry,view,raw,surface,paint):
    name=entry['texture']; inn=name==HOUSES[0]
    native,representative,sample_x,sample_y,_=capture_positions(surface,raw,view)
    ry,rx=np.indices(surface.shape[:2]); s=surface
    mask=s[:,:,3]>128
    mat=s[:,:,2].astype(int)
    depth=(s[:,:,0].astype(float)*256+s[:,:,1])/65535*24-12
    u=(rx+.5-2*entry['pivotX'])/52
    up=(2*entry['pivotY']-ry-.5)/52
    pitch=math.radians(43)
    yaw=math.radians(45*view-(0 if inn else 10))
    ahead=up*math.sin(pitch)+depth*math.cos(pitch)
    x=u*math.cos(yaw)+ahead*math.sin(yaw); z=-u*math.sin(yaw)+ahead*math.cos(yaw)
    y=up*math.cos(pitch)-depth*math.sin(pitch)
    w,d,e,peak=(3.60,2.70,1.89,3.35) if inn else (2.90,2.25,1.68,2.86)
    canvas=np.zeros((*mask.shape,4),'u1')
    def put(area,col):
        region=mask&area
        canvas[region,:3]=np.uint8(np.clip(col[region],0,255))
        canvas[region,3]=255
    # Extend the native paint over the newly revealed cloth shop porch and the
    # inn's serving hatch, including their thin end faces and underside. Input
    # lamps remain the emissive source; opaque pixels here come from the
    # registered, neutral geometry capture.
    if inn:
        addition=(abs(x+1.15)<.49)&(z< -1.375)&(z> -1.74)&(y>.49)&(y<1.55)
    else:
        cover=(abs(x-.47)<.62)&(z< -1.147)&(z> -1.82)&(y>1.44)&(y<2.19)
        hatch=(abs(x-1.17)<.41)&(z< -1.16)&(z> -1.32)&(y>.74)&(y<1.28)
        addition=cover|hatch
    put(addition,raw[:,:,:3])
    rz=(d+.48)/2
    has_dormer=inn&(mat==3)&(z<-.45)&(abs(x-.50)<.48)&(y>peak+.06+z*(peak-e+.12)/rz+.075)
    ru=np.where(has_dormer,(z+.91)/1.04+.5,x/(w+.48)+.5)
    rt=np.where(has_dormer,abs(x-.50)/.415,abs(z)/rz)
    porch=(not inn)&(mat==3)&(z<-.85)&(abs(x-.47)<.62)&(y<2.22)
    ru=np.where(porch,(z+1.765)/.80,ru)
    rt=np.where(porch,abs(x-.47)/.57,rt)
    side=np.where(porch,x-.47,np.where(has_dormer,x-.50,z))
    slit=(mat==3)|(mat==5)
    put(slit,paint.roof(inn,ru,rt,has_dormer|porch,side))
    # The thick dark strip on the old model was a tarred ridge board. Break up
    # its silhouette with the actual narrow ridge highlights in Carpentry.
    ridge=(mat==15)&(y>peak-.07)&(abs(z)<.086)&(abs(x)<w/2+.22)
    cap=paint.at('Carpentry',24+(x*25)%98,10+np.clip(1.5+z*21,0,4))
    put(ridge,cap*.46+np.array([36.,29.,39.]))
    # Cap and shaft use distinct areas of the bakehouse chimney. Turn the
    # brush around the square stack so the masonry has proper side values.
    cx,cz,top=(-1.04,.50,4) if inn else (.80,.42,3.43)
    signedx,signedz=x-cx,z-cz
    chimney_wall=(mat==6)&(abs(signedx)<.29)&(abs(signedz)<.31)
    chim_side=abs(signedx)>.211
    chim_u=np.where(chim_side,signedz/.48+.5,signedx/.44+.5)
    chim_v=np.clip((top-.22-y)/.78,0,1)
    brick=paint.patch('Bakehouse',(39,51,54,63),chim_u,chim_v)
    brick*=np.where(chim_side,.85,np.where(signedz>0,.89,1.02))[:,:,None]
    put(chimney_wall,brick)
    band=chimney_wall & (y>top-.18)
    put(band,paint.patch('Bakehouse',(38,48,54,52),chim_u,np.clip((top-y)/.16,0,1)))


    # Read the current receiving face in house space. Both gables share the
    # same plank stock as the main game, but different fixed portions of it.
    gable=abs(x)>w/2-.08
    along=np.where(gable,z,x)
    facing=np.where(gable,np.where(x>0,.87,.98),np.where(z>0,.90,1.02))
    under=np.where((y>e-.21)&(y<e+.08),.71,1)
    near_foot=np.where(y<.31,.80,1.)
    panels=(mat==0)|(mat==1)
    wooden=paint.logs(along,y,facing*under*near_foot)
    # Small gable panels on the dyeworks keep their limewash. Temper the warm
    # grain with the original, chalky Shrine stone instead of a flat white.
    plaster=paint.patch("Shrine",(20,45,26,54),(along*1.51)%1,(y*1.27)%1)
    lime=wooden*.49+plaster*.31+np.array([35.,33.,26.])
    put(panels,np.where(((mat==1)&(y>e-.03))[:,:,None],lime,wooden))

    # Ink the weight of an original village corner post: the turned face
    # catches a warm key, with the dark edge falling onto the adjacent logs.
    half=np.where(gable,d/2,w/2)
    corner=half-abs(along)
    post_edge=panels & (corner>=.035)&(corner<.157)&(y>.23)&(y<e)
    vp=paint.post(np.clip(corner/.157,0,1),y)*facing[:,:,None]
    vp*=np.where(corner>.112,.70,1.)[:,:,None]
    put(post_edge,vp)
    vertical=((mat==9)|(mat==21))&(abs(abs(x)-w/2)<.13)&(abs(abs(z)-d/2)<.14)&(y<e+.08)&(y>.2)
    put(vertical,vp)
    headers=np.isin(mat,[0,4,9,15,21])&(abs(y-e)<.085)&(abs(x)<w/2+.08)&(abs(z)<d/2+.10)
    put(headers,paint.beams(along,(e+.09-y)/.18)*facing[:,:,None])
    doorx=-.35 if inn else .47
    door=(mat==16)&(z<-d/2)
    door_u=(x-doorx+.31)/.62; door_v=(1.50-y)/1.40
    # The heartwood panels are sampled around the old door ring. The ring's
    # actual geometry and its brass glint remain on the appropriate side.
    doorpaint=paint.patch('HerbCottage',(57,66,78,96),door_u,door_v)
    put(door,doorpaint)
    jamb=np.isin(mat,[4,9])&(z<-d/2-.02)&(abs(abs(x-doorx)-.37)<.068)&(y>.05)&(y<1.56)
    rawpost=paint.patch('Bakehouse',(32,94,37,122),(x-doorx+.415)% .74/.09,door_v)
    put(jamb,rawpost)
    lintel=(mat==0)&(z<-d/2-.035)&(abs(x-doorx)<.48)&(abs(y-1.57)<.082)
    put(lintel,paint.patch('Bakehouse',(67,92,88,98),(x-doorx+.46)/.92,(1.65-y)/.16))

    # Follow each aperture in its own coordinates. Closed boards, shutters,
    # wall lamps and the dormer's little window are distinct stage pieces.
    apertures=[
        ((1.06 if inn else -.66,.75,-d/2-.012),0,1.,inn),
        ((w/2+.012,.73,-.08),-90,1.,True),
        ((-w/2-.012,.74,.07),90,1.,inn),
        ((-.95 if inn else -.59,.78,d/2+.012),180,1.,False),
        ((.93 if inn else .60,.81,d/2+.012),180,1.,True)]
    if inn:
        apertures.extend([((.50,2.07,-1.40),0,.56,True),((-1.15,.88,-1.362),0,.82,True)])
    else:
        apertures.append(((1.17,.78,-1.137),0,.65,False))
    for (wx,wy,wz),angle,scale,open_shutters in apertures:
        rad=math.radians(angle)
        xx=((x-wx)*math.cos(rad)-(z-wz)*math.sin(rad))/scale
        zz=((x-wx)*math.sin(rad)+(z-wz)*math.cos(rad))/scale
        yy=(y-wy)/scale
        face=(abs(zz+.105)<.17)&(yy>-.03)&(yy<.73)&(abs(xx)<.57)
        shutter=face&(mat==17)
        sh_u=(abs(xx)-.354)/.179
        sh_v=(.615-yy)/.53
        sh=paint.patch('HerbCottage',(21,66,28,81),sh_u,sh_v)
        put(shutter,sh*np.where(zz>-.085,.89,1.)[:,:,None])
        if open_shutters:
            pane=(mat==11)&face
            pu=(xx+.255)/.51; pv=(.615-yy)/.52
            # The original square of ivory-gold has little honey-red corners,
            # a distinct sill and the same raised wooden cross as the sprite.
            glassx=np.where(pu<.5,31+np.clip(pu*2,0,.999)*4,37+np.clip(pu*2-1,0,.999)*4)
            glassy=np.where(pv<.5,67+np.clip(pv*2,0,.999)*4,73+np.clip(pv*2-1,0,.999)*4)
            cp=paint.at('HerbCottage',glassx,glassy)
            put(pane,cp)
        else:
            closed=face&(mat==4)&(abs(xx)<.29)&(yy>.08)&(yy<.62)
            put(closed,paint.patch('Granary',(48,52,70,70),(xx+.27)/.54,(.62-yy)/.54))
    if not inn:
        # On the gable end transfer the actual HerbCottage porch: the narrow
        # blonde ridge and its paired chestnut rafters meet above the door.
        # Restrict it to the vertical gable skin, preserving the side pitch
        # and the cutouts around the hanging cloth.
        front=(abs(z+1.765)<.075)&(abs(x-.47)<.59)&(y>1.48)&(y<2.10)&np.isin(mat,[0,1,4,9,15,21])
        qu=(x-.47+.57)/1.14
        qv=(2.075-y)/.515
        facade=paint.patch('HerbCottage',(47,34,86,58),qu,qv)
        put(front,facade)
    # The coping from the Watermill replaces featureless mesh stone with
    # genuine staggered mauve blocks and their short warm struck edges.
    stone=(mat==2)&(y<.30)
    su=((along*24+15)%44)/44
    sv=(.27-y)/.28
    block=paint.patch('Watermill',(48,118,92,126),su,sv)
    step=(z< -d/2-.15)&(abs(x-doorx)<.53)
    paver_u=(x-doorx)+.5
    paver_v=(-z-d/2-.12)/.52
    tread=paint.patch('Shrine',(34,76,54,78),paver_u,paver_v)
    riser=paint.patch('Shrine',(34,78,54,80),paver_u,paver_v)
    upper=(abs(y-.158)<.012)|(abs(y-.0795)<.013)
    paver=np.where(upper[:,:,None],tread,riser)*.87
    put(stone,np.where(step[:,:,None],paver,block)*facing[:,:,None])
    # Keep one native edge on each cel. Within that edge, integrate four
    # surface samples of the same material to suppress oblique stair-step
    # moiré in the little wood-grain strokes and joints between shingles.
    selected=canvas[sample_y,sample_x]
    target=selected.copy()
    target[~native]=0
    count=np.zeros(native.shape)
    color=np.zeros((*native.shape,3))
    for a,b in ((0,0),(1,0),(0,1),(1,1)):
        tap=canvas[a::2,b::2]
        valid=(mat[a::2,b::2]==representative[:,:,2])&(tap[:,:,3]>0)
        count+=valid
        color+=tap[:,:,:3]*valid[:,:,None]
    measured=color/np.maximum(1,count[:,:,None])
    coverage=native&(target[:,:,3]>0)
    target[coverage,:3]=(selected[coverage,:3]*.38+measured[coverage]*.62).astype('u1')
    return Image.fromarray(target)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    mode=cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--apply',action='store_true')
    mode.add_argument('--preview',action='store_true')
    cli.add_argument('--bake',type=Path,default=ROOT/'build/ford-cels/bake')
    cli.add_argument('--staging',type=Path,default=ROOT/'build/ford-cels/heritage-houses')
    args=cli.parse_args()
    entries=[i for i in json.loads((ASSET/'Drawings.json').read_text())['views'] if i['texture'] in HOUSES]
    paint=Paint();args.staging.mkdir(parents=True,exist_ok=True)
    for e in entries:
        stem=e['texture'];w,h=e['width'],e['height']
        surf=Image.open(args.bake/(stem+'-Surface.png')).convert('RGBA')
        neutral=Image.open(args.bake/(stem+'-Neutral.png')).convert('RGBA')
        sheet=Image.new('RGBA',(4*w,2*h))
        for view in range(8):
            xx,yy=view%4*w,view//4*h
            box=2*xx,2*yy,2*(xx+w),2*(yy+h)
            cel=render(e,view,np.asarray(neutral.crop(box)),np.asarray(surf.crop(box)),paint)
            sheet.paste(cel,(xx,yy))
        sheet.save(args.staging/(stem+'.png'))
        if args.preview:
            im=Image.open(ASSET/(stem+'.png')).convert('RGBA')
            im.alpha_composite(sheet)
            im.save(args.staging/(stem+'-preview.png'))
    if args.apply:
        apply(args.staging,LAYER,HOUSES,below='Carving and ornament')


if __name__=='__main__':
    main()
