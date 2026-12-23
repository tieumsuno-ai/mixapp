"""Moods : l'utilisateur choisit une ambiance, l'appli pioche dans toute la
bibliothèque les morceaux qui collent et les met dans un ordre qui coule.

Chaque morceau reçoit une note de 0 à 1 par mood, à partir de ce que l'appli
sait vraiment de lui : énergie mesurée (vibe.py), tempo, majeur / mineur, genre
et année du MP3 (ou du catalogue iTunes s'ils manquent), nom du dossier.
La raison du choix est toujours affichée, et « Pas ce mood » a le dernier mot.
"""

from __future__ import annotations

import bisect
import random
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import ordering, vibe

SCHEMA = """
CREATE TABLE IF NOT EXISTS mood_no (     -- « Pas ce mood » : choix de l'utilisateur
    path TEXT NOT NULL, mood TEXT NOT NULL, PRIMARY KEY (path, mood)
);
CREATE TABLE IF NOT EXISTS genre_net2 (   -- genre / année trouvés sur internet
    key TEXT PRIMARY KEY, genre TEXT, year INTEGER, t REAL NOT NULL
);
"""


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9&]+", " ", s).strip()


# ------------------------------------------------------------------ familles de genres
# mots (sans accents) cherchés dans le genre et dans le nom du dossier, en mots entiers

FAMILIES = {
    "latino": "latin latino latinos latine latines salsa bachata merengue cumbia reggaeton regueton samba "
              "bossa mambo rumba flamenco dembow kizomba zouk kompa konpa soca brasil brazil bresil cuba "
              "cubano tropical tropiques caraibes antilles lambada",
    "reggae": "reggae ragga dancehall dub ska raggamuffin",
    "afro": "afro afrobeat afrobeats amapiano coupe decale africa afrique ndombolo raï rai",
    "funk": "funk funky boogie groove",
    "disco": "disco nudisco",
    "soul": "soul r&b rnb motown neosoul",
    "jazz": "jazz swing bossa blues crooner bigband",
    "lounge": "lounge chill chillout downtempo ambient lofi trip-hop triphop easy cocktail buddha",
    "house": "house deephouse nudisco",
    "electro": "electro electronic electronica electronique techno trance edm dance danse eurodance "
               "club hardstyle dubstep bigroom",
    "hiphop": "hip-hop hiphop rap trap",
    "pop": "pop variete varietes top40 charts hits tubes",
    "rock": "rock punk grunge indie alternative alternatif",
    "metal": "metal hardcore hardrock metalcore",
    "chanson": "chanson chansons francaise variete folk acoustic acoustique singer songwriter country",
    "classique": "classical classique opera piano orchestral",
    "slow": "slow slows ballad ballade ballads ballades love romantic romantique",
}
_FAM = {k: set(v.split()) for k, v in FAMILIES.items()}
_JUNK = {"", "other", "unknown", "misc", "genre", "music", "musique", "none", "mp3", "blank", "various",
         "autre", "inconnu", "undefined", "podcast"}
LABEL = {"latino": "Latino", "reggae": "Reggae", "afro": "Afro", "funk": "Funk", "disco": "Disco",
         "soul": "Soul / R&B", "jazz": "Jazz", "lounge": "Lounge", "house": "House", "electro": "Électro",
         "hiphop": "Hip-hop", "pop": "Pop", "rock": "Rock", "metal": "Metal", "chanson": "Chanson",
         "classique": "Classique", "slow": "Slow"}


def _words(s) -> set[str]:
    t = norm(str(s or "").replace("-", "").replace("’", " ")) + " " + norm(s)
    return set(t.split())


def families(text) -> set[str]:
    w = _words(text)
    return {k for k, v in _FAM.items() if w & v}


def real_genre(g) -> str:
    """Genre du MP3, sauf s'il ne veut rien dire (« Other », adresse d'un site…)."""
    g = (g or "").strip()
    if norm(g) in _JUNK or re.search(r"www|https?:|\.(com|net|fr|org|ru)\b", g, re.I) or g.isdigit():
        return ""
    return g[:40]


# ------------------------------------------------------------------ les moods

@dataclass
class Mood:
    id: str
    name: str
    text: str
    color: str
    icon: str
    e: tuple | None = None              # énergie : (début, idéal bas, idéal haut, fin)
    bpm: tuple | None = None            # tempo, même forme
    yes: tuple = ()                     # familles qui collent
    no: tuple = ()                      # familles exclues
    major: float = 0.0                  # intérêt pour les tonalités majeures
    folder: tuple = ()                  # mots du nom de dossier qui collent
    order: str = "coule"                # "coule", "monte", "descend", "hasard"
    bar: float = 0.66                   # note minimale pour être choisi
    need: str = ""                      # "années" : l'année est obligatoire
    years: tuple = field(default=(1980, 1999))


MOODS = [
    Mood("apero", "Apéro cocktail", "tranquille, chaleureux, on discute", "#ffae1a", "verre",
         e=(-.1, .08, .42, .68), bpm=(0, 78, 122, 136),
         yes=("lounge", "jazz", "soul", "funk", "house", "latino", "disco"), no=("metal",), major=.10,
         folder=("apero", "aperitif", "cocktail", "lounge", "chill", "terrasse", "bar")),
    Mood("soleil", "Soleil", "latino, funk, reggae, sourire", "#ffe81a", "soleil",
         e=(.12, .30, .85, 1.1), bpm=(70, 84, 132, 160),
         yes=("latino", "reggae", "afro", "funk", "disco"), no=("metal", "classique", "slow"), major=.22, bar=.80,
         folder=("soleil", "sun", "summer", "ete", "plage", "beach", "vacances", "piscine", "iles")),
    Mood("debut", "Début de soirée", "ça monte tout doucement", "#ff8a3d", "barres",
         e=(.15, .35, .75, .95), bpm=(80, 98, 126, 138),
         yes=("pop", "funk", "disco", "house", "soul", "afro", "latino"), no=("metal", "classique", "slow"),
         major=.06, folder=("debut", "warm", "warmup", "echauffement"), order="monte"),
    Mood("dance", "Dancefloor", "énergie à fond, tempo soutenu", "#ff2bd6", "eclair",
         e=(.40, .68, 1.0, 1.2), bpm=(92, 116, 160, 170),
         yes=("electro", "house", "disco", "latino", "afro", "hiphop", "pop"),
         no=("classique", "jazz", "lounge", "slow", "chanson", "metal"),
         folder=("dance", "dancefloor", "club", "party", "clubbing", "danse")),
    Mood("annees", "Années 80-90", "les tubes que tout le monde chante", "#b388ff", "cassette",
         e=(-.1, .30, 1.0, 1.1), order="coule", need="années",
         folder=("80", "90", "80s", "90s", "eighties", "nineties", "1980", "1990")),
    Mood("slows", "Slows", "lent, doux, on se rapproche", "#ff7a9c", "coeur",
         e=(-.1, 0, .26, .46), yes=("slow", "soul", "chanson"),
         no=("electro", "house", "metal", "disco", "reggae", "latino", "afro"),
         folder=("slow", "slows", "love", "ballades", "romantique", "calins")),
    Mood("fin", "Fin de soirée", "ça redescend en douceur", "#5aa9ff", "lune",
         e=(-.1, .10, .55, .80), bpm=(0, 78, 122, 134),
         yes=("soul", "lounge", "pop", "funk", "chanson", "reggae"), no=("metal",),
         folder=("fin", "after", "closing", "retour"), order="descend"),
    Mood("repas", "Repas", "discret, on s'entend parler", "#5fe3a1", "couverts",
         e=(-.1, 0, .30, .52), yes=("jazz", "soul", "chanson", "lounge", "classique"),
         no=("electro", "metal", "hiphop"), major=.06,
         folder=("repas", "diner", "restaurant", "table", "brunch")),
    Mood("surprise", "Surprise", "l'appli mélange tout", "#00e5ff", "etoile", order="hasard"),
]
BY_ID = {m.id: m for m in MOODS}


def _trap(x, t) -> float:
    """1 dans la zone idéale, descend en pente douce jusqu'à 0 de part et d'autre."""
    a, b, c, d = t
    if x <= a or x >= d:
        return 0.0
    if x < b:
        return (x - a) / (b - a)
    return 1.0 if x <= c else (d - x) / (d - c)


def score(r: dict, m: Mood) -> float:
    """Note de 0 à 1, ou -1 si le morceau n'a rien à faire dans ce mood."""
    if m.order == "hasard":
        return 1.0
    fam, dirs = r["_fam"], r["_dir"]
    in_folder = bool(dirs & set(m.folder)) or (m.id == "slows" and "slow" in r["_dirfam"])
    if m.need == "années":
        y = r["_year"]
        # un dossier « Années 80 » l'emporte : l'année du MP3 est souvent celle de la compilation
        if not (m.years[0] <= y <= m.years[1] or in_folder):
            return -1.0
        return 0.7 + 0.3 * (_trap(r["_e"], m.e) if r["_e"] is not None else 0.5)
    known = fam or r["_dirfam"]
    if not in_folder and known & set(m.no) and not known & set(m.yes):
        return -1.0
    s = w = 0.0
    if m.e:
        v = _trap(r["_e"], m.e) if r["_e"] is not None else 0.4
        if v <= 0 and not in_folder:
            return -1.0
        s, w = s + 0.46 * v, w + 0.46
    if m.bpm and r.get("bpm"):
        v = _trap(r["bpm"], m.bpm)
        if v <= 0 and not in_folder:
            return -1.0
        s, w = s + 0.16 * v, w + 0.16
    if m.yes:                                     # genre inconnu : ni bonus, ni punition
        v = 1.0 if fam & set(m.yes) else 0.9 if r["_dirfam"] & set(m.yes) else 0.35 if not known else 0.15
        s, w = s + 0.38 * v, w + 0.38
    if m.major:
        s, w = s + m.major * (1.0 if r["_major"] else 0.0), w + m.major
    s = s / w if w else 0.0
    return min(1.0, s + (0.35 if in_folder else 0.0))


def reason(r: dict, m: Mood) -> tuple[str, str]:
    """(mot mis en avant, explication) : seulement des faits connus de l'appli."""
    fams = [f for f in m.yes if f in r["_fam"]] or sorted(r["_fam"])
    head = r["_genre"] if r["_genre"] and len(r["_genre"]) <= 18 else (LABEL[fams[0]] if fams else "")
    bits = []
    if m.need == "années" and r["_year"]:
        head, bits = str(r["_year"]), ([head] if head else [])
    if r["_dir"] & set(m.folder) or (not r["_fam"] and r["_dirfam"] & set(m.yes)):
        bits.append(f"dossier « {Path(r['folder']).name.replace('_', ' ')} »")
    if m.major >= .1 and r["_major"]:
        bits.append("majeur")
    e = r["_e"]
    if e is not None:
        bits.append("très calme" if e < .2 else "calme" if e < .4 else "énergie moyenne" if e < .65
                    else "énergique" if e < .85 else "à fond")
    return head, ", ".join(bits[:2])


# ------------------------------------------------------------------ bibliothèque

def net_key(artist, title) -> str:
    from .covers import clean_artist, clean_title
    return norm(clean_artist(artist or "")) + "|" + norm(clean_title(title or ""))


def _year(v) -> int:
    m = re.search(r"\b(19[2-9]\d|20[0-4]\d)\b", str(v or ""))
    return int(m.group(1)) if m else 0


def load(conn: sqlite3.Connection, hidden: dict | None = None, only=None, max_s: float = 600) -> list[dict]:
    """Morceaux utilisables, avec tout ce qui sert à les noter. Les doublons
    (même artiste, même titre) n'apparaissent qu'une fois."""
    conn.executescript(SCHEMA)
    conn.executescript(vibe.SCHEMA)
    hidden = hidden or {}
    net = {r["key"]: (r["genre"], r["year"]) for r in conn.execute("SELECT * FROM genre_net2")}
    rows = [dict(r) for r in conn.execute(
        "SELECT t.*, v.energy AS _vibe FROM tracks t LEFT JOIN vibe v "
        "ON v.track_id = t.id AND v.mtime = t.mtime ORDER BY t.id")]
    out, seen = [], set()
    for r in rows:
        if only is not None and r["folder"] not in only:
            continue
        if (r["duration"] or 0) > max_s or (r["duration"] or 0) < 45 or r["path"] in hidden.get(r["folder"], ()):
            continue
        k = net_key(r["artist"], r["title"]) if r["artist"] else ""
        if k:
            if k in seen:
                continue
            seen.add(k)
        g_net, y_net = net.get(k, (None, None))
        r["_genre"] = real_genre(r["genre"]) or (g_net or "")
        tagged = _year(r["year"])
        # une compilation date le morceau trop tard : on garde l'année la plus ancienne
        r["_year"] = min(tagged or 9999, y_net or 9999) % 9999
        r["_fam"] = families(r["_genre"])
        name = Path(r["folder"]).name
        r["_dir"], r["_dirfam"] = _words(name), families(name)
        r["_major"] = (r["camelot"] or "").endswith("B")
        out.append(r)
    # énergie relative à la bibliothèque : moitié mesure, moitié rang parmi les autres
    vals = sorted(r["_vibe"] for r in out if r["_vibe"] is not None)
    for r in out:
        v = r["_vibe"]
        if v is None:
            r["_e"] = None
        elif len(vals) < 40:
            r["_e"] = v
        else:
            r["_e"] = 0.5 * v + 0.5 * bisect.bisect_left(vals, v) / len(vals)
    return out


def matching(rows: list[dict], mood: Mood, excluded=()) -> list[tuple[float, dict]]:
    """Morceaux du mood, du plus évident au moins évident. Si la bibliothèque en
    a peu, on accepte des morceaux un peu moins typés."""
    sc = [(score(r, mood), r) for r in rows if (r["path"], mood.id) not in excluded]
    sc.sort(key=lambda x: -x[0])
    good = [x for x in sc if x[0] >= mood.bar]
    if len(good) < 25:
        good = [x for x in sc if x[0] >= mood.bar - 0.12][:25]
    return good


def excluded(conn) -> set:
    conn.executescript(SCHEMA)
    return {(r["path"], r["mood"]) for r in conn.execute("SELECT * FROM mood_no")}


def refuse(conn, path: str, mood_id: str):
    conn.executescript(SCHEMA)
    conn.execute("INSERT OR IGNORE INTO mood_no VALUES (?,?)", (path, mood_id))
    conn.commit()


def counts(conn, hidden=None, only=None) -> dict[str, int]:
    rows, ex = load(conn, hidden, only), excluded(conn)
    return {m.id: len(matching(rows, m, ex)) for m in MOODS}


def select(conn, mood_id: str, hidden=None, only=None, seed=None, limit: int = 300) -> list[dict]:
    """Les morceaux du mood dans l'ordre où ils seront joués. Chaque appel donne
    un mélange différent ; les morceaux les plus typés sortent plutôt en premier."""
    mood, rng = BY_ID[mood_id], random.Random(seed)
    good = matching(load(conn, hidden, only), mood, excluded(conn))
    # tirage au sort pondéré par la note
    picks = [r for _, r in sorted(((rng.random() ** (1.0 / max(0.05, s) ** 3), r) for s, r in good),
                                  key=lambda x: -x[0])][:limit]
    if mood.order in ("monte", "descend"):
        sign = 1 if mood.order == "monte" else -1
        picks.sort(key=lambda r: sign * ((r["_e"] if r["_e"] is not None else .5) + rng.uniform(-.08, .08)))
    picks = _no_same_artist(picks)
    if mood.order != "hasard":
        picks = _flow(picks)
    for r in picks:
        r["_why"] = reason(r, mood)
        r["_src"] = "mood:" + mood_id
        for k in ("_fam", "_dir", "_dirfam", "_vibe"):
            r.pop(k, None)
    return picks


def _flow(rows, n=10):
    """Enchaînements faciles (tempo, tonalité) à l'intérieur de petits groupes :
    on garde la variété et la progression d'ensemble."""
    out = []
    for i in range(0, len(rows), n):
        grp = rows[i:i + n]
        if out:
            out += ordering.dj_order([out[-1]] + grp, out[-1]["id"])[1:]
        else:
            out += ordering.dj_order(grp, grp[0]["id"])
    return out


def _no_same_artist(rows, gap=6):
    """Évite deux fois le même artiste à quelques morceaux d'intervalle."""
    out, wait = [], list(rows)
    while wait:
        recent = {norm(r["artist"]) for r in out[-gap:] if r["artist"]}
        k = next((i for i, r in enumerate(wait[:40]) if norm(r["artist"]) not in recent), 0)
        out.append(wait.pop(k))
    return out


# ------------------------------------------------------------------ genre manquant : catalogue iTunes

def missing_genres(conn) -> list[tuple]:
    """(clé, artiste, titre) à chercher : ni genre dans le MP3, ni recherche déjà faite."""
    conn.executescript(SCHEMA)
    done = {r["key"] for r in conn.execute("SELECT key FROM genre_net2")}
    out = []
    for r in conn.execute("SELECT artist, title, genre, year FROM tracks WHERE duration <= 600"):
        if (real_genre(r["genre"]) and _year(r["year"])) or not r["artist"] or not r["title"]:
            continue
        k = net_key(r["artist"], r["title"])
        if k not in done:
            done.add(k)
            out.append((k, r["artist"], r["title"]))
    return out


def sure_year(years: list[int]) -> int | None:
    """Année de sortie la plus ancienne confirmée par au moins deux fiches : une
    seule fiche peut être fausse (« Billie Jean » datée de 1966). Sans accord
    entre les fiches, on préfère ne rien dire."""
    if len(years) == 1:
        return years[0]
    twice = [y for y in set(years) if years.count(y) >= 2]
    return min(twice) if twice else None


def lookup_genre(artist: str, title: str, fetch=None):
    """(genre, année de sortie) d'après iTunes, si l'artiste ET le titre
    correspondent ; (None, None) sinon. Lève une exception sans réseau."""
    import urllib.parse
    from . import covers
    fetch = fetch or covers._get_json
    a, t = covers.clean_artist(artist), covers.clean_title(title)
    q = urllib.parse.urlencode({"term": f"{a} {t}", "entity": "song", "limit": 15, "country": "FR"})
    genre, years = None, []
    for x in fetch(f"https://itunes.apple.com/search?{q}").get("results", []):
        if covers._artist_ok(a, x.get("artistName", "")) and covers._title_ok(t, x.get("trackName", "")):
            genre = genre or real_genre(x.get("primaryGenreName"))
            y = _year(x.get("releaseDate"))
            if y:
                years.append(y)
    return genre or None, sure_year(years)


def save_genre(conn, key, genre, year):
    import time
    conn.execute("INSERT OR REPLACE INTO genre_net2 VALUES (?,?,?,?)", (key, genre, year, time.time()))
    conn.commit()
