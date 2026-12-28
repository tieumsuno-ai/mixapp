"""Classement : style, décennie, tempo. Les styles bruts des tags sont regroupés en familles de DJ."""
from __future__ import annotations
import re
from .names import plain, safe

# l'ordre compte : la première famille qui correspond gagne
FAMILIES = [
    ("Mashups & Bootlegs", r"mash ?ups?|bootlegs?"),
    ("Films & Génériques", r"films?|soundtracks?|bandes? originales?|generiques?|ost|score|cinema|series? tv|dessins? animes?"),
    ("Jingles & Animation", r"jingles?|animation"),
    ("Musique militaire & celtique", r"militaires?|military"),
    ("Celtique & Bretagne", r"celti\w*|bagpipes?|breton\w*|bretagne|irish"),
    ("Noël", r"noel|christmas|xmas"),
    ("Classique", r"classiques?|classical|symphoni\w*|opera"),
    ("Country", r"country"),
    ("Rétro", r"retro|oldies|musette|accordeon|rockabilly|rock ?n ?roll|twist|annees 50|50 ?s"),
    ("Jazz & Lounge", r"\w*jazz|manouche|lounge|swing|bossa nova|chill ?out|crooners?"),
    ("Zouk & Antilles", r"zouk|kompa|compas|antill\w*|soca|caraib\w*|caribbean|creole|bouyon|dancehall antill\w*"),
    ("Latino", r"latin\w*|reggaeton|salsa|bachata|merengue|cumbia|samba|lambada|bossa|dembow|mambo|kizomba"),
    ("Reggae & Dancehall", r"reggae|dancehall|ragga|dub|ska"),
    ("Afro", r"afro\w*|amapiano|coupe decale|ndombolo|african\w*|rai|gnawa"),
    ("Disco & Funk", r"disco|funk\w*|boogie|motown|soul"),
    ("Italo & Eurodance", r"italo\w*|eurodance|euro dance|euro house|hi nrg"),
    ("French Touch", r"french touch|french house|filter house"),
    ("Rap & Hip-Hop", r"rap|hip ?hop|trap|drill|west ?coast|east ?coast|gangsta|urban\w*|urbain\w*"),
    ("R&B", r"r ?and ?b|rnb|r b|new jack swing"),
    ("Slows & Ballades", r"slows?|ballad\w*|love songs?|romanti\w*"),
    ("Rock & Metal", r"\w*rock\w*|metal|punk|grunge|new wave|wave|indie|alternati\w*"),
    ("Variété française", r"variete\w*|chanson\w*|francais\w*|francophon\w*|french( pop)?|marseille"),
    ("House & Club", r"house|club|clubbing|garage|tech house|deep"),
    ("Techno & Trance", r"techno|trance|hardstyle|hardcore|rave|minimal"),
    ("EDM & Dance", r"edm|dance|electro\w*|big room|dubstep|drum and bass|dnb|bass"),
    ("Kitsch & Fêtes", r"kitsch|humou?r|comedy|fete|holiday|anniversaire|birthday|camping|bandas?|"
                       r"madison|folklor\w*|enfants?|children\w*"),
    ("Pop", r"pop|synth\w*|britpop|k ?pop|hits?|top ?40|singer|vocal"),
]
NAMES = {n for n, _ in FAMILIES}
MIXES = "Mashups & Bootlegs/Mix longs"
TINY = "_A supprimer (vides ou moins de 2 secondes)"
_F = [(n, re.compile(rf"\b(?:{r})\b")) for n, r in FAMILIES]
TODO = "À classer"
BROKEN = "_À vérifier (illisibles)"
SCHEMES = {
    "style": "Par style  (Disco & Funk, Latino, Rap…)",
    "style_dec": "Par style, puis par décennie",
    "dec": "Par décennie  (Années 80, 90…)",
    "bpm": "Par tempo  (tranches de BPM)",
    "mine": "Garder mes dossiers actuels",
}


def family(text: str):
    t = plain(text)
    for n, r in _F:
        if t and r.search(t):
            return n
    return None


def decade(tr):
    y = tr.get("year")
    if not y:
        m = re.search(r"\bannees? (?:19|20)?(\d0)\b|\b(?:19|20)?(\d0) ?s\b", plain(tr["folder"].split("/")[-1]))
        if m:
            d = int(m[1] or m[2])
            y = (2000 if d < 30 else 1900) + d
    if not y:
        return None
    d = y // 10 * 10
    return f"Années {d % 100:02d}" if 1950 <= d < 2000 else ("Avant 1950" if d < 1950 else f"Années {d}")


def style(tr):
    """Style d'après le tag, sinon d'après le dossier où le morceau est déjà rangé."""
    if (tr.get("fix") or {}).get("style"):
        return tr["fix"]["style"]
    top = tr["folder"].split("/")[0]
    if top in NAMES:                                     # déjà rangé (par MixRanger ou à la main) : on n'y revient pas
        return top
    f = family(tr.get("genre", ""))
    if (tr.get("year") or 9999) < 1960 and f in (None, "Pop", "Variété française", "Rock & Metal", "Kitsch & Fêtes"):
        return "Rétro"
    if f and f != "Pop":
        return f
    for path in [tr["folder"], *tr.get("alt_folders", [])]:
        for part in reversed(path.split("/")):
            g = family(part)
            if g:
                return g
    return f


def bpm_range(tr):
    b = tr.get("bpm") or tr.get("tag_bpm")
    if not b:
        return None
    for lim, n in ((95, "078-094 BPM"), (105, "095-104 BPM"), (115, "105-114 BPM"), (122, "115-121 BPM"),
                   (127, "122-126 BPM"), (133, "127-132 BPM")):
        if b < lim:
            return n if b >= 78 else "Moins de 78 BPM"
    return "133 BPM et plus"


def inherit(groups):
    """Le morceau gardé récupère le style et l'année connus de ses doublons."""
    for g in groups:
        b = g["rows"][0]
        b["alt_folders"] = [r["folder"] for r in g["rows"][1:]]
        for k in ("genre", "year"):
            if not b.get(k) and not (b.get("fix") or {}).get(k):
                b[k] = next((r[k] for r in g["rows"] if r.get(k)), b.get(k))


def folder(tr, scheme) -> str:
    if tr.get("folder_user"):
        return tr["folder_user"]
    if tr.get("size") == 0 or (0 < tr.get("duration", 0) < 2):
        return TINY
    if tr.get("error"):
        return BROKEN
    if scheme == "mine":
        return tr["folder"]
    if scheme in ("style", "style_dec"):
        p = tr["folder"].split("/")
        if p[0] in NAMES and len(p) > 1 and not re.match(r"(Années \d+|Avant 1950)$", p[1]):
            return tr["folder"]                          # sous-dossier choisi : Rétro/Musette & Bal…
        if tr.get("duration", 0) >= 900 and style(tr) not in ("Jazz & Lounge", "Films & Génériques", "Classique"):
            return MIXES
    if scheme == "style":
        return style(tr) or TODO
    if scheme == "dec":
        return decade(tr) or TODO
    if scheme == "bpm":
        return bpm_range(tr) or TODO
    s, d = style(tr), decade(tr)
    return f"{s}/{d}" if s and d else s or TODO


def clean_folder(s: str) -> str:
    return "/".join(safe(x, 100) for x in re.split(r"[/>]", s or "") if x.strip(" .")) 
