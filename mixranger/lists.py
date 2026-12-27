"""Listes de clients : lecture d'une playlist, comparaison avec la bibliothèque, préparation de la soirée."""
from __future__ import annotations
import csv
import json
import os
import re
import struct
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

from . import names, online, plan
from .scan import data_dir

HAVE, MAYBE, MISS = "Je l'ai", "À vérifier", "À trouver"
# versions qui ne remplacent pas l'original
OTHER = re.compile(r"\b(remix|rmx|live|acoustic|acoustique|instrumental|karaoke|a ?cap+ella|cover|reprise|bootleg|mashup|rework|unplugged|piano version|sped up|slowed)\b")


PROMPT = ("Voici la liste de morceaux d'un client pour sa soirée (message en vrac ou capture d'écran). Recopie chaque titre demandé, un par ligne, "
          "sous la forme « Artiste - Titre », bien orthographié, dans l'ordre. N'ajoute aucun morceau, ni numéro, ni commentaire.")


def _text(raw: bytes) -> str:
    for e in ("utf-8-sig", "utf-16") if raw[:2] not in (b"\xff\xfe", b"\xfe\xff") else ("utf-16",):
        try:
            return raw.decode(e)
        except UnicodeDecodeError:
            pass
    return raw.decode("cp1252", "replace")


def parse_text(s) -> list[dict]:
    out = []
    for l in s.splitlines():
        l = re.sub(r"^\s*(?:[-•*–—·▪►]+\s+|\d{1,3}\s*[.)\]:/-]+\s+)", "", l).strip(" \t\"“”")
        l = re.sub(r"\s*[\(\[]?\b\d{1,2}:\d{2}\b[\)\]]?\s*$", "", l)
        if len(names.plain(l)) < 2 or l.startswith("#") or re.match(r"https?://", l) or l.endswith(":"):
            continue
        if "\t" in l:
            p = [x.strip() for x in l.split("\t") if x.strip()]
            a, t = (p[0], p[1]) if len(p) > 1 else ("", p[0])
        else:
            m = re.match(r"^[«\"“](.+?)[»\"”]\s*(?:de|par|by|[-–—])\s+(.+)$", l) or re.match(r"^(.+?)\s+(?:par|by)\s+(.+)$", l)
            if m:
                a, t = m[2], m[1]
            else:
                a, t, _ = names.from_filename(re.sub(r"\s[–—]\s", " - ", l))
        out.append(dict(artist=names.nfc(a or "").strip(), title=names.nfc(t).strip()))
    return out


def parse_file(path) -> tuple[str, list[dict]]:
    p = Path(path)
    raw, ext = p.read_bytes(), p.suffix.lower()
    if ext in (".xml", ".nml"):
        if b"<!ENTITY" in raw:
            raise ValueError("Ce fichier XML n'est pas pris en charge.")
        r = ET.fromstring(raw)
        rows = [dict(artist=x.get("Artist") or "", title=x.get("Name") or "") for x in r.iter("TRACK") if x.get("Name")] or \
               [dict(artist=x.get("ARTIST") or "", title=x.get("TITLE") or "") for x in r.iter("ENTRY") if x.get("TITLE")]
        return p.stem, rows
    s = _text(raw)
    if ext in (".m3u", ".m3u8"):
        out, inf = [], None
        for l in s.splitlines():
            l = l.strip()
            if l.startswith("#EXTINF"):
                inf = l.split(",", 1)[-1]
            elif l and not l.startswith("#"):
                a, t, _ = names.from_filename(inf or Path(l.replace("\\", "/")).stem)
                out.append(dict(artist=a or "", title=t))
                inf = None
        return p.stem, out
    head = s.split("\n", 1)[0]
    d = max(";,\t", key=head.count)
    cols = [names.plain(c) for c in next(csv.reader([head.strip()], delimiter=d), [])]
    T = next((i for w in ("track name", "titre", "title", "name", "nom", "morceau", "track") for i, c in enumerate(cols) if c == w), None)
    A = next((i for w in ("artist name s", "artist name", "artist names", "artiste", "artist", "artists", "interprete") for i, c in enumerate(cols) if c == w), None)
    if T is not None and len(cols) > 1:
        out = []
        for r in list(csv.reader(s.splitlines(), delimiter=d))[1:]:
            if len(r) > T and r[T].strip():
                out.append(dict(artist=names.nfc(r[A]).strip() if A is not None and len(r) > A else "", title=names.nfc(r[T]).strip()))
        return p.stem, out
    return p.stem, parse_text(s)


def load():
    try:
        return json.loads((data_dir() / "listes.json").read_text(encoding="utf-8"))
    except Exception:
        return {"listes": {}, "choix": {}}


def save(d):
    p = data_dir() / "listes.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def key(x):
    return f"{names.plain(x['artist'])}|{names.full_title(x['title'])}"


class Index:
    """Bibliothèque prête à être comparée."""
    def __init__(self, tracks):
        self.t = defaultdict(list)
        self.w = defaultdict(set)
        self.by = {}
        for t in tracks:
            if t["error"]:
                continue
            b = names.base_title(t["new_title"]) or names.plain(t["new_title"])
            self.t[b].append(t)
            self.by.setdefault(t["audio_id"], t)
            for w in b.split() + ["^" + b[:3]]:          # le début du titre rattrape les fautes de frappe
                self.w[w].add(b)

    def near(self, b):
        """Titres identiques, puis titres à une faute de frappe près."""
        if b in self.t:
            yield b
        c = defaultdict(int)
        for w in b.split() + ["^" + b[:3]]:
            for x in self.w.get(w, ()):
                c[x] += 1
        for x in sorted(c, key=c.get, reverse=True)[:60] if len(b) > 4 else []:
            if x != b and online.difflib.SequenceMatcher(None, x, b).ratio() >= .87:
                yield x

    def compare(self, x, choices) -> tuple:
        """(verdict, morceau ou None, explication)"""
        c = choices.get(key(x))
        if c == "non":
            return MISS, None, "ton choix"
        if c and c in self.by:
            return HAVE, self.by[c], "ton choix"
        want = set(OTHER.findall(names.plain(x["title"])))
        best = None
        for b in self.near(names.base_title(x["title"]) or names.plain(x["title"])):
            exact = b == (names.base_title(x["title"]) or names.plain(x["title"]))
            for t in self.t[b]:
                got = set(OTHER.findall(names.plain(t["new_title"])))
                if not x["artist"] or not t["new_artist"]:
                    r = (2, "artiste non précisé" if not x["artist"] else "ton fichier n'a pas d'artiste")
                elif not online.artist_ok(x["artist"], t["new_artist"]):
                    r = (1, "même titre, autre artiste") if exact else None
                elif want != got:
                    r = (2, "autre version : " + ", ".join(sorted(got or want)))
                elif not exact:
                    r = (2, "titre très proche")
                else:
                    r = (4, "")
                if r:
                    s = (r[0], online.ratio(x["artist"], t["new_artist"]), t["ext"].lower() != ".m4a", t["kbps"])
                    if best is None or s > best[0]:
                        best = (s, t, r[1])
        if not best:
            return MISS, None, ""
        return (HAVE if best[0][0] == 4 else MAYBE), best[1], best[2]


# ---- Serato : une crate neuve, sans jamais toucher à l'existant
def serato_home(path):
    """(dossier _Serato_, racine du volume) pour un fichier audio."""
    m = re.match(r"^(/Volumes/[^/]+)/", path)
    if m and not os.path.samefile(m[1], "/"):
        return Path(m[1]) / "_Serato_", m[1]
    return Path.home() / "Music" / "_Serato_", "/"


def crate_bytes(paths, vol="/"):
    tag = lambda k, b: k + struct.pack(">I", len(b)) + b
    u = lambda s: s.encode("utf-16-be")
    out = tag(b"vrsn", u("1.0/Serato ScratchLive Crate"))
    for p in paths:
        out += tag(b"otrk", tag(b"ptrk", u(names.nfc(os.path.relpath(p, vol)))))
    return out


def write_crates(name, paths) -> list[str]:
    """Écrit la crate dans chaque bibliothèque Serato concernée. Un nom déjà pris est numéroté."""
    if plan.serato_running():
        raise RuntimeError("Ferme Serato, puis recommence : il découvrira la crate à son prochain démarrage.")
    vols = defaultdict(list)
    for p in paths:
        vols[serato_home(p)].append(p)
    done = []
    for (home, vol), ps in vols.items():
        if not home.is_dir():
            raise RuntimeError(f"Je ne trouve pas la bibliothèque Serato ({home}). Lance Serato une fois sur ce Mac.")
        d = home / "Subcrates"
        d.mkdir(exist_ok=True)
        s = names.safe(name, 120).replace("%%", "%")
        f, k = d / f"{s}.crate", 2
        while f.exists():
            f, k = d / f"{s} ({k}).crate", k + 1
        with open(f, "xb") as h:
            h.write(crate_bytes(ps, vol))
        done.append(f.stem)
    return done


def make_folder(name, tracks, parent, progress=None):
    """Dossier numéroté dans l'ordre de la liste : une playlist pour MixApp, une crate à glisser dans Serato."""
    base = os.path.join(parent, "Soirées MixRanger")
    d, k = os.path.join(base, names.safe(name)), 2
    while os.path.exists(d):
        d, k = os.path.join(base, f"{names.safe(name)} ({k})"), k + 1
    os.makedirs(d)
    n = max(2, len(str(len(tracks))))
    for i, t in enumerate(tracks, 1):
        plan.copy(t["path"], os.path.join(d, f"{i:0{n}d} - " + names.filename(t)))
        if progress:
            progress(i, len(tracks))
    return d
