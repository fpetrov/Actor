"""Illustrated construction sheets for the Ford's eight-direction props.

X is measured across the original page. Y is ground depth, positive toward
the front view, and Z is height above ground. All three use native pixels.
"""
import math
import numpy as np


def ink(m, xy):
    return tuple(m.filled[xy[1], xy[0]])


def patch(rect):
    l,t,r,b=rect
    return [(l,t),(r,t),(r,b),(l,b)]


def face(m, points, *, color=None, uv=None, tone=1., opaque=True):
    m.face([(x-m.w/2,y,z) for x,y,z in points],uv,tone,opaque,color)


def timber(m,start,end,width,height,paper,cap=None):
    """A squared length of wood, with end grain and four connected flanks."""
    a,b=np.array(start,dtype=float),np.array(end,dtype=float)
    axis=b-a;axis/=np.linalg.norm(axis)
    u=np.cross(axis,(0,0,1))
    if np.linalg.norm(u)<.01:u=np.array([1.,0.,0.])
    u*=width/(2*np.linalg.norm(u))
    v=np.cross(axis,u);v*=height/(2*np.linalg.norm(v))
    rings=[[p-u-v,p+u-v,p+u+v,p-u+v] for p in (a,b)]
    for i in range(4):
        j=(i+1)%4
        mid=rings[0][i]+rings[0][j]-2*a
        tone=1.04 if mid[2]>.4 else (.86 if mid[0]>.2 else .95)
        face(m,[rings[0][i],rings[1][i],rings[1][j],rings[0][j]],uv=patch(paper),tone=tone)
    for ring in rings: face(m,ring,uv=patch(cap or paper),tone=.9)


def disc(m,axis,start,end,r,cap,rim,n=16,r2=None,grain=None):
    """Native-scale barrel or log, with individually painted end grain."""
    a,b=np.asarray(start),np.asarray(end)
    # axis picks a consistent orientation for ink already present on the page
    u,v=((np.array([1,0,0]),np.array([0,0,1])) if axis=='y' else
         (np.array([1,0,0]),np.array([0,1,0])) if axis=='z' else
         (np.array([0,1,0]),np.array([0,0,1])))
    rings=[[p+rr*(math.cos(t*math.tau/n)*u+math.sin(t*math.tau/n)*v) for t in range(n)]
           for p,rr in ((a,r),(b,r if r2 is None else r2))]
    x,y,rx,ry=cap
    def capuv(t):return (x+rx*math.cos(t*math.tau/n),y-ry*math.sin(t*math.tau/n))
    for i in range(n):
        j=(i+1)%n
        phase=math.tau*(i+.5)/n
        shade=.88+.13*(1+math.sin(phase))*.5-.025*math.cos(phase)
        if grain:
            # Continuous bark runs along each split. A narrow illuminated strip
            # follows the upper edge and meets the exposed cut on both ends.
            bark_tone=(.60+.40*(.5+.5*math.sin(phase))+.04*math.cos(3*phase))
            for k in range(3):
                def strip(k,t):
                    return rings[0][t]+(rings[1][t]-rings[0][t])*(k/3)
                polygon=[strip(k,i),strip(k+1,i),strip(k+1,j),strip(k,j)]
                sample=grain[i%len(grain)]
                bx,by,ex,ey=sample
                u=lambda n:(bx+(ex-bx)*n/3,by+(ey-by)*n/3)
                coords=[u(k),u(k+1),np.add(u(k+1),(.7,0)),np.add(u(k),(.7,0))]
                face(m,polygon,uv=coords,tone=bark_tone+.025*k)
        else:
            face(m,[rings[0][i],rings[1][i],rings[1][j],rings[0][j]],uv=patch(rim),tone=shade)
        for p,ring,shade in ((a,rings[0],.92),(b,rings[1],1.0)):
            face(m,[p,ring[i],ring[j]],uv=[(x,y),capuv(i),capuv(j)],tone=shade)


def rounded(m,cx,depth,z,rx,ry,rz,profile=1.):
    """Stone or fabric seen over its shoulder, with full continuous volume."""
    def pt(t,lat):
        span=max(0.,math.cos(lat))**profile
        return (cx+rx*span*math.cos(t),depth+ry*span*math.sin(t),max(.15,z+rz*math.sin(lat)))
    for i in range(20):
        a,b=i*math.tau/20,(i+1)*math.tau/20
        for j in range(8):
            lat=lambda k:(k/8-.5)*math.pi
            ring=[pt(a,lat(j)),pt(b,lat(j)),pt(b,lat(j+1)),pt(a,lat(j+1))]
            coords=[(x,m.h+depth+abs(y-depth)-zz) for x,y,zz in ring]
            face(m,ring,uv=coords,tone=.96+.04*max(0,math.sin(a)))


def cart_wheel(m,depth):
    x,z,r=23.3,10.45,10.25
    # The near and far wheels are built from the same iron tyre, wooden felloe,
    # spokes and axle. The gaps between spokes are real openings.
    for i in range(24):
        a,b=i*math.tau/24,(i+1)*math.tau/24
        def point(t,rad,y):return (x+rad*math.cos(t),y,z+rad*math.sin(t))
        outer,inner=r,r-2.05
        for y in (depth-1.05,depth+1.05):
            ring=[point(a,outer,y),point(b,outer,y),point(b,inner,y),point(a,inner,y)]
            face(m,ring,uv=[(xx,30.2-(zz-z)) for xx,_,zz in ring],tone=1 if y>depth else .92)
        for rad,swatch in ((outer,(20,20,25,21.5)),(inner,(20,22,25,23.5))):
            ring=[point(a,rad,depth-1.05),point(b,rad,depth-1.05),point(b,rad,depth+1.05),point(a,rad,depth+1.05)]
            face(m,ring,uv=patch(swatch),tone=.92+.09*math.sin((a+b)/2))
    for i in range(8):
        t=math.tau*i/8
        end=(x+(r-1)*math.cos(t),depth,z+(r-1)*math.sin(t))
        timber(m,(x,depth,z),end,1.6,1.7,(20,29,24,31))
    disc(m,'y',(x,depth-1.6,z),(x,depth+1.8,z),2.25,(23.3,30.2,2.2,2.2),(22,28,25,30),12)


def cart(m):
    # Flat chassis, two separated shafts, shallow plank bed and two wheel hubs.
    timber(m,(23.3,-27,10.45),(23.3,-3.05,10.45),3,3,(8,20,17,23))
    # The shafts attach inside the wide axle. Their tips register with the
    # painted handles on source rows 16 and 26.
    for y in (-14.7,-5.1):
        timber(m,(8,y,13.7),(58.2,y,12.2),2.2,2.35,(42,25,58,27))
    m.block(7,18,41,23,-5.9,18.5,side=(10,18,23,23),cap=(8,18,31,21))
    # A wooden crate, a fold of blue wool over the rear crate, and a smaller
    # square chest sit inside the bed. Side swatches continue the same boards.
    m.block(9,5,25.8,18.5,-10.3,8.9,side=(10,6,18,18),cap=(9,4,24,8))
    m.block(24,3.3,35.6,17,-10.1,8.4,side=(27,4,33,14),cap=(26,3,33,7))
    m.block(30.2,12.4,39.4,21,-5.75,7,side=(31,12,38,21),cap=(31,12,38,15))
    for y in (-24.2,-5.8):
        timber(m,(7.7,y,12.8),(7.7,y,21.2),1.7,1.7,(6,17,9,22))
        timber(m,(40.5,y,11.7),(40.5,y,29.5),1.7,2.,(39,8,42,23))
    for y in (-27,-3.4):cart_wheel(m,y)


def fence(m):
    for a,b in ((7.4,11.1),(15.2,18.8)):
        m.block(11,a,49,b,-6,2.8,side=(17,a,25,b))
    for l,t,r,b in ((9,3.1,15,23),(28,6,32,21.8),(45,2.1,51,23)):
        m.block(l,t,r,b,-3.4,5.4,side=(l+1,t+2,r-1,b-1),cap=(l+1,t+.5,r-1,t+2))
    for l,r in ((5,18),(24,36),(41,55)):m.deck((l,21.5,r,26),.1)


def woodpile(m):
    # The rings at the cut ends are separate from the lengthwise bark.
    # Slightly stagger both ends as real split billets do when stacked.
    logs=[(10,26.5,4.25),(18.8,26.6,4.1),(27,26.4,4.25),(35.5,26.6,4.2),(43.25,26.7,3.9),
          (13.5,20.7,4.2),(22.4,20.6,4.35),(31.05,20.1,4.15),(39.5,20.7,3.95),
          (18.45,15.2,4.35),(26.8,14.7,4.4),(34.6,14.65,3.75)]
    for i,(x,row,r) in enumerate(logs):
        front=-3.1-.45*(i%3);z=m.h+front-row
        cut=(x,row,r-.4,r-.5)
        bark=[(21,10,23,5),(30,11,32,6),(16,13,19,8),(26,11,29,5)]
        disc(m,'y',(x+3.2,-29.4-(i%3)+2.7*(i//5),z+.3),(x,front,z),r,cut,bark[i%4],10,grain=bark)


def sawhorse(m):
    for depth in (-16.5,-4.9):
        for x,lean in ((13,-4.3),(34,4.6)):
            timber(m,(x+lean,depth+(2.2 if depth>-10 else -2.4),.65),(x,depth,21),4.6,3.7,(8,27,12,13))
    timber(m,(7,-10,20.75),(40.5,-10,20.75),9.8,5.25,(7,8,40,13),(8,8,14,12))
    # The steel hand saw lies flat on the wide timber. Its grip has an opening.
    m.deck((18,2,36,11),23.5)
    for i,(x,y) in enumerate(((16,-4.7),(22.2,-2.8))):
        disc(m,'y',(x+6.2,y-9,2.8),(x,y,2.65),2.85,(x,m.h+y-2.65,2.5,2.25),(17,28,25,23),10)
    m.deck((29.2,29,36,36),.15)


def well(m):
    # An open stone well, with a coping ring, a dark inner shaft, a bucket
    # suspended on rope, and a horizontal winding drum between two oak posts.
    cx,cy=27.,-18.
    n=32
    def p(i,r,z):
        t=i*math.tau/n
        return (cx+r*math.cos(t),cy+r*math.sin(t),z)
    for i in range(n):
        j=i+1
        wall=[p(i,16.5,.4),p(j,16.5,.4),p(j,16.6,10.4),p(i,16.6,10.4)]
        def stone_uv(v):
            return [(x,m.h+cy+abs(y-cy)-z) for x,y,z in v]
        face(m,wall,uv=stone_uv(wall),tone=.96)
        lip=[p(i,16.75,10.3),p(j,16.75,10.3),p(j,16.75,12.35),p(i,16.75,12.35)]
        face(m,lip,uv=stone_uv(lip))
        slab=[p(i,16.75,12.35),p(j,16.75,12.35),p(j,13.,12.35),p(i,13.,12.35)]
        face(m,slab,uv=stone_uv(slab),tone=1.03 if (i%4) else .94)
        inner=[p(i,13,12.35),p(j,13,12.35),p(j,13,1.),p(i,13,1.)]
        face(m,inner,uv=patch((17,18,24,24)),tone=.75)
        face(m,[(cx,cy,.9),p(i,13,.9),p(j,13,.9)],color=ink(m,(22,23)),tone=.72)
    m.deck((5,39,49,45),.15)
    for x in (13.0,38.6):
        timber(m,(x,-16,9),(x,-16,27.6),4.2,4.8,(11,24,16,3),(11,3,16,5))
    disc(m,'x',(11,-16,23.7),(42.5,-16,23.7),1.85,(13,7.1,1.6,1.65),(14,6,20,10),12)
    disc(m,'x',(21,-16,23.7),(32,-16,23.7),3.,(26,7,2.5,2.5),(21,5,32,10),16)
    timber(m,(42.5,-16,23.7),(43.5,-15.1,19.25),1.5,1.45,(40,6,42,11))
    timber(m,(43.,-15.1,19.25),(47,-15.1,19.25),1.6,1.6,(42,11,48,13))
    timber(m,(27.6,-13.2,23.7),(27.6,-13.2,9.5),.85,.85,(26,12,28,21))
    disc(m,'z',(27.6,-13.2,5.4),(27.6,-13.2,10),3.5,(27.6,23.6,2.9,1.6),(24.7,22,30,26),12,r2=3.8)


def bridge(m):
    # Deck paint ends at the kerbs. Painting the entire original on the floor
    # duplicates the four posts and gives them long diagonal ghosts on rotation.
    m.deck((4,11,154,46),2)
    for rail,y,top,bot in ((1,-46,8.2,13.4),(2,-7.7,43,48.15)):
        m.rail=rail
        m.block(13.5,top,145,bot,y,2.5,side=(24,top,34,bot))
        for x in (3,138):
            post_bottom=m.h+y+3
            m.block(x,post_bottom-13.5,x+16,post_bottom,y+3,4.2,side=(x+2,bot-2,x+12,bot+3),
                    cap=(x+2,top-5,x+14,top-2))
    m.rail=0


def barley(m):
    rng=np.random.default_rng(81)
    cx,cy=32.5,-14
    # Wicker tray. The braided band runs around the whole basket.
    for za,zb,ra,rb,uv in ((.35,4.1,10.25,10.8,(23,28,39,32)),(4.1,6,10.85,11.25,(22,25,41,28))):
        for i in range(24):
            t=i*math.tau/24;s=(i+1)*math.tau/24
            def ring(a,r,z):return (cx+r*math.cos(a),cy+.93*r*math.sin(a),z)
            offset=(i*3)%13
            l,y,r,b=uv
            face(m,[ring(t,ra,za),ring(s,ra,za),ring(s,rb,zb),ring(t,rb,zb)],uv=patch((l+offset,b,l+offset+3,y)))
            if zb==6:face(m,[(cx,cy,5.9),ring(t,rb,zb),ring(s,rb,zb)],color=ink(m,(29,22)))
    stem_colors=[(27,12),(33,11),(36,9),(40,13),(24,16),(31,8)]
    for i in range(44):
        t=(i*.61803398875%1)*math.tau
        radius=math.sqrt(rng.random());ex,ey=math.cos(t)*radius,math.sin(t)*radius
        base=np.array([cx+8.1*ex,cy+7.9*ey,4.8])
        tip=np.array([cx+13.2*ex,cy+12.*ey,12.5+9*rng.random()+2*(1-radius)])
        middle=base*.35+tip*.65
        stalk=ink(m,stem_colors[i%6])
        # Two perpendicular narrow faces keep a stalk legible at all bearings.
        for u in ((.42,0,0),(0,.42,0)):
            u=np.asarray(u)
            face(m,[base-u,middle-u,middle+u,base+u],color=stalk,tone=.86)
            face(m,[middle-u,tip, middle+u],color=stalk)
        c=ink(m,((25,12),(35,8),(37,14),(28,9))[i%4])
        for k in range(3):
            center=tip+(base-tip)*(.045+.065*k)
            sign=-1 if k%2 else 1
            off=np.array([1.25*sign*math.cos(t),1.25*sign*math.sin(t),1.15])
            face(m,[center+np.array([0,0,-1.]),center+off,center+np.array([0,0,1.45])],color=c)


def supplies(m):
    rounded(m,30.5,-11.5,4.8,5.95,5.4,5.45,.45)
    rounded(m,24.8,-4.7,4.6,5.95,4.3,5.75,.43)
    for x,y,r in ((31,-11.5,4.),(24.8,-4.7,3.7)):
        z=9.3
        disc(m,'z',(x,y,z),(x,y,z+1.45),r,(x,8,3,1.1),(22,9,28,11),12,r2=r*.88)
    # Basket rim, dark inside, and a curved wicker loop fitted to its rim.
    x,y=12.1,-5.9
    disc(m,'z',(x,y,1.5),(x,y,9.3),5.1,(11.9,8.3,3.8,1.4),(8,17,15,11),16,r2=5.8)
    a=np.array([x-5.1,y,9.])
    for i in range(1,13):
        t=math.pi*i/12;b=np.array([x-5.1*math.cos(t),y+.5*math.sin(t),9.+6.9*math.sin(t)])
        timber(m,a,b,1.28,1.22,(7,8,10,5));a=b


def rowboat(m):
    # The gunwales have depth. Seat and oar retain their original diagonal
    # orientation on the water instead of being successive copies of the hull.
    rim=[(18.7,13.4),(20.3,10.1),(25,7.55),(31,9.2),(38.5,13.5),(43.3,19.8),
         (44.1,23.9),(41.8,28.8),(37.5,29.3),(29.1,25.3),(23.3,20.6)]
    cx,cr=31.5,18.9
    def pt(p,scale,z):
        x,r=p;return (cx+(x-cx)*scale,cr+(r-cr)*scale-m.h+3.25,z)
    for i,a in enumerate(rim):
        b=rim[(i+1)%len(rim)]
        edge=[pt(a,.78,.15),pt(b,.78,.15),pt(b,1.,3.25),pt(a,1.,3.25)]
        face(m,edge,uv=patch((29,23,34,26)),tone=.94 if i%4 else .88)
        face(m,[pt(a,1,3.25),pt(b,1,3.25),pt(b,.88,3.05),pt(a,.88,3.05)],color=ink(m,(29,10)))
        face(m,[pt(a,.88,3.05),pt(b,.88,3.05),pt(b,.73,.75),pt(a,.73,.75)],color=ink(m,(29,12)))
        face(m,[pt((cx,cr),1,.7),pt(a,.73,.75),pt(b,.73,.75)],color=ink(m,(30,24)))
    for x1,x2,row in ((21.5,38.,14.7),(28.,42.9,22.2)):
        timber(m,(x1,row-m.h+3,2.7),(x2,row-m.h+3,2.7),2.25,.85,(23,14,26,15.5))
    timber(m,(21,12-m.h+4.5,4.5),(43.3,27.8-m.h+4.5,4.5),1.4,.8,(23,14,25,16))


def lamp(m):
    timber(m,(13.85,-6.1,.4),(13.85,-6.1,39.55),1.75,1.7,(13,40,15,7))
    timber(m,(13.8,-6.1,38.3),(23.8,-10.2,38.3),1.85,1.8,(14,5,23,7))
    timber(m,(15.1,-6.1,31.1),(21.15,-9.2,37.7),1.12,1.12,(16,12,20,9))
    x,y=22.7,-9.75
    timber(m,(x,y,37.6),(x,y,26.6),.8,.8,(22,7,23,12))
    # Glazing on all four faces has a separate emission classification.
    for za,zb,half,sample,tag in ((20.35,21.2,2.4,(20,19),0),(21.2,25.2,2.05,(22,17),3),(25.2,26.6,2.5,(20,14),0)):
        m.rail=tag
        for i in range(4):
            a=i*math.pi/2+math.pi/4;b=a+math.pi/2
            def f(t,z):return (x+half*1.414*math.cos(t),y+half*1.414*math.sin(t),z)
            face(m,[f(a,za),f(b,za),f(b,zb),f(a,zb)],color=ink(m,sample),tone=1. if math.sin((a+b)/2)>=0 else .96)
            if not tag:face(m,[(x,y,zb+.12),f(a,zb),f(b,zb)],color=ink(m,sample))
    m.rail=0
    for xx in (-2.05,2.05):
        for yy in (-2.05,2.05):
            timber(m,(x+xx,y+yy,21),(x+xx,y+yy,25.5),.65,.65,(20,15,21,19))


def stone(m):
    # A stepped stone slab with a weathered, undecorated reverse; the cross is
    # cut on the face nearest the original viewpoint.
    m.block(23,29.3,41,32.6,-7,6,side=(24,30,30,32),cap=(24,29.5,40,31))
    profile=[(26,29.8),(26,16),(27.5,13.4),(30,11.5),(32.5,10.9),
             (35.5,12),(37.55,14.2),(38.15,16.6),(38.15,29.8)]
    def pt(v,y):return (v[0],y,m.h-7-v[1])
    front=[pt(v,-7.) for v in profile];back=[pt(v,-11.2) for v in profile]
    face(m,back,color=ink(m,(36,24)),tone=.94)
    for i,a in enumerate(front):
        j=(i+1)%len(front)
        face(m,[a,front[j],back[j],back[i]],color=ink(m,(34,14)),tone=1.08 if i<4 else .89)
    face(m,front,uv=profile)


def fallen(m):
    def ring(x,y,z,ry,rz,t):
        return (x-2.7*math.cos(t),y+ry*math.cos(t),z+rz*math.sin(t))
    for i in range(26):
        a=i*math.tau/26;b=(i+1)*math.tau/26
        def end(t,f=1):return ring(53,-9.3,7.2,7.8*f,7.8*f,t)
        def back(t,f=1):return ring(12,-13,5.7,5.8*f,5.45*f,t)
        bark=[back(a),end(a),end(b),back(b)]
        coords=[(x,m.h+center+abs(y-center)-z) for (x,y,z),center in zip(bark,(-13,-9.3,-9.3,-13))]
        face(m,bark,uv=coords)
        for section in (end,back):
            lip=[section(a),section(b),section(b,.63),section(a,.63)]
            face(m,lip,uv=patch((49,11,54,14)),tone=.92+.08*math.sin(a))
            hole=section(0,0)
            face(m,[section(a,.63),section(b,.63),hole],color=ink(m,(55,17)),tone=.84)
    for base,tip in (((20,-13,9),(13,-15,11.6)),((33,-12.5,10.4),(29.5,-13.6,17.6))):
        timber(m,base,tip,3.15,3.25,(29,9,31,4))
    m.deck((5,26,24,31.5),.15)
    m.deck((23,25,35,31),.65)


def boulder(m):
    rounded(m,27.0,-13.3,7.4,15.4,14.45,9.1,.82)
    rounded(m,16.,-5.7,4.05,6.55,5.1,3.5,.82)
    rounded(m,39.3,-7.4,4.0,7.05,5.1,4.35,.82)
    for box in ((5,18,11,25),(43,14,49,24),(14,28,37,32)):m.deck(box,.15)


def draw_prop(m,name):
    artists={'Cart':cart,'Boulder':boulder,'Fence':fence,'Sawhorse':sawhorse,
             'Woodpile':woodpile,'Supplies':supplies,'LampPost':lamp,'Well':well,
             'Footbridge':bridge,'RepairBridge':bridge,'GraveMarker':stone,
             'FallenTrunk':fallen,'BarleySheaf':barley,'Rowboat':rowboat}
    artists[name](m)
