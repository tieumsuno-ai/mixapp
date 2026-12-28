"""Version 1.1 : tags d'année, contrôle (catalogues et IA simulés), listes clients, crate, assistant de téléchargement."""
import json, os, shutil, struct, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
W = Path(tempfile.mkdtemp()); os.environ["MIXRANGER_DATA"] = str(W / "d"); os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from mutagen.id3 import ID3, TDRC, TIT2, TPE1, TYER, TCON
from mixranger import classify, control, lists, online, plan, scan
def mp3(p, v=3, sec=30, f=440, **k):
    p.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=f={f}:d={sec}", "-b:a", "192k", "-map_metadata", "-1", "-write_id3v2", "0", str(p)], check=True)
    t = ID3()
    for c, n in ((TPE1, "a"), (TIT2, "t"), (TCON, "g"), (TYER if v == 3 else TDRC, "y")):
        if k.get(n): t.add(c(encoding=1, text=k[n]))
    t.save(p, v2_version=v); return p
raw = lambda p: ID3(p, translate=False)
# 1. l'année reste au bon endroit
R = W / "zik"; A = mp3(R / "Compil/Gala - Freed From Desire.mp3", a="GALA", t="Freed From Desire", g="Pop", y="2011")
t = scan.read(str(A), str(R)); t["new_title"] = "Freed from Desire"; old = plan.write_tags(str(A), t); assert str(raw(A)["TYER"]) == "2011" and "TDRC" not in raw(A)
scan.apply_fix(t, dict(year=1996, style="Italo & Eurodance")); old2 = plan.write_tags(str(A), t)
assert str(raw(A)["TYER"]) == "1996" and str(raw(A)["TCON"]) == "Italo & Eurodance"; plan.restore_tags(str(A), old2); plan.restore_tags(str(A), old)
assert str(raw(A)["TYER"]) == "2011" and str(raw(A)["TCON"]) == "Pop" and str(raw(A)["TIT2"]) == "Freed From Desire"
x = ID3(A); x.save(A, v2_version=3); assert "TDRC" in raw(A)              # fichier abîmé par la 1.0.1
o = plan.write_tags(str(A), scan.read(str(A), str(R))); assert str(raw(A)["TYER"]) == "2011" and "TDRC" not in raw(A)
B = mp3(R / "v4.mp3", v=4, a="X", t="Y", y="1999"); t = scan.read(str(B), str(R)); scan.apply_fix(t, dict(year=1982)); plan.write_tags(str(B), t); assert str(raw(B)["TDRC"]) == "1982" and raw(B).version[1] == 4
print("année dans les tags : ok")
# 2. catalogues
F = dict(src="x", genre=None)
assert online.original_year([dict(year=1966), dict(year=1982), dict(year=1983), dict(year=2008)]) == (1982, True)
assert online.original_year([dict(year=2011)]) == (2011, False) and online.artist_ok("Bruno Mars", "Mark Ronson feat. Bruno Mars") and not online.artist_ok("Gala", "Garou")
assert online.title_ok("Uptown Funk (Extended Mix)", "Uptown Funk (feat. Bruno Mars)") and not online.title_ok("Africa", "Afrika Bambaataa")
def tr(a, t, y=None, g="", f="", **k): return dict(dict(path=f"/m/{a}{t}{f}.mp3", stem=f"{a} - {t}", ext=".mp3", folder=f, artist=a, title=t, album="", genre=g, year=y, new_artist=a, new_title=t, duration=200, bpm=120, kbps=320, cues=0, error=None, audio_id=a + t + f, num=None, camelot=None, cutoff=None, env=None, size=9, loud=None, silence_start=0), **k)
net = dict(rows=[dict(src="Deezer", artist="Gala", title="Freed from Desire", year=1996, genre="Dance"), dict(src="MusicBrainz", artist="Gala", title="Freed from Desire", year=1996, genre=None)], year=1996, year_sure=True, genre="Dance", full=True)
P = {p["field"]: p for p in control.proposals(tr("Gala", "Freed From Desire", 2011, "Pop"), net, None)}
assert P["year"]["new"] == 1996 and P["year"]["on"] and P["style"]["new"] == "EDM & Dance" and not P["style"]["on"] and "title" not in P, P
n0 = []; keep = online._get
def broke(url, host, raw, tries): n0.append(host); raise online.Offline("x")
online._get = broke
for _ in range(6):
    try: online.get("https://exemple.test/x")
    except online.Offline: pass
online._get = keep; assert len(n0) == 3, n0
# 3. contrôle complet, sans rien de payant
class J:
    stop = False
    class tick: emit = staticmethod(lambda *a: None)
C = scan.Cache(); T = [tr("Gala", "Freed From Desire", 2011, "Pop"), tr("Zz", "Inconnu", 2000)]; calls = []
online.lookup = lambda a, t: calls.append(t) or (net if a == "Gala" else dict(rows=[], year=None, year_sure=False, genre=None, full=True))
rows, notes = control.run(J(), C, T); assert not notes and {(p["field"], p["new"], p["on"]) for p in rows} == {("year", 1996, True), ("style", "EDM & Dance", False)}, rows
control.run(J(), C, T); assert len(calls) == 2, "déjà vérifié : pas de nouvelle demande"
assert control.export(W / "e.csv", T, C) == 2; s = (W / "e.csv").read_text("utf-8-sig"); assert "Gala - Freed from Desire (1996, Dance)" in s
(W / "f.csv").write_text(s.replace(";Gala;Freed From Desire;2011;Pop", ";Gala;Freed From Desire;1996;Disco & Funk"), "utf-8")
assert {(p["field"], p["new"], p["on"]) for p in control.import_csv(W / "f.csv", T)} == {("year", 1996, True), ("style", "Disco & Funk", True)}
src = "".join(p.read_text("utf-8") for p in Path(control.__file__).parent.glob("*.py")); assert "anthropic" not in src and "keyring" not in src; print("contrôle : ok")
# 3 bis. fichiers verrouillés, fin de fichier abîmée, anciens dossiers regroupés
from mixranger import audio
for n, _ in classify.FAMILIES: assert classify.family(n) == n, (n, classify.family(n))
assert classify.family("Bretagne_Tri_Yann") == "Celtique & Bretagne" and classify.family("Hip Hop USA") == "Rap & Hip-Hop" and classify.family("Jazz Manouche") == "Jazz & Lounge"
fo = lambda s="style_dec", **k: classify.folder(tr("X", "Y", **{"y": None, **k}), s)
assert fo(f="Rétro/Musette & Bal", g="Rap") == "Rétro/Musette & Bal" and fo(f="Pop/Années 80", g="Rap", y=1984) == "Pop/Années 80" and fo(g="Disco", duration=4000) == classify.MIXES
assert fo(g="Jazz", duration=4000) == "Jazz & Lounge" and fo(g="Pop", duration=1.2) == classify.TINY and fo(g="Chanson", y=1951) == "Rétro/Années 50" and fo(g="Chanson", y=1975) == "Variété française/Années 70", fo(g="Chanson", y=1951)
R2 = W / "vrac"; P1 = mp3(R2 / "Hip Hop USA/01 - A - B.mp3", a="A", t="B", g="Hip-Hop", y="2003"); P2 = mp3(R2 / "80's/CD 1/C - D.mp3", f=300, a="C", t="D", g="Disco", y="1981")
(R2 / "Hip Hop USA/Folder.jpg").write_bytes(b"x"); (R2 / "80's/CD 1/lisez.nfo").write_bytes(b"x"); (R2 / "Vieux").mkdir(); (R2 / "Vieux/note.txt").write_text("x")
with open(P2, "ab") as h: h.write(b"\x20\x20\x20\x20" * 3000 + bytes(4000))
assert audio.analyze(str(P2), 30)["bpm"], "fin abîmée"
if hasattr(os, "chflags"): os.chflags(P1, 2); print("verrou posé")
T2 = [scan.read(p, str(R2)) for p in scan.find(str(R2))]; o2 = plan.build(T2, set(), "style_dec"); n, e = plan.apply_inplace(o2, [], str(R2)); assert n == 2 and not e, e
assert sorted(p.name for p in R2.iterdir()) == ["Disco & Funk", "Rap & Hip-Hop", "Vieux", "_Anciens dossiers"] and (R2 / "_Anciens dossiers/Hip Hop USA/Folder.jpg").exists() and (R2 / "Rap & Hip-Hop/Années 2000/A - B.mp3").exists(), list(R2.rglob("*"))
ok, e = plan.undo(plan.last_journal()); assert not e and P1.exists() and P2.exists() and sorted(p.name for p in R2.iterdir()) == ["80's", "Hip Hop USA", "Vieux"], (e, list(R2.rglob("*"))); print("verrous et anciens dossiers : ok")
# 4. listes
L = lists.parse_text("""Mariage :
1. Gala - Freed From Desire
- Mark Ronson ft. Bruno Mars – Uptown Funk 4:30
« Dancing Queen » de ABBA
50 Cent - In Da Club
Toto\tAfrica
Wake me up
""")
assert [(x["artist"], x["title"]) for x in L] == [("Gala", "Freed From Desire"), ("Mark Ronson ft. Bruno Mars", "Uptown Funk"), ("ABBA", "Dancing Queen"), ("50 Cent", "In Da Club"), ("Toto", "Africa"), ("", "Wake me up")], L
(W / "sp.csv").write_text('Track URI,Track Name,Artist Name(s),Album Name\nx,"Freed From Desire","Gala, DJ X",A\n', "utf-8"); assert lists.parse_file(W / "sp.csv")[1] == [dict(artist="Gala, DJ X", title="Freed From Desire")]
(W / "am.txt").write_text("Nom\tArtiste\tAlbum\nAfrica\tToto\tIV\n", "utf-16"); assert lists.parse_file(W / "am.txt")[1] == [dict(artist="Toto", title="Africa")]
(W / "p.m3u8").write_text("#EXTM3U\n#EXTINF:200,ABBA - Dancing Queen\n/x/01.mp3\n/y/Toto - Africa.mp3\n", "utf-8"); assert [x["artist"] for x in lists.parse_file(W / "p.m3u8")[1]] == ["ABBA", "Toto"]
B = [tr("Gala", "Freed From Desire (Extended Mix)"), tr("Mark Ronson", "Uptown Funk (Live)"), tr("Weezer", "Africa"), tr("Avicii", "Wake Me Up"), tr("Rihanna", "Umbrela")]
ix = lists.Index(B); v = lambda a, t, c={}: ix.compare(dict(artist=a, title=t), c)
assert v("Gala", "Freed From Desire (Radio Edit)")[0] == lists.HAVE and v("Bruno Mars, Mark Ronson", "Uptown Funk")[0] == lists.MAYBE and v("Toto", "Africa")[0::2] == (lists.MAYBE, "même titre, autre artiste")
assert v("", "Wake me up")[0] == lists.MAYBE and v("Rihanna", "Umbrella")[0] == lists.MAYBE and v("ABBA", "Dancing Queen")[0] == lists.MISS
k = lists.key(dict(artist="Toto", title="Africa")); assert v("Toto", "Africa", {k: "non"})[0] == lists.MISS and v("Toto", "Africa", {k: B[2]["audio_id"]})[0] == lists.HAVE
home = W / "home"; (home / "Music/_Serato_/Subcrates").mkdir(parents=True); Path.home = staticmethod(lambda: home)
assert lists.write_crates("Mariage : Zoé/Ali", ["/Users/x/É.mp3", "/Users/x/b.mp3"]) == ["Mariage - Zoé-Ali"]; assert lists.write_crates("Mariage : Zoé/Ali", ["/a.mp3"]) == ["Mariage - Zoé-Ali (2)"]
b = (home / "Music/_Serato_/Subcrates/Mariage - Zoé-Ali.crate").read_bytes(); i, got = 0, []
while i < len(b):
    n = struct.unpack(">I", b[i + 4:i + 8])[0]; got.append((b[i:i + 4], b[i + 8:i + 8 + n])); i += 8 + n
assert got[0][1].decode("utf-16-be") == "1.0/Serato ScratchLive Crate" and got[1][1][8:].decode("utf-16-be") == "Users/x/É.mp3" and len(got) == 3; print("listes et crate : ok")
# 5. dans la fenêtre : liste, assistant de téléchargement, corrections
from PySide6.QtWidgets import QApplication
from mixranger import gui, pages
app = QApplication([]); app.setStyle("Fusion"); app.setStyleSheet(gui.css()); said = []
gui.Win.say = lambda s, a, b, d=None: said.append((a, b)); gui.Win.ask = lambda *a: True
def wait():
    while w.job: app.processEvents()
    app.processEvents()
mp3(R / "toto.mp3", f=300, a="Toto", t="Africa", y="1982"); w = gui.Win(); w.path.setText(str(R)); w.show(); w.start(); wait(); assert len(w.T) == 3, said
w.L["listes"]["Mariage"] = [dict(artist="Toto", title="Africa"), dict(artist="ABBA", title="Dancing Queen"), dict(artist="Kool & The Gang", title="Celebration")]
w.l_combo("Mariage"); w.go(7); assert [r["v"] for r in w.l_res] == [lists.HAVE, lists.MISS, lists.MISS]
D = W / "dl"; mp3(D / "ancien.mp3", a="ABBA", t="Dancing Queen"); h = pages.Hunt(w, w.l_missing(), D); h.timer.stop(); assert app.clipboard().text() == "ABBA Dancing Queen"
mp3(D / "Kool & The Gang - Celebration (Extended Mix By Fuvi Clan).mp3", f=500); mp3(D / "autre.mp3", f=600, a="Q", t="Z"); h.look(); assert not h.got; h.look(); assert h.got == 1 and h.i == 0
mp3(D / "ABBA - Dancing Queen (Extended Mix By Fuvi Clan).mp3", f=700); h.look(); h.look(); assert h.got == 2 and h.i == 2 and [r["v"] for r in w.l_res] == [lists.HAVE] * 3, (h.got, h.i)
print([p.name for p in (R / "Nouveautés MixRanger").iterdir()]); assert len(list(D.iterdir())) == 4; h.close()
w.go(2); p = control.proposals(w.T[0], net, dict(artist="Gala", title="Freed From Desire", year=1996, style="Italo & Eurodance", conf="sure", why="")); w.c_set(p); w.c_check(True); w.c_accept(); wait()
g = w.T[0]; assert g["year"] == 1996 and classify.style(g) == "Italo & Eurodance"; time.sleep(3); w.start(); wait(); g = next(t for t in w.T if "Freed" in t["new_title"]); assert g["year"] == 1996 and g["new_artist"] == "Gala" and len(w.T) == 5
w.close(); print("NOUVEAUTES OK"); shutil.rmtree(W, ignore_errors=True)
