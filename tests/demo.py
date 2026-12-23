import subprocess, sys, shutil
from pathlib import Path
from mutagen.id3 import ID3, TIT2, TPE1, TCON, TDRC, ID3NoHeaderError
fs = sorted(Path(sys.argv[1]).rglob("*.mp3")); R = Path(sys.argv[2]); shutil.rmtree(R, ignore_errors=True)
L = [("Annees-80/01_Les_Néons_-_Minuit_Pile_(Extended_Mix).mp3", 0, 320, 0, None, None, "Synthpop", "1984"),
 ("Annees-80/Les Néons - Minuit Pile (Extended Mix) (1).mp3", 0, 320, 128, None, None, "", ""),
 ("Disco-Funk/03 Boule À Facettes.mp3", 1, 256, 0, "ORCHESTRE SATIN", "BOULE À FACETTES", "Disco", "1978"),
 ("02_Ma playlist soirée/12_Orchestre Satin - Boule à facettes.mp3", 1, 128, 0, "Orchestre Satin", "Boule à facettes", "", ""),
 ("Latino/www.mp3-top.com - Calle Ocho [HQ].mp3", 2, 192, 0, "Rico Vega", "Calle Ocho (Official Video)", "Reggaeton", "2014"),
 ("Latino/Rico Vega - Noche Azul.mp3", 3, 320, 0, "Rico Vega", "Noche Azul", "Salsa", "2009"),
 ("02_Ma playlist soirée/07_track07.mp3", 3, 320, 0, "", "Track 7", "", ""),
 ("Rap-français-classics/MC_Bitume_-_Périph_Nord_ft._Lila.mp3", 4, 160, 0, None, None, "Rap", "1998"),
 ("Marseille-classics/mc bitume - vieux port (radio edit).mp3", 5, 320, 0, "", "", "Hip-Hop", "2001"),
 ("Kitsch/05 - La Fanfare du Camping - Chenille Turbo.mp3", 6, 320, 0, "", "", "", ""),
 ("Pop-rock/Kerala.mp3", 7, 320, 0, "Tess & The Waves", "Kerala", "Pop", "2016")]
def ff(*a): subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *map(str, a)], check=True)
for p, i, kb, via, a, t, g, y in L:
    d = R / p; d.parent.mkdir(parents=True, exist_ok=True); ff("-i", fs[i], "-ac", 2, "-af", "extrastereo=1.0,haas", "/tmp/a.wav")
    if via: ff("-i", "/tmp/a.wav", "-b:a", f"{via}k", "/tmp/v.mp3"); ff("-i", "/tmp/v.mp3", "/tmp/a.wav")
    ff("-i", "/tmp/a.wav", "-map_metadata", -1, "-b:a", f"{kb}k", d); x = ID3()
    for c, v in ((TPE1, a), (TIT2, t), (TCON, g), (TDRC, y)):
        if v: x.add(c(encoding=3, text=v))
    x.save(d)
(R / "Kitsch/abime.mp3").write_bytes(b"ID3 casse" * 200)
