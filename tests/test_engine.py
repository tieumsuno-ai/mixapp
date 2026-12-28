"""Scénario complet sur une fausse bibliothèque : analyse, doublons, copie, rangement sur place, annulation."""
import base64, hashlib, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
W = Path(tempfile.mkdtemp()); os.environ["MIXRANGER_DATA"] = str(W / "data"); os.environ["XDG_DATA_HOME"] = str(W / "xdg")
(W / "xdg").mkdir()
from mutagen.id3 import ID3, GEOB, TIT2, TPE1, TCON, TDRC, ID3NoHeaderError
from mixranger import scan, dupes, plan, audio, classify, ideas
src = Path(sys.argv[1]); R = W / "Musique"
def ff(*a): subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *map(str, a)], check=True)
def tag(p, **k):
    try: t = ID3(p)
    except ID3NoHeaderError: t = ID3()
    for c, n in ((TIT2, "t"), (TPE1, "a"), (TCON, "g"), (TDRC, "y")):
        if n in k: t.setall(c.__name__, [c(encoding=3, text=k[n])])
    if k.get("cues"):
        t.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2",
                   data=b"\x01\x01" + base64.b64encode(b"\x01\x01" + b"CUE\0\0\0\0\x0d" + b"\0" * 13 + b"CUE\0\0\0\0\x0d" + b"\0" * 13).rstrip(b"=") + b"\0" * 40))
    t.save(p)
fs = sorted(src.rglob("*.mp3"))
for d in ("House", "Latino", "Annees-80", "02_Ma playlist", "Vide"): (R / d).mkdir(parents=True)
wav = W / "a.wav"
def make(i, dst, kb=320, via=None):
    ff("-i", fs[i], "-ac", "2", "-af", "aecho=0.8:0.5:11|17:0.3|0.2,extrastereo=1.0,haas", wav)
    if via: ff("-i", wav, "-b:a", f"{via}k", W / "v.mp3"); ff("-i", W / "v.mp3", wav)
    ff("-i", wav, "-map_metadata", "-1", "-b:a", f"{kb}k", dst)
names = [f.stem for f in fs]
A = R / "House/01_Artiste_Un_-_Boucle_(Extended_Mix).mp3"; make(0, A)
B = R / "House/Artiste Un - Boucle (Extended Mix) (1).mp3"; make(0, B, 320, 128)                 # faux 320
C = R / "Latino/02 Danza.mp3"; make(1, C, 192); tag(C, t="Danza", a="Kiko", g="Reggaeton", y="2010")
D = R / "02_Ma playlist/05_Kiko - Danza.mp3"; make(1, D, 320); tag(D, t="DANZA KUDURO", a="KIKO")  # autre nom
E = R / "Annees-80/Toto - Africa.mp3"; make(2, E); tag(E, t="Africa", a="Toto", g="Rock", y="1982")
F = R / "House/toto africa copie.mp3"; shutil.copy(E, F); tag(F, t="Africa", a="Toto", g="Rock", y="1982", cues=1)
G = R / "House/www.site.com - Titre.mp3"; make(3, G); tag(G, t="Autre chose", a="Kerri")
H = R / "House/cassé.mp3"; H.write_bytes(os.urandom(4000))
make(4, R / "House/B - X.mp3"); tag(R / "House/B - X.mp3", a="A", t="X")       # échange de noms
make(5, R / "House/A - X.mp3"); tag(R / "House/A - X.mp3", a="B", t="X")
make(6, R / "Latino/toto - africa (radio edit).mp3")
(R / "Latino/pochette.jpg").write_bytes(b"x"); (R / "_Serato_").mkdir(); (R / "_Serato_/n.mp3").write_bytes(b"n")
snap = lambda d: {str(p.relative_to(d)): hashlib.md5(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*")) if p.is_file()}
s0 = snap(R)
c = scan.Cache(); T = []
for p in scan.find(str(R)):
    t = scan.read(p, str(R))
    if not t["error"]:
        t0 = time.time(); r = audio.analyze(p); t.update(r); c.put(t, r); assert c.get(t)["bpm"] == r["bpm"]; dt = time.time() - t0
    T.append(t)
print("analyse dernier morceau : %.1f s" % dt)
for t in T: print(f"{t['folder']:15}{os.path.basename(t['path'])[:42]:44}{t['new_artist'][:12]:13}{t['new_title'][:28]:30}{t['kbps']:4} {str(t['cutoff'])[:6]:7}{dupes.quality(t):4} {t['bpm']} {t['camelot']} cues{t['cues']}")
by = {Path(t["path"]).name: t for t in T}
assert len(T) == 11 and by["cassé.mp3"]["error"]
assert dupes.fake(by[B.name]) and not dupes.fake(by[A.name])
g = dupes.find(T)
for d in g: print(d["label"], "|", d["reason"], "|", [Path(r["path"]).name for r in d["rows"]])
S = {frozenset(Path(r["path"]).name for r in d["rows"]): d for d in g}
assert set(S) == {frozenset((A.name, B.name)), frozenset((C.name, D.name)), frozenset((E.name, F.name))}
assert S[frozenset((A.name, B.name))]["rows"][0]["path"] == str(A)
assert S[frozenset((E.name, F.name))]["rows"][0]["path"] == str(F)          # garde les cues
assert S[frozenset((C.name, D.name))]["sure"] is False
assert not dupes.find(T, same_folder=True)[1:]
win = {r["path"]: d["rows"][0]["path"] for d in g for r in d["rows"][1:]}; rem = set(win)
classify.inherit(g); print([i["title"] for i in ideas.build(T, rem)])
for s in classify.SCHEMES: ops = plan.build(T, rem, s); print(s, sorted({o["dir"] for o in ops}))
ops = plan.build(T, rem, "style")
dest = plan.free_dest(str(W)); n, err = plan.apply_copy(ops, dest, tracks=T, winners=win)
print("copie", n, err); assert snap(R) == s0, "originaux touchés"; assert n == 8
for p in sorted(Path(dest).rglob("*")): print("   ", p.relative_to(dest))
k = next(Path(dest).rglob("Toto - Africa.mp3")); assert scan.serato_cues(ID3(k)) == 2; assert str(ID3(k)["TBPM"])
ids = {scan.audio_id(o["tr"]["path"], True) for o in ops}; assert ids == {scan.audio_id(str(p), True) for p in Path(dest).rglob("*.mp3")}
for sch in ("style", "mine", "bpm"):
    ops = plan.build(T, rem, sch); n, err = plan.apply_inplace(ops, sorted(rem), str(R), tracks=T, winners=win)
    print("sur place", sch, n, err); assert n == 8 and not err; assert len(list(R.rglob("*.mp3"))) == 9
    assert (R / "_Serato_/n.mp3").exists() and len(list(R.rglob("pochette.jpg"))) == 1
    ok, err = plan.undo(plan.last_journal()); s1 = snap(R); print("annulé", ok, err)
    assert not err and set(s1) == set(s0), set(s1) ^ set(s0)
    assert {p for p in s0 if s0[p] != s1[p] and scan.audio_id(str(R / p), True) is None} == set()
    t2 = {t["path"]: t for t in (scan.read(p, str(R)) for p in scan.find(str(R)))}
    for t in T: assert all(t2[t["path"]][f] == t[f] for f in ("artist", "title", "audio_id", "cues", "tag_key", "tag_bpm")), t["path"]
    assert plan.last_journal() is None
print("TOUT EST BON"); shutil.rmtree(W)
