"""Vrais catalogues en ligne (essai fait à la fabrication, qui a internet)."""
import time
from mixranger import control, online
OK = 0
for a, t, y in (("ABBA", "Dancing Queen", 1976), ("Gala", "Freed From Desire", 1996), ("Earth Wind & Fire", "September", 1978), ("Patrick Hernandes", "Born To Be Alive", 1979),
                ("Indochine", "L'aventurier", 1982), ("Mark Ronson feat. Bruno Mars", "Uptown Funk (Extended Mix)", 2014), ("Kassav'", "Zouk La Se Sel Medikaman Nou Ni", 1984), ("Toto", "Africa", 1982), ("Los Del Rio", "Macarena", 1993)):
    t0 = time.time()
    try:
        n = online.lookup(a, t)
    except online.Offline as e:
        print("hors ligne :", e); continue
    good = n["year"] and abs(n["year"] - y) <= 1; OK += bool(good)
    print("OK " if good else "?? ", a, "-", t, "| attendu", y, "trouvé", n["year"], n["year_sure"], n["genre"], "| %.1f s" % (time.time() - t0), [(r["src"][0], r["artist"], r["year"]) for r in n["rows"]][:6])
print("années justes :", OK, "sur 9")
try: print("extrait :", bool(online.preview("ABBA", "Dancing Queen"))); n, x = online.deezer_playlist("https://www.deezer.com/fr/playlist/1109890291"); print("playlist :", n, len(x), x[:2])
except (online.Offline, ValueError) as e: print("Deezer :", e)
