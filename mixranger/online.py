"""Vérification dans les catalogues publics : MusicBrainz, Deezer, iTunes.
Seuls l'artiste et le titre sont envoyés, jamais le son."""
from __future__ import annotations
import difflib
import json
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import names

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    CTX = ssl.create_default_context()
UA = "MixRanger/1.3 ( https://tieumsuno-ai.github.io/mixapp/ )"
NOW = time.localtime().tm_year
_gap = {"musicbrainz.org": 1.1, "itunes.apple.com": 3.1, "api.deezer.com": .12}
_next, _bad, _lock = {}, {}, threading.Lock()              # _bad : échecs de suite, repos jusqu'à


class Offline(Exception):
    pass


def get(url, raw=False, tries=2):
    """Une réponse JSON. Un service qui échoue trois fois de suite est laissé tranquille deux minutes."""
    host = urllib.parse.urlsplit(url).hostname
    n, until = _bad.get(host, (0, 0))
    if time.time() < until:
        raise Offline(f"{host} est saturé")
    try:
        d = _get(url, host, raw, tries)
        _bad.pop(host, None)
        return d
    except Offline:
        n = _bad.get(host, (0, 0))[0] + 1
        _bad[host] = (n, time.time() + 120 if n >= 3 else 0)
        raise


def _get(url, host, raw, tries):
    for i in range(tries):
        with _lock:                                      # chaque service a son rythme maximum
            w = max(0, _next.get(host, 0) - time.time())
            _next[host] = time.time() + w + _gap.get(host, 0)
        time.sleep(w)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=10, context=CTX) as r:
                b = r.read()
            if raw:
                return b
            d = json.loads(b.decode("utf-8"))
            if isinstance(d, dict) and (d.get("error") or {}) and isinstance(d["error"], dict) and d["error"].get("code") == 4:
                time.sleep(3)                            # quota Deezer
                continue
            return d
        except urllib.error.HTTPError as e:
            if e.code in (403, 429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(3)
                continue
            if e.code == 404:
                return {}
            raise Offline(f"{host} répond {e.code}")
        except (OSError, ValueError) as e:
            if i == tries - 1:
                raise Offline(f"{host} injoignable") from e
            time.sleep(1 + i)
    raise Offline(f"{host} trop sollicité")


def ratio(a, b):
    a, b = names.plain(a), names.plain(b)
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0


def artist_ok(a, b):
    """Même artiste, y compris « A feat. B » contre « A » ou « B & A »."""
    x, y = set(split_artists(a)), set(split_artists(b))
    return bool(x & y) or ratio(a, b) >= .86 or any(difflib.SequenceMatcher(None, i, j).ratio() >= .88 for i in x for j in y)


def split_artists(a):
    p = re.split(r"\s*(?:,|;|&|\bfeat\b\.?|\bfeaturing\b|\bft\b\.?|\bvs\b\.?|\bx\b|\+|/|\bet\b|\band\b|\bwith\b)\s*", a or "", flags=re.I)
    return [re.sub(r"^(the|les|la|le) ", "", names.plain(x)) for x in p if names.plain(x)] or [names.plain(a)]


def title_ok(a, b):
    x, y = names.base_title(a), names.base_title(b)
    return bool(x) and (x == y or difflib.SequenceMatcher(None, x, y).ratio() >= .88)


def _year(s):
    m = re.match(r"(\d{4})", str(s or ""))
    return int(m[1]) if m and 1920 <= int(m[1]) <= NOW + 1 else None


def bare(t):
    return re.sub(r"\s+", " ", re.sub(r"\([^)]*\)|\[[^\]]*\]|\bfeat\..*", " ", t or "", flags=re.I)).strip() or t


def deezer(a, t):
    q = f'artist:"{bare(a)}" track:"{bare(t)}"' if a else bare(t)
    rows = get("https://api.deezer.com/search?" + urllib.parse.urlencode({"q": q, "limit": 10})).get("data") or []
    if not rows and a:
        rows = get("https://api.deezer.com/search?" + urllib.parse.urlencode({"q": f"{bare(a)} {bare(t)}", "limit": 10})).get("data") or []
    out = []
    for x in rows:
        r = dict(src="Deezer", artist=names.nfc(x["artist"]["name"]), title=names.nfc(x.get("title") or ""), year=None, genre=None,
                 rank=x.get("rank") or 0, album=(x.get("album") or {}).get("id"), preview=x.get("preview"))
        if title_ok(t, r["title"]) and (not a or artist_ok(a, r["artist"])):
            out.append(r)
    return out


def deezer_album(i):
    d = get(f"https://api.deezer.com/album/{i}")
    g = ((d.get("genres") or {}).get("data") or [{}])[0].get("name")
    return _year(d.get("release_date")), g


def musicbrainz(a, t):
    esc = lambda s: re.sub(r'(["\\])', r"\\\1", s)
    q = f'recording:"{esc(bare(t))}"' + (f' AND artist:"{esc(re.split(r" feat| & |, ", bare(a))[0])}"' if a else "")
    out = []
    for x in get("https://musicbrainz.org/ws/2/recording?" + urllib.parse.urlencode({"query": q, "fmt": "json", "limit": 40})).get("recordings") or []:
        ar = "".join((c.get("name") or "") + (c.get("joinphrase") or "") for c in x.get("artist-credit") or [] if isinstance(c, dict))
        if int(x.get("score", 0)) >= 80 and title_ok(t, x.get("title", "")) and (not a or artist_ok(a, ar)):
            out.append(dict(src="MusicBrainz", artist=names.nfc(ar), title=names.nfc(x["title"]), year=_year(x.get("first-release-date")), genre=None,
                            n=len(x.get("releases") or [])))
    return out


def itunes(a, t):
    d = get("https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": f"{bare(a)} {bare(t)}".strip(), "entity": "song", "limit": 15, "country": "FR"}))
    return [dict(src="iTunes", artist=names.nfc(x.get("artistName", "")), title=names.nfc(x.get("trackName", "")), year=_year(x.get("releaseDate")),
                 genre=x.get("primaryGenreName")) for x in d.get("results") or []
            if title_ok(t, x.get("trackName", "")) and (not a or artist_ok(a, x.get("artistName", "")))]


def original_year(rows):
    """Année d'origine : la plus ancienne que confirment deux fiches (à un an près). (année, sûre ?)"""
    ys = sorted(r["year"] for r in rows if r.get("year"))
    for i, y in enumerate(ys):
        if i + 1 < len(ys) and ys[i + 1] - y <= 1:
            return y, True
    return (ys[0], False) if ys else (None, False)


def lookup(a, t):
    """Tout ce que disent les catalogues sur un morceau."""
    rows, ok, last = [], 0, None
    dz = []
    try:
        dz = deezer(a, t)
        ok += 1
        if dz:
            best = max(dz, key=lambda r: r["rank"])
            best["year"], best["genre"] = deezer_album(best["album"]) if best.get("album") else (None, None)
            dz.remove(best)
            dz.insert(0, best)
    except Offline as e:
        last = e
    rows += dz[:4]
    try:
        rows += sorted(musicbrainz(a, t), key=lambda r: (r["year"] or 9999, -r["n"]))[:8]
        ok += 1
    except Offline as e:
        last = e
    if not original_year(rows)[1] or not any(r.get("genre") for r in rows):
        try:
            rows += itunes(a, t)[:5]
            ok += 1
        except Offline as e:
            last = e
    if not ok:
        raise last or Offline("aucun catalogue joignable")
    y, sure = original_year(rows)
    return dict(rows=[{k: v for k, v in r.items() if k in ("src", "artist", "title", "year", "genre")} for r in rows], year=y, year_sure=sure,
                genre=next((r["genre"] for r in rows if r.get("genre")), None), full=ok >= 2)


def key(a, t):
    return f"1|{names.plain(a)}|{names.base_title(t)}"


def preview(a, t):
    """Adresse d'un extrait officiel de 30 secondes, ou None."""
    return next((r["preview"] for r in deezer(a, t) if r.get("preview")), None)


def deezer_playlist(url):
    """(nom, titres) d'une playlist ou d'un album Deezer public."""
    if not re.search(r"deezer\.com/(?:\w+/)?(playlist|album)/\d+", url):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15, context=CTX) as r:
                url = r.geturl()
        except OSError as e:
            raise Offline("ce lien Deezer ne répond pas") from e
    m = re.search(r"deezer\.com/(?:\w+/)?(playlist|album)/(\d+)", url)
    if not m:
        raise ValueError("Ce lien Deezer n'est pas une playlist ni un album.")
    d = get(f"https://api.deezer.com/{m[1]}/{m[2]}")
    if d.get("error") or not d.get("title"):
        raise ValueError("Playlist introuvable. Elle est peut-être privée : rends-la publique le temps de l'import.")
    out, i = [], 0
    while i < 5000:
        p = get(f"https://api.deezer.com/{m[1]}/{m[2]}/tracks?limit=100&index={i}")
        rows = p.get("data") or []
        out += [dict(artist=names.nfc((x.get("artist") or {}).get("name", "")), title=names.nfc(x.get("title", ""))) for x in rows]
        i += 100
        if not p.get("next") or not rows:
            break
    return names.nfc(d["title"]), out
