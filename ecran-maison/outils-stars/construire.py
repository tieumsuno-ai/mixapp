"""Lit stars.txt, dessine les images manquantes dans ../stars et met à jour STARS dans ../index.html."""
import json,os,io
import re,unicodedata
from illustrations import *
ICI=os.path.dirname(os.path.abspath(__file__)); ECRAN=os.path.dirname(ICI)
def slug(n): return re.sub("[^a-z0-9]+","-",unicodedata.normalize("NFD",n.lower()).encode("ascii","ignore").decode()).strip("-")
L=[l.split("|") for l in open(ICI+"/stars.txt",encoding="utf-8").read().strip().split("\n")]
assert all(len(l)==5 for l in L) and len({slug(l[0]) for l in L})==len(L), "ligne mal formée ou nom en double"
assert all(a[1]!=b[1] for a,b in zip(L,L[1:]+L[:1])),[ (a[0],b[0]) for a,b in zip(L,L[1:]+L[:1]) if a[1]==b[1]]
D=ECRAN+"/stars"; os.makedirs(D,exist_ok=True)
PREF=dict(gants=[0,6],disco=[1,4,5],guitare=[2,1,5,6,7,4],camera=[3,6],piano=[4,6,5,7],micro=[5,2,6,3,7,0],sax=[6,4,1],batterie=[2,5,1],vinyle=[7,3,1,5],cassette=[5,2,6,7,3],clap=[4,2,3],projecteur=[6,1,4],chapeau=[3,2,1],fusee=[1,6,4,2],voiture=[2,1,6],masque=[7,0,6,2,3])
n={}; tot=0; J=[]
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={"width":440,"height":768},device_scale_factor=2)
    for i,(nom,ill,role,dates,ph) in enumerate(L):
        k=n.get(ill,0); n[ill]=k+1; R.seed(i+100)
        f=f"{D}/{slug(nom)}.png"
        if not os.path.exists(f):   # une image déjà faite n'est jamais refaite
          pg.set_content('<body style="margin:0">'+image(ill,PREF[ill][k%len(PREF[ill])],k%3 if ill!="chapeau" else (2,0,2)[k%3]))
          im=Image.open(io.BytesIO(pg.screenshot())).convert("RGB").quantize(96,dither=0); im.save(f); tot+=os.path.getsize(f)
        J.append(dict(image=f"stars/{slug(nom)}.png",nom=nom,role=role,dates=dates,phrase=ph.replace(" »","\u00a0»").replace("« ","«\u00a0").replace(" :","\u00a0:").replace(" !","\u00a0!")))
print(n,tot//1024,"Ko")
q=lambda v: json.dumps(v,ensure_ascii=False)
js="var STARS = [\n"+",\n".join("  { "+", ".join(f"{k}: {q(v)}" for k,v in d.items())+" }" for d in J)+"\n];\n"
p=ECRAN+"/index.html"; s=open(p,encoding="utf-8").read()
a=s.index("var STARS = ["); s=s[:a]+js+s[s.index("];\n",a)+3:]
open(p,"w",encoding="utf-8").write(s)
