"""Noms propres : « Artiste - Titre (Version) » à partir des tags et du nom de fichier."""
from __future__ import annotations
import re
import unicodedata

JUNK = re.compile(
    r"\s*[\(\[]\s*(?:official|officiel|clip|audio|video|vidéo|vidéoclip|lyrics?|paroles|hd|hq|4k|"
    r"visuali[sz]er|explicit|full song|free download|download|mp3|\d{2,3}\s?kbps|"
    r"(?:official|officiel)\s[^()\[\]]*|[^()\[\]]*\b(?:official|officiel|lyrics?)\b[^()\[\]]*|"
    r"(?:clip|audio|video|vidéo)\s(?:hd|hq|officielle?|oficial|clip))\s*[\)\]]", re.I)
SITE = re.compile(r"[\(\[]?\s*(?:https?://)?(?:www\.)[^\s\)\]]+\s*[\)\]]?|"
                  r"[\(\[]\s*[\w-]+\.(?:com|net|org|fr|info|ru|to|cc|me|pro|biz)\s*[\)\]]|"
                  r"\b[\w-]{3,}\.(?:com|net|org|info|ru|biz)\b", re.I)
COPY = re.compile(r"(?:\s*[-_ ]\s*(?:copie|copy)(?:\s*\d+)?|\s\(\d{1,2}\))$", re.I)
VERSION_WORDS = re.compile(r"\b(mix|remix|edit|extended|version|radio|club|dub|instrumental|acoustic|live|"
                           r"acapella|bootleg|mashup|rework|intro|clean|dirty|short|long|maxi|remaster\w*)\b", re.I)
BAD_ARTIST = re.compile(r"^(unknown( artist)?|artiste? inconnue?|various( artists?)?|va|divers|"
                        r"compilation|artist|n/?a|<.*>)$", re.I)
BAD_TITLE = re.compile(r"^(track|piste|titre|title|untitled|audiotrack|unknown)[\s_]*\d*$", re.I)


def nfc(s) -> str:
    return unicodedata.normalize("NFC", s or "")


def plain(s: str) -> str:
    """Forme comparable : sans accents, ni majuscules, ni ponctuation. Garde les autres alphabets."""
    s = unicodedata.normalize("NFKD", s or "").casefold()
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"['’`´]", "", s).replace("&", " and ")
    return re.sub(r"[\W_]+", " ", s).strip()


def _tidy(s: str) -> str:
    s = nfc(s).replace("\0", " ").replace("’", "'").replace("`", "'")
    s = re.sub(r"[–—]", "-", s)
    if "_" in s and s.count("_") >= s.count(" "):
        s = s.replace("_", " ")
    s = re.sub(r"(?<=\w)_(?=[st]\b)", "'", s).replace("_", " ")          # Can_t → Can't
    s = SITE.sub(" ", s)
    s = JUNK.sub(" ", s)
    s = re.sub(r"\(\s*\)|\[\s*\]", " ", s)
    return re.sub(r"\s+", " ", s).lstrip(" -.,;_").rstrip(" -,;_")


KEEP = {w.lower(): w for w in "DJ MC ABBA AC DC UB40 LMFAO INXS NTM IAM ZZ TLC USA UK NYC EDM MGMT PNL OMD EMF KC II III IV VIP".split()}


def _case(s: str, artist=False) -> str:
    """Ne touche qu'aux textes entièrement en MAJUSCULES ou en minuscules, assez longs pour être une erreur."""
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return s
    words = [w for w in re.split(r"\s+", s) if any(c.isalpha() for c in w)]
    up, low = all(not c.islower() for c in letters), all(not c.isupper() for c in letters)
    if up and (len(words) >= 2 or len(letters) > (6 if artist else 7)) or low and len(words) >= 2:
        return re.sub(r"[^\W\d_]+(?:'[^\W\d_]+)?",
                      lambda m: KEEP.get(m[0].lower()) or m[0][:1].upper() + m[0][1:].lower(), s)
    return s


def feat(s: str) -> str:
    return re.sub(r"\s*[\(\[]?\b(?:featuring|feat|ft)\b\.?\s+", lambda m: " (feat. " if m[0].strip()[0] in "([" else " feat. ",
                  s, flags=re.I).strip()


def split_number(stem: str, track_no=None):
    """Sépare le numéro d'ordre du nom : « 01_Titre » → (1, « Titre »). « 50 Cent - … » reste intact."""
    s = nfc(stem).strip()
    m = re.match(r"^(\d)-(\d\d)[\s._-]+(?=\D)(.+)$", s)                    # disque-piste
    if m:
        return int(m[2]), m[3]
    m = re.match(r"^[\(\[]?(\d{1,3})[\)\]]?(\s*[-._)]+\s*|\s+)(.+)$", s)
    if not m:
        return None, s
    n, sep, rest = m[1], m[2], m[3]
    if re.match(r"\d", rest) and sep.strip() and not re.search(r"\s", sep) and sep != "_":
        return None, s                                                     # 1-2-3, 4.5…
    if sep.strip():
        ok = len(n) <= 2 or bool(re.search(r"\s-\s|_-_", rest))
    else:
        ok = n.startswith("0") or (track_no is not None and int(n) == track_no)
    return (int(n), rest) if ok else (None, s)


def from_filename(stem: str, track_no=None):
    """(artiste ou None, titre, numéro) d'après le nom du fichier."""
    num, s = split_number(stem, track_no)
    s = COPY.sub("", s)
    s = _tidy(s)
    parts = re.split(r"\s+-\s+|\s+-(?=\S)|(?<=\S)-\s+", s, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip(), num
    return None, s, num


def propose(tag_artist, tag_title, stem, track_no=None):
    """Meilleur (artiste, titre, numéro d'ordre) possible. Artiste vide si inconnu."""
    fa, ft, num = from_filename(stem, track_no)
    a, t = _tidy(tag_artist or ""), _tidy(COPY.sub("", tag_title or ""))
    if BAD_ARTIST.match(a) or not plain(a):
        a = ""
    if BAD_TITLE.match(t) or not plain(t):
        t = ""
    if t:
        _, t2 = split_number(t, track_no)
        t = t2 if plain(t2) else t
        # « Artiste - Titre » rangé en entier dans le tag titre
        p = re.split(r"\s+-\s+", t, maxsplit=1)
        if len(p) == 2 and (not a or plain(p[0]) == plain(a)):
            a, t = a or p[0], p[1]
        # version présente dans le nom de fichier mais oubliée dans le tag
        have = plain(t)
        for m in re.findall(r"\(([^()]+)\)", ft):
            if VERSION_WORDS.search(m) and plain(m) not in have:
                t += f" ({m})"
    else:
        t = ft
        a = a or fa or ""
    if not a and fa and plain(ft) and (plain(ft) in plain(t) or plain(t) in plain(ft)):
        a = fa
    return feat(_case(a, True)), feat(_case(t)), num


def safe(s: str, n=180) -> str:
    """Nom de fichier valable sur Mac, Windows et clé USB."""
    s = nfc(s).replace("/", "-").replace("\\", "-").replace(":", " -").replace('"', "'")
    s = re.sub(r'[?*<>|\x00-\x1f]', "", s)
    s = re.sub(r"\s+", " ", s).strip().strip(".").strip()
    while len(s.encode()) > n:
        s = s[:-1]
    return s.rstrip(" .") or "Sans titre"


FORMATS = {
    "Artiste - Titre": "{at}",
    "BPM - Artiste - Titre": "{bpm}{at}",
    "Tonalité - BPM - Artiste - Titre": "{key}{bpm}{at}",
}


def filename(tr: dict, fmt="{at}", keep_number=False) -> str:
    a, t = tr.get("new_artist") or "", tr.get("new_title") or ""
    at = f"{a} - {t}" if a else t
    bpm = f"{round(tr['bpm']):03d} - " if tr.get("bpm") else ""
    key = f"{tr['camelot'].zfill(3)} - " if tr.get("camelot") else ""
    s = fmt.format(at=at, bpm=bpm, key=key)
    if keep_number and tr.get("num") is not None:
        s = f"{tr['num']:02d} - {s}"
    return safe(s) + tr["ext"].lower()


# --- comparaison de titres
def full_title(t: str) -> str:
    t = re.sub(r"[\(\[]?\b(feat|ft|featuring)\b\.?[^()\[\]]*[\)\]]?", " ", t or "", flags=re.I)
    t = re.sub(r"\(\s*(original( mix| version)?|album version|version originale)\s*\)", " ", t, flags=re.I)
    return plain(t)


def base_title(t: str) -> str:
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", t or "")
    return plain(re.sub(r"\b(feat|ft|featuring)\b\.?.*", " ", t, flags=re.I))


def main_artist(a: str) -> str:
    a = re.split(r"\s*(?:,|;|&|\bfeat\b\.?|\bft\b\.?|\bvs\b\.?|\bx\b|\+|/|\bet\b|\band\b)\s*", a or "", maxsplit=1, flags=re.I)[0] or a
    return re.sub(r"^the ", "", plain(a))


def harmonize(tracks):
    """Une seule écriture par artiste : « KIKO » et « Kiko » deviennent la plus courante."""
    from collections import Counter, defaultdict
    g = defaultdict(Counter)
    for t in tracks:
        if t["new_artist"]:
            g[plain(t["new_artist"])][t["new_artist"]] += 1
    best = {k: max(c, key=lambda a: (not (a.islower() or a.isupper() and len(a) > 4), c[a], sum(x.isupper() for x in a), a)) for k, c in g.items() if len(c) > 1}
    for t in tracks:
        t["new_artist"] = best.get(plain(t["new_artist"]), t["new_artist"]) if t["new_artist"] else ""
