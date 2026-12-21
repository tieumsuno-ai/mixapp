"""Illustrations à facettes (sans visage) de « La star du jour »."""
import math,random,numpy as np
from scipy.spatial import Delaunay
from shapely.geometry import Polygon,Point
from playwright.sync_api import sync_playwright
from PIL import Image
R=random.Random(7)
def P(pts,c): return '<path d="M'+'L'.join(f'{x:.1f} {y:.1f}' for x,y in pts)+f'Z" fill="{c}" stroke="{c}" stroke-width=".8"/>'
def cercle(cx,cy,r,n=28): return [(cx+r*math.cos(2*math.pi*i/n),cy+r*math.sin(2*math.pi*i/n)) for i in range(n)]
def fac(pts,pal,pas=46,bruit=.16,L=(-.6,-.8),rond=False):
    """remplit une silhouette de triangles, ombrés du clair (haut gauche) au sombre"""
    poly=Polygon(pts).buffer(0); x0,y0,x1,y1=poly.bounds; V=[]
    c=list(poly.exterior.coords)[:-1]
    for i,a in enumerate(c):
        b=c[(i+1)%len(c)]; d=math.dist(a,b); n=max(1,round(d/pas))
        V+=[(a[0]+(b[0]-a[0])*k/n,a[1]+(b[1]-a[1])*k/n) for k in range(n)]
    dedans=poly.buffer(-pas*.42); y=y0
    while y<y1:
        x=x0
        while x<x1:
            q=(x+R.uniform(-.38,.38)*pas,y+R.uniform(-.38,.38)*pas)
            if dedans.contains(Point(q)): V.append(q)
            x+=pas
        y+=pas*.87
    s=P(pts,pal[len(pal)//2]); mx,my=(x0+x1)/2,(y0+y1)/2; w=max(x1-x0,y1-y0)/2
    for t in Delaunay(np.array(V)).simplices:
        T=[V[i] for i in t]; g=(sum(p[0] for p in T)/3,sum(p[1] for p in T)/3)
        if not poly.contains(Point(g)): continue
        u,v=(g[0]-mx)/w,(g[1]-my)/w; l=u*L[0]+v*L[1]
        if rond: l=l*.9+math.sqrt(max(0,1-u*u-v*v))*.45-.25
        k=.5+l*.55+R.uniform(-bruit,bruit)
        s+=P(T,pal[max(0,min(len(pal)-1,int(k*len(pal))))])
    return s
def fond(c,v=0):
    F=[[((0,0),(240,0),(200,260),(0,110)),((240,0),(440,0),(440,130),(300,220),(200,260)),((0,110),(130,300),(0,470)),((440,130),(440,360),(300,220)),((0,640),(230,540),(270,768),(0,768)),((230,540),(440,620),(440,768),(270,768))],
       [((0,0),(170,0),(260,240),(0,330)),((170,0),(440,0),(440,90),(260,240)),((440,90),(330,300),(440,480)),((0,330),(110,470),(0,560)),((0,768),(190,560),(440,768)),((440,600),(190,560),(440,768))],
       [((0,0),(440,0),(440,60),(180,200),(0,90)),((0,90),(180,200),(0,420)),((440,60),(260,330),(440,430)),((0,520),(200,600),(120,768),(0,768)),((200,600),(440,520),(440,768),(120,768)),((180,200),(440,60),(260,330))]][v]
    return f'<rect width="440" height="768" fill="{c[0]}"/>'+''.join(P(p,k) for p,k in zip(F,c[1:]))
ROUGE=["#3d0208","#6d0410","#9c0b1a","#cc1424","#f0323a","#ff7a6b"]; OR=["#6b3d05","#a86510","#d9921c","#ffc93d","#ffe58a"]
NOIR=["#07060f","#12101f","#211d38","#363057","#574f86","#8b82bd"]; BLANC=["#8f8aa8","#b5b1c9","#d5d2e2","#edebf5","#ffffff"]
BOIS=["#5a2d12","#8a4a20","#b86c35","#dc9354"]; VIOL=["#241046","#43217d","#6b3fc0","#9b6bff","#c9b0ff","#f3ecff"]; TURQ=["#04343d","#07606b","#0e95a0","#2cc9cc","#9cf2ea"]
def guitare():
    c=[(188,480),(168,425),(132,398),(104,418),(108,478),(126,530),(106,588),(94,650),(130,712),(220,734),(312,712),(346,650),(332,590),(312,532),(326,478),(320,436),(286,426),(258,478)]
    s=fac(c,ROUGE,44)+fac([(150,540),(205,500),(262,500),(262,610),(292,650),(280,694),(236,650),(170,640)],BLANC,40,.12)
    s+=fac([(200,112),(242,112),(246,560),(196,560)],BOIS,24,.2,(-1,0))
    s+=''.join(f'<rect x="199" y="{150+i*(34-i*.9):.0f}" width="45" height="3.5" fill="#ffe9c2"/>' for i in range(14))
    s+=fac([(198,114),(244,114),(266,54),(244,14),(208,30),(196,70)],BOIS,26)
    s+=''.join(fac([(x,y),(x+20,y-4),(x+20,y+10),(x,y+10)],BLANC,14) for x,y in((176,52),(174,78),(178,104)))
    s+=''.join(fac([(188,y),(256,y),(256,y+20),(188,y+20)],NOIR,16) for y in(576,622))+fac([(186,676),(258,676),(258,692),(186,692)],OR,14)
    s+=''.join(f'<path d="M{206+i*6} 60V684" stroke="#fff" stroke-width="1.6"/>' for i in range(6))+P(cercle(304,642,13,8),"#ffc93d")+P(cercle(312,604,13,8),"#ffc93d")
    return f'<g transform="rotate(20 220 400) translate(-6 -8)">{s}</g>'
def disco():
    s='<rect x="216" y="0" width="8" height="190" fill="#fff"/>'+fac([(196,168),(244,168),(252,204),(188,204)],OR,18)
    cx,cy,r=220,385,186; pal=["#1c0b3a","#4a1c8c","#9b2fd0","#ff3d9a","#ff8a4d","#ffd34d","#fff6d6"]
    q=lambda la,lo:(cx+r*math.cos(la)*math.sin(lo),cy-r*math.sin(la))
    N=13
    for i in range(N):
        a,b=[-math.pi/2+math.pi*(i+k)/N for k in(0,1)]
        for j in range(N):
            c,d=[-math.pi/2+math.pi*(j+k)/N for k in(0,1)]
            x,y=q((a+b)/2,(c+d)/2); u,v=(x-cx)/r,(y-cy)/r
            k=.52-.36*u-.4*v+R.uniform(-.24,.24)
            s+=f'<path d="M'+'L'.join('%.1f %.1f'%q(*p) for p in((a,c),(b,c),(b,d),(a,d)))+f'Z" fill="{pal[max(0,min(6,int(k*7)))]}" stroke="#120626" stroke-width="2.5"/>'
    e=lambda x,y,z:P([(x,y-z),(x+z*.2,y-z*.2),(x+z,y),(x+z*.2,y+z*.2),(x,y+z),(x-z*.2,y+z*.2),(x-z,y),(x-z*.2,y-z*.2)],"#fff")
    return s+e(140,290,46)+e(330,250,26)+e(300,470,30)+e(70,620,24)+e(380,650,34)
def camera():
    s=''.join(fac(p,NOIR,34) for p in([(196,520),(222,520),(120,768),(84,768)],[(208,520),(232,520),(238,768),(202,768)],[(218,520),(244,520),(356,768),(320,768)]))
    for x,y,r in((138,196,92),(292,176,108)):
        s+=fac(cercle(x,y,r),NOIR,42,rond=True)
        s+=''.join(P(cercle(x+r*.58*math.cos(a),y+r*.58*math.sin(a),r*.22,10),"#ffc93d" if k%2 else "#ffe58a") for k,a in enumerate([i*2*math.pi/5-.6 for i in range(5)]))+fac(cercle(x,y,r*.16,8),BLANC,14)
    s+=fac([(96,286),(318,276),(326,508),(100,512)],TURQ,48)+fac([(126,318),(222,314),(224,390),(128,394)],NOIR,34)+P(cercle(270,348,24,9),"#ff3d4a")+P(cercle(264,341,9,6),"#ffb0a8")
    s+=fac([(126,424),(290,418),(292,436),(126,442)],OR,20)+fac([(126,456),(240,452),(240,468),(126,472)],OR,20)
    s+=fac([(322,340),(352,330),(352,458),(322,450)],NOIR,26)+fac([(352,330),(424,286),(424,502),(352,458)],NOIR,36)+fac([(400,302),(428,284),(428,504),(400,488)],["#0e95a0","#2cc9cc","#9cf2ea","#fff"],30)
    return s
def gants():
    def g():
        a=fac([(112,520),(290,520),(300,640),(104,640)],BLANC,42)+fac([(108,566),(296,566),(298,594),(106,594)],["#0a2f63","#005a96","#2a8fd6"],26)
        a+=fac([(96,300),(120,220),(180,176),(256,176),(318,220),(338,300),(326,400),(290,470),(290,526),(112,526),(112,470),(92,400)],ROUGE,50,.14)
        return a+fac([(100,330),(140,300),(186,320),(200,370),(180,440),(140,470),(104,440),(82,390)],["#6d0410","#9c0b1a","#e0202e","#ff5a55","#ffa79a"],34)
    return f'<g transform="translate(118 -30) scale(.8) rotate(14 220 400)">{g()}</g><g transform="translate(-52 118) scale(.98) rotate(-12 220 400)">{g()}</g>'
def piano():
    s=fac([(-260,440),(700,440),(700,500),(-260,500)],NOIR,60)
    for i in range(16):
        x=-260+i*60; s+=P([(x+2,500),(x+58,500),(x+58,760),(x+2,760)],"#fff")+P([(x+58,500),(x+58,760),(x+2,760)],"#d5d2e2")+P([(x+2,700),(x+58,680),(x+58,760),(x+2,760)],"#b9b4d6")
    for i in range(16):
        if i%7 in(0,1,3,4,5):
            x=-260+i*60+42; s+=P([(x,500),(x+36,500),(x+36,660),(x,660)],"#12101f")+P([(x,500),(x+11,500),(x+11,640),(x,660)],"#574f86")+P([(x+11,640),(x+36,640),(x+36,660),(x,660)],"#363057")
    n=fac([(150,96),(330,52),(330,112),(150,156)],OR,38)+fac([(150,100),(172,95),(172,336),(150,336)],OR,26)+fac([(308,58),(330,52),(330,292),(308,292)],OR,26)+fac(cercle(128,338,46,16),OR,32,rond=True)+fac(cercle(286,294,46,16),OR,32,rond=True)
    return f'<g transform="rotate(-14 220 600) translate(0 24)">{s}</g><g transform="translate(-6 6)">{n}</g>'
def micro():
    s=fac([(180,350),(260,350),(248,860),(192,860)],NOIR,44,.16,(-1,-.1))+fac([(166,318),(274,318),(264,366),(176,366)],OR,28)
    s+=fac(cercle(220,214,122),VIOL,40,rond=True)+fac([(98,204),(342,204),(342,230),(98,230)],BLANC,28)
    return f'<g transform="rotate(26 220 400) translate(-14 10)">{s}</g>'
from shapely.geometry import LineString
from shapely.ops import unary_union
def ell(cx,cy,a,b,n=26): return [(cx+a*math.cos(2*math.pi*i/n),cy+b*math.sin(2*math.pi*i/n)) for i in range(n)]
def tube(P0,R0,k=24):
    pts=[]; m=len(P0)-1
    ls=LineString(P0); L=ls.length; seg=[]
    N=60; c=[]
    for i in range(N+1):
        t=i/N; q=ls.interpolate(t*L); x=t*(len(R0)-1); j=min(int(x),len(R0)-2); c.append((q.x,q.y,R0[j]+(R0[j+1]-R0[j])*(x-j)))
    g=[]
    for a,b in zip(c,c[1:]): g.append(unary_union([Point(a[0],a[1]).buffer(a[2]),Point(b[0],b[1]).buffer(b[2])]).convex_hull)
    return list(unary_union(g).simplify(3).exterior.coords)[:-1]
def courbe(p,n=8):
    o=[]
    q=[p[0]]+p+[p[-1]]
    for i in range(1,len(q)-2):
        a,b,c,d=q[i-1:i+3]
        for k in range(n):
            t=k/n; o.append(tuple(.5*((2*b[j])+(-a[j]+c[j])*t+(2*a[j]-5*b[j]+4*c[j]-d[j])*t*t+(-a[j]+3*b[j]-3*c[j]+d[j])*t**3) for j in(0,1)))
    return o+[p[-1]]
def etoile(x,y,z,c="#fff"): return P([(x,y-z),(x+z*.2,y-z*.2),(x+z,y),(x+z*.2,y+z*.2),(x,y+z),(x-z*.2,y+z*.2),(x-z,y),(x-z*.2,y-z*.2)],c)
def sax():
    s=fac(tube([(70,212),(92,190)],[9,11]),NOIR,18)
    s+=fac(tube(courbe([(92,190),(140,150),(178,176),(190,260),(204,420),(216,560),(258,650),(318,636),(338,560),(344,450)]),[11,14,17,22,27,32,37,42,46,50]),OR,40,.15)
    s+=fac([(296,460),(392,450),(424,340),(262,350)],OR,38,.15)+fac(ell(343,344,82,20),["#3a1f02","#6b3d05","#a86510"],30)
    for x,y,r in((178,250,17),(188,312,19),(196,376,20),(203,442,21),(210,508,22)): s+=fac(cercle(x,y,r+5,10),["#6b3d05","#a86510"],20)+fac(cercle(x,y,r,10),BLANC,18)
    s+=''.join(fac([(x,y),(x+34,y-8),(x+36,y+4),(x+2,y+12)],BLANC,18) for x,y in((222,300),(232,366),(240,432)))
    return s+etoile(330,250,26)+etoile(90,480,22)+etoile(386,610,20)
def batterie():
    b='<path d="M70 250L96 720M372 236L350 720" stroke="#d5d2e2" stroke-width="8"/><path d="M90 640L40 740M350 640L404 740" stroke="#d5d2e2" stroke-width="8"/>'
    b+=fac([(118,318),(212,318),(206,410),(124,410)],ROUGE,34)+fac(ell(165,318,48,13),BLANC,24)+fac([(230,318),(324,318),(318,410),(236,410)],ROUGE,34)+fac(ell(277,318,48,13),BLANC,24)
    b+=fac(cercle(220,540,168,30),ROUGE,60)+fac(cercle(220,540,146,28),BLANC,56,rond=True)+fac(cercle(220,540,62,14),NOIR,40,rond=True)+etoile(220,540,40,"#ffc93d")
    b+=fac([(18,500),(118,500),(112,600),(24,600)],TURQ,36)+fac(ell(68,500,52,14),BLANC,24)+fac([(322,500),(424,500),(418,620),(328,620)],TURQ,36)+fac(ell(373,500,52,14),BLANC,24)
    b+='<g transform="rotate(-12 70 250)">'+fac(ell(80,250,92,17),OR,34)+'</g><g transform="rotate(12 372 236)">'+fac(ell(360,236,92,17),OR,34)+'</g>'
    b+='<g transform="rotate(28 180 180)">'+fac([(174,60),(188,60),(190,250),(172,250)],BOIS,22)+'</g><g transform="rotate(-28 270 180)">'+fac([(262,60),(276,60),(278,250),(260,250)],BOIS,22)+'</g>'
    return b
def vinyle():
    cx,cy,r=204,420,218; s=''
    pal=["#07060f","#15122a","#2a2548","#4b4378","#8b82bd"]
    for i,(a,b) in enumerate(((1,.84),(.84,.68),(.68,.52),(.52,.36))):
        n=30
        for k in range(n):
            t0,t1=2*math.pi*k/n,2*math.pi*(k+1)/n; m=(t0+t1)/2; l=.42+.5*max(0,math.cos(2*(m+.8)))**3+R.uniform(-.14,.14)
            s+=P([(cx+r*a*math.cos(t0),cy+r*a*math.sin(t0)),(cx+r*a*math.cos(t1),cy+r*a*math.sin(t1)),(cx+r*b*math.cos(t1),cy+r*b*math.sin(t1)),(cx+r*b*math.cos(t0),cy+r*b*math.sin(t0))],pal[max(0,min(4,int((l-.15)*5)))])
        s+=f'<circle cx="{cx}" cy="{cy}" r="{r*a:.0f}" fill="none" stroke="#000" stroke-width="3"/>'
    s+=fac(cercle(cx,cy,r*.36,20),["#c43a10","#ff5a2e","#ff8a4d","#ffc93d"],36)+P(cercle(cx,cy,10,8),"#fff")
    s+=fac(cercle(384,130,44,14),BLANC,30,rond=True)+fac([(374,120),(396,124),(366,420),(346,416)],BLANC,30)+fac([(346,412),(366,416),(326,500),(304,488)],BLANC,24)+fac([(296,478),(336,496),(318,540),(280,522)],ROUGE,24)
    return s
def cassette():
    s=fac([(26,250),(40,236),(400,236),(414,250),(414,500),(400,514),(40,514),(26,500)],VIOL,52)+fac([(58,262),(382,262),(382,430),(58,430)],BLANC,50)
    s+=fac([(58,262),(382,262),(382,296),(58,296)],["#ff3d9a","#ff5a6e","#ff8a4d"],36)+fac([(58,400),(382,400),(382,430),(58,430)],["#07606b","#0e95a0","#2cc9cc"],36)
    s+=fac([(112,316),(328,316),(328,384),(112,384)],NOIR,40)
    for x in(158,282): s+=P(cercle(x,350,29,14),"#fff")+''.join(P([(x+30*math.cos(a-.16),350+30*math.sin(a-.16)),(x+30*math.cos(a+.16),350+30*math.sin(a+.16)),(x+15*math.cos(a),350+15*math.sin(a))],"#211d38") for a in[i*math.pi/3 for i in range(6)])
    s+=fac([(110,514),(330,514),(312,456),(128,456)],["#241046","#43217d","#6b3fc0"],38)+''.join(P(cercle(x,492,8,8),"#fff") for x in(150,290))
    s=f'<g transform="rotate(-14 220 380)">{s}</g>'
    return f'<path d="M150 540C120 640 260 600 230 690S120 700 150 790" fill="none" stroke="#1b0b33" stroke-width="13"/>'+s+etoile(90,140,30)+etoile(350,640,28)+etoile(340,120,20)
def clap():
    s=fac([(40,330),(400,330),(400,640),(40,640)],NOIR,58)
    def bande(y0,y1):
        t=fac([(40,y0),(400,y0),(400,y1),(40,y1)],BLANC,40)
        return t+''.join(fac([(x,y0),(x+42,y0),(x+16,y1),(x-26,y1)],NOIR,34) for x in(78,164,250,336))
    s+=bande(330,392)+f'<g transform="rotate(-19 48 326)">{bande(262,324)}</g>'+P(cercle(62,326,13,8),"#ffc93d")
    s+=''.join(f'<path d="{d}" stroke="#fff" stroke-width="5"/>' for d in("M66 470H374","M66 548H374","M180 470V548","M280 470V548"))
    s+=fac([(74,420),(220,420),(220,446),(74,446)],OR,26)+fac([(84,574),(300,574),(300,602),(84,602)],TURQ,26)+P(cercle(120,510,17,9),"#ff3d4a")
    return f'<g transform="rotate(-6 220 480) translate(0 20)">{s}</g>'+etoile(80,120,30)+etoile(380,690,24)
def projecteur():
    s=P([(150,250),(440,430),(440,768),(60,768)],"#fff3b8")+P([(150,250),(300,768),(60,768)],"#ffe27a")+P([(200,280),(440,560),(440,768),(330,768)],"#ffd34d")
    s+='<path d="M196 0V96" stroke="#12101f" stroke-width="16"/>'+fac([(120,86),(272,86),(272,112),(120,112)],NOIR,26)+'<path d="M128 108V210M264 108V210" stroke="#363057" stroke-width="14"/>'
    k=fac([(96,130),(296,130),(296,270),(96,270)],NOIR,44)+fac([(96,270),(296,270),(326,330),(66,330)],["#c43a10","#ff5a2e","#ff8a4d","#ffc93d"],38)+fac(ell(196,332,131,24),["#ffe58a","#fff6d6","#fff"],36)
    k+=''.join(fac([(118,y),(274,y),(274,y+11),(118,y+11)],["#574f86","#8b82bd"],26) for y in(156,184,212))
    s+=f'<g transform="rotate(-24 196 200)">{k}</g>'
    et=lambda x,y,r:[(x+(r if i%2==0 else r*.42)*math.sin(i*math.pi/5),y-(r if i%2==0 else r*.42)*math.cos(i*math.pi/5)) for i in range(10)]
    return s+fac(et(260,620,92),OR,34)
def chapeau():
    s=P(cercle(300,210,118,26),"#fff3b8")+P(cercle(300,210,86,22),"#ffe27a")
    s+=fac([(0,560),(90,470),(170,520),(260,430),(360,520),(440,480),(440,768),(0,768)],["#5c1a0a","#8a2c10","#b8441a","#e06a2a"],70)
    s+=fac([(52,470),(84,470),(84,700),(52,700)],["#0c3d34","#14604f","#1fa58a"],26)+fac([(84,590),(116,590),(116,530),(136,530),(136,614),(84,614)],["#0c3d34","#14604f","#1fa58a"],24)+fac([(52,560),(28,560),(28,510),(12,510),(12,582),(52,582)],["#0c3d34","#14604f","#1fa58a"],24)
    h=fac([(6,420),(60,398),(130,430),(226,446),(320,430),(388,396),(436,420),(400,474),(300,512),(226,520),(140,512),(44,474)],BOIS,48)
    h+=fac([(116,438),(136,300),(170,262),(222,284),(276,260),(312,300),(334,436),(226,456)],BOIS,46)+fac([(119,412),(226,430),(330,410),(334,436),(226,456),(116,438)],NOIR,32)+fac([(206,420),(246,420),(250,458),(202,458)],OR,20)+P([(170,262),(222,284),(276,260),(226,330)],"#5a2d12")
    return s+f'<g transform="rotate(-9 220 420) translate(0 56)">{h}</g>'
def fusee():
    s=''.join(P(cercle(x,y,r,6),"#fff") for x,y,r in((60,90,5),(140,200,4),(400,330,5),(50,420,5),(380,560,4),(330,60,4),(90,620,5)))
    s+=fac(cercle(360,150,74,22),VIOL,36,rond=True)+'<g transform="rotate(-18 360 150)">'+P([(252,146),(468,146),(456,160),(264,160)],"#ffc93d")+'</g>'
    r=fac([(176,560),(264,560),(250,650),(220,760),(190,650)],["#ff3d1f","#ff7a2e","#ffc93d","#fff3b8"],30)
    r+=fac([(150,400),(96,500),(92,590),(160,540)],ROUGE,36)+fac([(290,400),(344,500),(348,590),(280,540)],ROUGE,36)
    r+=fac([(220,90),(262,160),(288,260),(294,380),(276,560),(164,560),(146,380),(152,260),(178,160)],BLANC,46,.12)+fac([(220,90),(262,160),(274,206),(166,206),(178,160)],ROUGE,32)
    r+=fac(cercle(220,300,44,16),NOIR,26)+fac(cercle(220,300,32,14),TURQ,24,rond=True)+fac([(206,440),(234,440),(238,600),(202,600)],ROUGE,28)+fac([(158,520),(282,520),(276,560),(164,560)],NOIR,28)
    return s+f'<g transform="rotate(24 220 400)">{r}</g>'
def voiture():
    s=P([(0,470),(440,470),(440,768),(0,768)],"#1b1830")+P([(180,470),(260,470),(520,768),(-80,768)],"#363057")+''.join(P(p,"#fff") for p in([(217,480),(223,480),(225,510),(215,510)],[(212,700),(228,700),(234,768),(206,768)]))
    s+=P(cercle(220,380,150,26),"#ffe27a")+P([(0,470),(440,470),(440,540),(0,540)],"#1b1830")
    s+=fac([(64,600),(128,600),(128,690),(72,690)],NOIR,30)+fac([(312,600),(376,600),(368,690),(312,690)],NOIR,30)
    s+=fac([(118,430),(322,430),(364,522),(76,522)],ROUGE,40)+fac([(130,442),(310,442),(342,520),(98,520)],TURQ,38)+P([(150,442),(196,442),(150,520),(104,520)],"#d9fbf8")
    s+=fac([(76,518),(364,518),(410,566),(416,632),(24,632),(30,566)],ROUGE,50)+fac([(24,632),(416,632),(404,668),(36,668)],NOIR,34)
    s+=fac([(132,586),(308,586),(296,626),(144,626)],NOIR,28)+''.join(P(cercle(x,596,26,12),"#fff")+P(cercle(x,596,17,10),"#ffe27a") for x in(82,358))
    s+=P([(204,520),(216,520),(212,586),(196,586)],"#fff")+P([(224,520),(236,520),(244,586),(228,586)],"#fff")+fac([(30,500),(70,492),(80,516),(38,524)],ROUGE,24)+fac([(410,500),(370,492),(360,516),(402,524)],ROUGE,24)
    return f'<g transform="translate(0 6)">{s}</g>'
def masque():
    def m(pal,joie):
        t=fac([(60,150),(130,128),(220,122),(310,128),(380,150),(384,280),(350,390),(290,470),(220,500),(150,470),(90,390),(56,280)],pal,50,.13)
        o="#12101f"
        t+=P([(104,250),(136,216),(176,220),(196,252),(152,244)] if joie else [(104,232),(152,250),(196,232),(180,268),(132,272)],o)+P([(336,250),(304,216),(264,220),(244,252),(288,244)] if joie else [(336,232),(288,250),(244,232),(260,268),(308,272)],o)
        t+=P([(118,330),(170,356),(270,356),(322,330),(290,410),(220,436),(150,410)] if joie else [(126,420),(160,360),(220,342),(280,360),(314,420),(262,392),(178,392)],o)
        if joie: t+=P([(136,342),(170,356),(270,356),(304,342),(286,370),(154,370)],"#fff")
        return t
    s='<path d="M110 560C60 640 130 680 90 768" stroke="#ff3d4a" stroke-width="16" fill="none"/>'
    s+=f'<g transform="translate(150 20) scale(.72) rotate(14 220 300)">{m(["#241046","#43217d","#6b3fc0","#9b6bff"],0)}</g>'
    return s+f'<g transform="translate(-28 240) scale(.86) rotate(-12 220 300)">{m(OR,1)}</g>'
ILL=dict(gants=gants,disco=disco,guitare=guitare,camera=camera,piano=piano,micro=micro,sax=sax,batterie=batterie,vinyle=vinyle,cassette=cassette,clap=clap,projecteur=projecteur,chapeau=chapeau,fusee=fusee,voiture=voiture,masque=masque)
PALS=[["#005a96","#b31b48","#ff1510","#fff","#fff","#7d0d08","#0a2f63"],["#2a0f57","#ff3d9a","#6b1fb0","#ff8a4d","#14062e","#a11f86","#3d1480"],["#0e95a0","#ffc93d","#ff8a3d","#fff","#07606b","#0b3f63","#12264d"],["#ff7a2e","#ffc93d","#ff4a2e","#fff","#ffe9b8","#a3260f","#c93a12"],["#a3123f","#ff5a6e","#d92652","#fff","#7a0b3a","#3d0626","#5c0a33"],["#ffb01f","#ff5a2e","#ffd65c","#fff","#ff8a1f","#c43a10","#8a1f0c"],["#1d3fbf","#22b8e6","#6fd8f5","#fff","#142a80","#0c1a55","#2a55e0"],["#1fa58a","#b6e84a","#2cc4a4","#fff","#0c6e5c","#07443a","#14806c"]]
def image(ill,pal,var): return f'<svg xmlns="http://www.w3.org/2000/svg" width="440" height="768" viewBox="0 0 440 768">{fond(PALS[pal],var)}{ILL[ill]()}</svg>'
