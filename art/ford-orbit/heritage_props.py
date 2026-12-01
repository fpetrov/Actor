"""Register the original Ford prop paintings on the corresponding physical faces of the orbit set."""
import argparse
from functools import lru_cache
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

from draw_eight_views import ASSET, PPU, ROOT, YAW, capture_positions
from apply_cel_layer import apply
from landscape import PAINT, ase_frame

PROPS = {'Woodcutters-Shed','Ford-Well','Market-Cart','Inn-yard-fence','Coppice-fence','Reeves-bridge'}


@lru_cache(maxsize=None)
def source(name):
    return np.asarray(ase_frame(PAINT/(name+'.aseprite')).convert('RGBA'))


def unit(v):
    return np.clip(v,0,.99999)


def between(a,b,t):
    return a + (b-a)*unit(t)


class Cel:
    def __init__(self, entry, index, raw, surface, original):
        mask,s,rx,ry,_ = capture_positions(surface,raw,index)
        dep = ((s[:,:,0].astype(float)*256+s[:,:,1])/65535)*24-12
        u=(rx+.5-2*entry['pivotX'])/(PPU*2)
        v=(2*entry['pivotY']-ry-.5)/(PPU*2)
        pitch=math.radians(43)
        yaw=math.radians(index*45-YAW.get(entry['texture'],0))
        horiz=v*math.sin(pitch)+dep*math.cos(pitch)
        self.x=u*math.cos(yaw)+horiz*math.sin(yaw)
        self.y=v*math.cos(pitch)-dep*math.sin(pitch)
        self.z=-u*math.sin(yaw)+horiz*math.cos(yaw)
        self.mask=mask & (original[:,:,3]>0)
        self.ids=s[:,:,2]
        if entry['texture']=='Woodcutters-Shed':
            # These physical silhouettes were added after the first editable drawings.
            # The two new paint layers supply coverage for the photographed bench and saw.
            self.mask |= mask & np.isin(self.ids,[7,12,16,17,18,19,21]) & (self.x>.05)
        self.layers=[np.zeros_like(original),np.zeros_like(original)]

    def stamp(self, area, name, u, v, *, gain=1., dye=(0.,0.,0.), alpha=255, marks=False, select=None):
        painting=source(name)
        ix=np.clip(np.rint(u).astype(int),0,painting.shape[1]-1)
        iy=np.clip(np.rint(v).astype(int),0,painting.shape[0]-1)
        pixels=painting[iy,ix]
        coverage=area & self.mask & (pixels[:,:,3]>=160)
        color=pixels[:,:,:3].astype(float)
        if select is not None: coverage &= select(color)
        target=self.layers[int(marks)]
        target[coverage,:3]=np.uint8(np.clip(color*np.asarray(gain)[...,None]+dye,0,255))[coverage]
        target[coverage,3]=alpha

    def ink(self, area, color):
        p=self.layers[1]
        p[area & self.mask,:3]=tuple(bytes.fromhex(color))
        p[area & self.mask,3]=255


def bridge(c):
    x,y,z,k=c.x,c.y,c.z,c.ids
    # Local coordinates are registered at the baked bounding-box centre and the crest of the deck.
    xx=x+11.7888; zz=z
    progress=np.clip((xx-8.45)/6.65,0,.99999)
    deck=.092+.18*np.sin(np.pi*progress)-.272
    dy=y-deck
    board=np.floor(progress*21).astype(int)
    fraction=progress*21-board
    # These are the individual, complete painted planks between the two rails in Footbridge.
    # Their original chipped ends, knots and broad runs of grain stay on the same boards.
    cuts=np.array([[22,35],[37,48],[52,63],[67,76],[81,92],[95,106],[110,120],[124,133]])
    ids=(board*5+board//4)%len(cuts)
    column=cuts[ids,0]+(cuts[ids,1]-cuts[ids,0])*unit(fraction)
    width=unit((z+1.02)/2.04); across=np.where(board%4==1,1-width,width)
    thermal=np.array([[4,2,-1],[-7,-3,3],[2,0,0],[5,2,-2],[-5,-3,2],[2,1,0]])[board%6]
    # The real deck is arched; locating it by distance to that arch avoids painting the handrails.
    planks=(k==25)&(dy>=-.095)&(dy<=.019)&(abs(z)<1.08)
    shadow=np.where(dy<-.025,.68,1.)
    c.stamp(planks,'Objects/Footbridge',column,between(14,40,across),gain=shadow,dye=thermal)
    # A nick on a toe or a single forged nail is legible amid the wide, quiet boards.
    seam=planks & (fraction>.942) & (dy>-.033)
    c.ink(seam,'51434a')
    nail=planks&(np.minimum(abs(z-.66),abs(z+.66))<.034)&(abs(fraction-.40)<.055)&(board%3!=2)
    c.ink(nail,'51434a')
    nailglint=planks&(abs(z-.67)<.023)&(abs(fraction-.53)<.047)&(board%4==0)
    c.ink(nailglint,'ac9991')

    sides=abs(z)>.80
    rail=(k==25)&sides&(dy>.16)
    run=(xx-8.57)/1.6025
    pos=run-np.rint(run)
    closest=abs(pos)*1.6025
    caps=(closest<.114)&(abs(abs(z)-.925)<.118)&(dy<.91)&(dy>.03)
    postX=between(4,18,(pos*1.6025+.12)/.24)
    postDepth=between(2,7,(abs(z)-.925+.10)/.20)
    postHeight=np.where((run<.16)|(run>3.84),.88,.74)
    postY=between(3,16,(postHeight-dy)/np.maximum(.3,postHeight))
    c.stamp(rail & ~caps,'Objects/Footbridge',between(22,132,(run%1.)),np.where(dy>.48,between(10,13.3,(.68-dy)/.17),between(43,47,(.31-dy)/.10)),
            gain=np.where(dy>.54,1.06,.81))
    c.stamp((k==25)&caps,'Objects/Footbridge',postX,postY,gain=np.where(abs(z)>.93,1.,.9))
    c.stamp((k==25)&caps&(dy>postHeight-.06),'Objects/Footbridge',postX,postDepth,gain=1.09,marks=True)
    c.stamp((k==25)&caps&(dy>.40)&(dy<.53)&((run<.12)|(run>3.88)),'Objects/Well',between(20,31,(pos*1.6025+.115)/.23),between(5,9,(.53-dy)/.13),marks=True)
    c.stamp((k==25)&sides&(dy<-.105),'Objects/Footbridge',between(24,121,(run%1.)),between(44,49,(-dy-.1)/.48),gain=.68)


FENCE_PATHS = {
    'Inn-yard-fence': [(0,0),(0,1.32),(1.15,1.50),(2.30,1.50),(3.45,1.50)],
    'Coppice-fence': [(0,0),(-.18,-1.25),(-.30,-2.5),(.65,-3.),(1.80,-3.)]
}


def fence(c, name):
    x,y,z,k=c.x,c.y,c.z,c.ids
    path=np.asarray(FENCE_PATHS[name])
    distances=(x[:,:,None]-path[:,0])**2+(z[:,:,None]-path[:,1])**2
    idx=distances.argmin(axis=2)
    dx,dz=x-path[idx,0],z-path[idx,1]
    post=(dx*dx+dz*dz)<.101**2
    # Top caps come straight from the original pollarded fence ends, complete with pale growth ring.
    c.stamp((k==14),'Objects/Fence',between(44,50,(dx+.092)/.184),between(2,6,(dz+.092)/.184),gain=1.02)
    face=np.clip((dx*.73+dz*.69+.094)/.188,0,1)
    c.stamp(post&(k==4),'Objects/Fence',between(8,12,face),between(7,21,1-y/.82),gain=np.where(idx%3==1,.92,1.04))
    # Distances along the adjacent timbers drive the two different original rail strips.
    step=path[1:]-path[:-1]
    du=x[:,:,None]-path[:-1,0]; dv=z[:,:,None]-path[:-1,1]
    factor=np.clip((du*step[:,0]+dv*step[:,1])/(step**2).sum(axis=1),0,1)
    near=((du-factor*step[:,0])**2+(dv-factor*step[:,1])**2).argmin(axis=2)
    p=np.take_along_axis(factor,near[:,:,None],2)[:,:,0]
    # Ground on the western grove falls several handbreadths. Anchor planks to their actual
    # tall/short rails and timber axis, so the same carved notch survives a reverse view.
    rail=(k==9)|(k==4)
    v=np.where(k==9,7.5+((.61-y)*26)%4,15.5+((.25-y)*26)%4)
    c.stamp(rail & ~post,'Objects/Fence',between(14,28,np.where(near%2==0,p,1-p)),v,gain=np.where(k==9,1.08,.90))
    rivet=post & (np.abs(y-.59)<.031) & (abs(face-.48)<.18)
    c.ink(rivet,'4b3d46')
    c.ink(rivet & (dx>.002) & (y>.59),'ae9a86')
    patina=post & (y<.13) & (abs(face-.65)<.22) & (idx%2==0)
    c.ink(patina,'5d5b4e')


def shed(c):
    x,y,z,k=c.x,c.y,c.z,c.ids
    # Both sides of FerryHouse's actual straw roof have two courses and frayed sheaf ends.
    # Fit its full stroke groups between ridge, original physical purlin and dripping eave.
    width=1.38; d=1.04
    start=unit(abs(z)/d)
    stripe=unit((x+width)/(2*width))
    sx=between(27,102,np.where(z<0,stripe,1-stripe))
    sy=between(16,51,start)
    cold=np.where(z>.06,.90,1.)
    c.stamp(k==8,'Buildings/FerryHouse',sx,sy,gain=cold)
    # Binding saddles on the physical ridge sit where the original cords cinch the straw.
    ridge=(k==9)|(k==21)|(k==4)
    c.stamp(ridge&(y>2.05),'Buildings/FerryHouse',between(26,104,stripe),between(9,15,(2.24-y)/.22))
    # The log stack uses the miniature saw-cut faces in Woodpile, from black bark to
    # warm sapwood. Each log has its own sampled end, aligned to the real centre.
    dist=np.full(x.shape,1e5)
    xc=np.zeros_like(x); yc=xc.copy(); variant=np.zeros_like(k)
    for row in range(4):
        for col in range(5-row):
            a=-.94+row*.105+col*.224;b=.12+row*.193
            radius=(x-a)**2+(y-b)**2
            closer=radius<dist; dist=np.minimum(dist,radius)
            xc=np.where(closer,a,xc);yc=np.where(closer,b,yc)
            variant=np.where(closer,(row+col)%3,variant)
    centres=np.array([[12.,24.],[23.,24.],[29.,18.]])
    ex,ey=centres[variant,0],centres[variant,1]
    c.stamp(k==14,'Objects/Woodpile',ex+(x-xc)*23,ey-(y-yc)*24,gain=1.06)
    bark=(k==14)&(dist>.079**2)&((y<yc-.015)|(x>xc+.059))
    c.ink(bark,'58434a')
    split=(k==14)&(dist<.082**2)&(x>xc-.059)&(x<xc+.012)&(np.abs(y-yc-(x-xc)*.4)<.012)&(variant!=1)
    c.ink(split,'835e4f')
    log=(k==4)&(dist<.13**2)&(y<.84)&(np.abs(z)<.70)&(x<.16)
    c.stamp(log,'Objects/Woodpile',between(19,28,(z+.65)/1.25),between(6,13,(y-yc+.115)/.23),gain=.97)
    # Split-log wall and four mortised legs use grain from the actual open carpenter's shop.
    c.stamp(k==0,'Buildings/Granary',between(30,42,((np.where(abs(z)>.74,x,z)*.92)%1)),between(52,66,(1.44-y)%1),gain=np.where(y>1.2,.86,1.0))
    c.stamp((k==4)&~log&(y>.20)&(y<1.56),'Buildings/Carpentry',between(16,21,((x+z)*5.4)%1),between(53,92,(1.56-y)/1.36),gain=.94)
    # The workbench and its hardware are on their actual independent supports.
    # The panel behind the bench is left bare so the saw has a readable silhouette.
    area=x>.07
    table=area&(k==16)
    top=table&(y>.59)
    c.stamp(table,'Buildings/Carpentry',between(82,114,(x-.09)/.98),between(78.3,82.3,(.61-y)/.14),gain=1.09)
    c.stamp(top,'Buildings/Carpentry',between(82,114,(x-.09)/.98),between(72,79,(.0-z)/.60),gain=1.10,marks=True)
    c.stamp(table & (z<-.55) & (y>.56),'Buildings/Carpentry',between(82,114,(x-.09)/.98),np.full_like(x,78.3),gain=1.13,marks=True)
    leg=area&(k==18)
    c.stamp(leg,'Buildings/Carpentry',between(82,86,((x+z)*8)%1),between(83,94,(.49-y)/.49))
    c.stamp(area&(k==19),'Buildings/Carpentry',between(84,108,(x-.11)/.90),between(80,85,(.46-y)/.12))
    c.stamp(area&(k==17),'Buildings/Carpentry',between(91,106,(x-.45)/.44),between(86,94,(.32-y)/.29))
    tool=(k==21)&area&(y>.59)&(y<.76)&(z>-.55)&(z<-.17)
    c.stamp(tool,'Buildings/Carpentry',between(94,107,(x-.49)/.36),between(70,79,(.74-y)/.15),marks=True)
    blade=(k==7)&area&(y>.96)&(y<1.20)
    c.stamp(blade,'Buildings/Carpentry',between(74,90,(x-.22)/.62),between(61,65,(1.16-y)/.19),gain=1.08,marks=True)
    c.ink(blade&(y<1.017),'a297a5')
    grip=(k==12)&area&(y>1.03)&(y<1.17)
    c.stamp(grip,'Buildings/Carpentry',between(94,98,(x-.81)/.16),between(58,64,(1.17-y)/.14),marks=True)
    pin=leg&(abs(z+.52)<.055)&(abs(y-.41)<.027)
    c.ink(pin,'a58a7c')
    c.stamp((k==2)&(y<.26),'Objects/Well',between(12,19,((x-z)*5)%1),between(28,37,(.23-y)/.21))


def well(c):
    x,y,z,k=c.x,c.y,c.z,c.ids
    ang=np.arctan2(z,x); perimeter=(ang+math.pi)/(2*math.pi)
    radius=np.hypot(x,z); stones=perimeter*13; at=stones%1
    cap=(k==24)|(k==2)
    # Map circumferential mortar courses to the front face of the original Well. Reuse
    # its real wet, violet stone grains with a broken cool rim over the recessed shaft.
    c.stamp(cap&(y<=.568),'Objects/Well',between(12,38,((perimeter*3.1)%1)),between(30,40,1-y/.56),
            gain=np.where(radius<.43,.66,1.00))
    # In the top-down source this lip is an ellipse. Index by physical radius and angle
    # so its blocks keep their highlight and inner soot at the same edge after a turn.
    face_ang=np.pi*(.12+((perimeter*1.75)%1)*.76)
    vu=25+radius/.64*17*np.cos(face_ang)
    vv=23.5+radius/.64*8.1*np.sin(face_ang)
    c.stamp(cap&(y>.548),'Objects/Well',vu,vv,gain=np.where(radius>.42,1.09,.81))
    c.ink((k==24)&(y>.608)&(at>.13)&(at<.47)&(radius>.598)&(np.cos(ang+.92)>.15),'afa2a2')
    c.stamp((k==4)&(y>.95)&(y<1.24),'Objects/Well',between(11,39,(x+.6)/1.2),between(5.3,10,(1.23-y)/.23))
    c.stamp((k==8)&(y>1.),'Objects/Well',between(19,31,(x+.15)/.30),between(4,10,(1.25-y)/.22))
    c.stamp((k==4)&(y<.59),'Objects/Well',between(23,30,(x+.11)/.22),between(20,27,(.57-y)/.20))
    c.stamp((k==9)&(y>.34),'Objects/Well',between(11,15,((z+.06)/.14)),between(4,26,(1.55-y)/1.21))
    c.stamp(k==3,'Buildings/Carpentry',between(31,72,(x+.69)/1.38),between(12,35,abs(z)/.47),
            gain=np.where(z>0,.90,1.02))
    c.ink((k==15)&(y<.10)&(abs(z+.15)<.035)&(x>-.22)&(x<-.07),'48505a')
    c.ink((k==15)&(y<.10)&(abs(z+.02)<.025)&(x>.04)&(x<.15),'3d4654')


def cart(c):
    x,y,z,k=c.x,c.y,c.z,c.ids
    wheel=(abs(x)>.53)&(y<.85)&(k!=0)
    # The original iron-bound wheel is seen side-on. Its paint follows the axle's
    # Z/Y plane on both sides, so the same spokes, hub pin and tyre scars persist.
    c.stamp(wheel,'Objects/Cart',22.5-(z-.13)/.408*10.,30.7-(y-.41)/.408*10.2,
            gain=np.where(x>0,.96,1.04))
    radius=np.hypot(z-.13,y-.41)
    c.ink(wheel & (radius<.059)&(abs(y-.42)<.034),'bc9578')
    sides=k==0
    span=np.where(abs(x)>.41,z+.8,x+.46)/np.where(abs(x)>.41,1.6,.92)
    band=np.clip(np.rint((y-.62)/.14),0,2)
    by=np.where(band==2,between(5,9,(.97-y)/.13),np.where(band==1,between(10,16,(.83-y)/.13),between(18,23,(.69-y)/.13)))
    c.stamp(sides,'Objects/Cart',between(8,38,span),by,gain=np.where(z>.75,.86,1.))
    c.stamp((k==4)&(abs(x)>.26)&(z<-.83),'Objects/Cart',between(43,57,(-.83-z)/.92),between(23.7,26.4,((x+.045)/.095)%1))
    box=(k==4)&(abs(x+.14)<.25)&(y>.56)&(z>.12)
    c.stamp(box,'Objects/Supplies',between(8,19,(x+.39)/.50),between(4,15,(1.0-y)/.42))
    straw=(k==8)&(y>.54)
    c.stamp(straw,'Objects/Cart',between(8,22,(x+.03)/.38),between(4,16,(.91-y)/.35))
    c.stamp(straw & (y>.87),'Objects/Woodpile',between(18,31,(x+.03)/.38),between(7,16,(z+.49)/.49))
    band=(k==15)&(x>.09)&(x<.24)
    c.stamp(band,'Objects/Cart',between(18,22,(x-.12)/.08),between(2,17,(z+.5)/.5),gain=.88)
    # The cold blue folded blanket is lifted straight from Cart's load. Let one edge
    # drape across the left rail and leave the rest of the warm load exposed.
    top=(k==4)&(y>.969)&(z>.18)&(z<.61)&(x>-.40)&(x<.09)
    side=(box|sides)&(x<-.28)&(y>.65)&(y<.98)&(z>.18)&(z<.61)
    fabricu=between(24.5,39.,(z-.18)/.43)
    fabricv=np.where(top,between(2,10,(.085-x)/.47),between(9,19,(.98-y)/.33))
    c.stamp(top|side,'Objects/Cart',fabricu,fabricv,marks=True,select=lambda rgba:(rgba[:,:,2]-rgba[:,:,0]>4)&(rgba[:,:,2]>=rgba[:,:,1]))
    pin=(k==4)&(abs(x)>.427)&(abs(abs(z)-.73)<.047)&(abs(y-.86)<.024)
    c.ink(pin,'b2a09a')


def stage(plates,out):
    out.mkdir(parents=True,exist_ok=True)
    rows = [v for v in json.loads((ASSET/'Drawings.json').read_text())['views'] if v['texture'] in PROPS]
    for row in rows:
        name=row['texture']; w,h=row['width'],row['height']
        old=np.array(Image.open(ASSET/(name+'.png')).convert('RGBA'))
        before=out/(name+'-before.png')
        if not before.exists(): Image.fromarray(old).save(before)
        guide=np.asarray(Image.open(plates/(name+'-Neutral.png')).convert('RGBA'))
        surface=np.asarray(Image.open(plates/(name+'-Surface.png')).convert('RGBA'))
        layers=[Image.new('RGBA',(4*w,2*h)) for _ in range(2)]
        for i in range(8):
            lx,ly=i%4*w,i//4*h
            region=np.s_[2*ly:2*(ly+h),2*lx:2*(lx+w)]
            c=Cel(row,i,guide[region],surface[region],old[ly:ly+h,lx:lx+w])
            if name in FENCE_PATHS: fence(c,name)
            elif name=='Reeves-bridge': bridge(c)
            elif name=='Market-Cart': cart(c)
            elif name=='Ford-Well': well(c)
            else: shed(c)
            for target,pixels in zip(layers,c.layers):
                target.paste(Image.fromarray(pixels), (lx,ly))
        for suffix,picture in zip(('material','fittings'),layers):
            folder = out/suffix
            folder.mkdir(exist_ok=True)
            picture.save(folder/(name+'.png'),optimize=True)
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['paint','apply'])
    parser.add_argument('--bake',type=Path,default=ROOT/'build/ford-cels/bake')
    parser.add_argument('--staging',type=Path,default=ROOT/'build/ford-cels/heritage')
    parser.add_argument('--replace',action='store_true',help='Regenerate only the two derived Ford paint layers')
    args=parser.parse_args()
    drawings=stage(args.bake,args.staging)
    if args.command=='apply':
        for folder,layer in [('material','Ford timber, cloth and stone'),('fittings','Ford fittings and wear')]:
            apply(args.staging/folder,layer,[row['texture'] for row in drawings],replace=args.replace)
