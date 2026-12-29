"""Compatibilité avec MixRanger : styles rangés par décennies, dossiers techniques ignorés,
morceaux déplacés, MP3 abîmés, autres formats, doublons masqués, enchaînement des playlists."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

W = Path(tempfile.mkdtemp()).resolve()
for k in ("HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "APPDATA", "LOCALAPPDATA"):
    os.environ[k] = str(W / k)
    (W / k).mkdir()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mutagen.id3 import ID3, TIT2, TPE1
from mixapp import audio_io, db, library

R = W / "Music"
N = [0]


def track(rel, title, sec=25):
    p = R / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    N[0] += 1
    codec = ["-b:a", "128k"] if p.suffix == ".mp3" else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f={200 + 40 * N[0]}:d={sec + N[0] / 5}",
                    "-map_metadata", "-1", *codec, str(p)], check=True)
    if p.suffix == ".mp3":
        t = ID3()
        t.add(TIT2(encoding=3, text=title))
        t.add(TPE1(encoding=3, text="Artiste"))
        t.save(p)
    os.utime(p, (1e9 + N[0] * 100, 1e9 + N[0] * 100))
    return p


track("Disco & Funk/Années 70/Artiste - Un.mp3", "Un")
b = track("Disco & Funk/Années 80/Artiste - Deux.mp3", "Deux")
track("Disco & Funk/Artiste - Sans date.mp3", "Sans date")
track("Rétro/Musette & Bal/Artiste - Valse.mp3", "Valse")
track("Noël/Artiste - Neige.mp3", "Neige")
for d in ("_Serato_", "_Anciens dossiers/Vieux", "_A supprimer", "_À vérifier (illisibles)", "Music Library.musiclibrary/x"):
    track(f"{d}/Artiste - Caché.mp3", "Caché")
track("Pop/a.wav", "")
track("Pop/b.flac", "")
conn = db.connect(W / "t.db")
r = library.scan(conn, [R])
assert r.added == 7 and not r.errors, r
P = {p["folder"]: p for p in library.playlists(conn, [R])}
G = library.ALL + str(R / "Disco & Funk")
assert P[G]["count"] == 3 and P[G]["name"] == "Disco & Funk" and sum(f.startswith(library.ALL) for f in P) == 1, list(P)
assert len(P) == 7 and not any("Serato" in f or "supprimer" in f for f in P)
assert {t["title"] for t in library.playlist_tracks(conn, G)} == {"Un", "Deux", "Sans date"}
assert len(library.members(conn, G)) == 3
hid = {str(b.parent): [str(b)]}
assert len(library.visible_tracks(conn, G, hid)) == 2
print("playlists réunies : ok")

# déplacé et renommé : même identifiant, analyse et playlist enregistrée conservées
conn.execute("UPDATE tracks SET bpm=120, analyzed_mtime=mtime")
library.save_list(conn, "Soirée", [str(b)])
i = conn.execute("SELECT id FROM tracks WHERE path=?", (str(b),)).fetchone()["id"]
c = R / "Pop/Années 80/Artiste - Deux (Extended).mp3"
c.parent.mkdir()
b.rename(c)
r = library.scan(conn, [R])
t = conn.execute("SELECT * FROM tracks WHERE id=?", (i,)).fetchone()
assert r.moved == 1 and r.removed == 0 and t["path"] == str(c) and t["bpm"] == 120 and t["analyzed_mtime"] == t["mtime"], (r, dict(t))
assert [x["path"] for x in library.playlist_tracks(conn, library.SAVED + "Soirée")] == [str(c)]
# toute la bibliothèque change de dossier parent
R2 = W / "Ailleurs"
R.rename(R2)
r = library.scan(conn, [R2])
assert r.moved == 7 and r.added == r.removed == 0 and conn.execute("SELECT COUNT(*) FROM tracks WHERE bpm=120").fetchone()[0] == 7, r
print("morceaux déplacés : ok")

# octets parasites en fin de fichier
c = R2 / "Pop/Années 80/Artiste - Deux (Extended).mp3"
with open(c, "ab") as f:
    f.write(b"\x20\x20\x20\x20" * 3000 + bytes(4000))
assert len(audio_io.read(str(c), 44100)) > 44100 * 24
for x in ("a.wav", "b.flac"):
    assert len(audio_io.read(str(R2 / "Pop" / x), 44100)) > 44100 * 20
print("fichiers abîmés et autres formats : ok")

# dans la fenêtre
if "--fenetre" in sys.argv:
    from PySide6.QtWidgets import QApplication
    from mixapp import gui
    app = QApplication([])
    s = gui.load_settings()
    s["roots"] = [str(R2)]
    gui.save_settings(s)
    library.scan(db.connect(), [R2])
    w = gui.MainWindow()
    w.refresh_playlists()
    G = library.ALL + str(R2 / "Disco & Funk")
    o = w._playlist_order
    names = [w._display_name(f) for f in o]
    print(names)
    assert "Disco & Funk" in names and "Disco & Funk › Années 70" in names and "Disco & Funk › sans sous-dossier" in names
    w.show_playlist(G)
    assert len(w.shown_rows) == 2 and w._folder_ready(G) in (True, False)
    nxt = w._following_folder(G)
    assert nxt and not library.under(nxt.removeprefix(library.ALL), R2 / "Disco & Funk"), nxt
    w._ask = lambda *a, **k: True
    w.remove_playlist(G)
    assert not any("Disco" in f for f in w._playlist_order), w._playlist_order
    print("fenêtre : ok")
    sys.stdout.flush()
    os._exit(0)
shutil.rmtree(W, ignore_errors=True)
