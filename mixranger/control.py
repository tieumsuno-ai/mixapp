"""Contrôle des morceaux : compare aux catalogues gratuits, propose des corrections, ne change rien tout seul."""
from __future__ import annotations
import csv
from concurrent.futures import ThreadPoolExecutor

from . import classify, names, online

STYLES = [f for f, _ in classify.FAMILIES]
FIELDS = (("artist", "Artiste"), ("title", "Titre"), ("year", "Année"), ("style", "Style"))


def current(t):
    return dict(artist=t["new_artist"], title=t["new_title"], year=t["year"], style=classify.style(t))


def _versions(s):
    import re
    return [m for m in re.findall(r"\(([^()]+)\)", s or "") if names.VERSION_WORDS.search(m)]


def from_catalogs(t, net):
    """Avis prudent : seulement ce que les fiches confirment."""
    c = current(t)
    out = dict(artist=None, title=None, year=None, style=None, conf="moyenne", why="")
    if not net or not net["rows"]:
        return None
    out["year"] = net["year"]
    out["year_sure"] = net["year_sure"]
    out["style"] = classify.family(net["genre"] or "")
    if out["style"] == "Pop" and c["style"]:             # « Pop » est trop vague pour contredire un classement
        out["style"] = None
    if not c["artist"]:
        a = {names.plain(r["artist"]) for r in net["rows"][:4]}
        out["artist"] = net["rows"][0]["artist"] if len(a) == 1 else None
    else:                                                 # orthographe : même nom à une faute près
        same = [r["artist"] for r in net["rows"] if online.ratio(r["artist"], c["artist"]) >= .8]
        if same and all(names.plain(s) != names.plain(c["artist"]) for s in same):
            out["artist"] = max(same, key=same.count)
    tl = [r["title"] for r in net["rows"] if "(" not in r["title"] and "[" not in r["title"] and " - " not in r["title"]]
    if tl and "(" not in c["title"] and names.plain(c["title"]) not in {names.plain(x) for x in tl}:
        b = max(tl, key=tl.count)
        if online.ratio(b, c["title"]) >= .8:
            out["title"] = b
    out["why"] = "catalogues : " + ", ".join(sorted({r["src"] for r in net["rows"]}))
    return out


def proposals(t, net, adv):
    """[{tr, field, old, new, on, conf, why}] : une ligne par champ à corriger."""
    a = adv or from_catalogs(t, net)
    if not a:
        return []
    c, out = current(t), []
    known = {r["year"] for r in (net or {}).get("rows", []) if r.get("year")}
    for f, _ in FIELDS:
        new, old = a.get(f), c[f]
        if not new or new == old or (f in ("artist", "title") and names.nfc(str(new)).casefold() == names.nfc(old or "").casefold() and (old or "").strip() and not old.isupper()):
            continue
        conf = a["conf"]
        if f in ("artist", "title"):
            if f == "title" and [names.plain(v) for v in _versions(old)] != [names.plain(v) for v in _versions(new)]:
                conf = "faible"                          # une version ne doit jamais disparaître en silence
            elif old and online.ratio(old, new) < .6 and not (f == "artist" and online.artist_ok(old, new)):
                conf = "faible"
        if f == "year":
            if adv:
                if known and all(abs(new - y) > 1 for y in known):
                    conf = "moyenne" if conf == "sure" else "faible"
            else:
                conf = "sure" if a.get("year_sure") else "moyenne"
            if old and abs(old - new) <= 1:
                continue                                 # un an d'écart : single contre album, sans importance
        if f == "style" and not adv:
            conf = "moyenne"
        if f in ("artist", "title") and not adv:
            conf = "moyenne"
        out.append(dict(tr=t, field=f, old=old, new=new, conf=conf, on=conf == "sure", why=a.get("why") or ""))
    return out


def run(job, cache, tracks):
    """Contrôle les morceaux. Renvoie (propositions, notes). Reprend où il s'était arrêté."""
    T = [t for t in tracks if not t["error"] and t["new_title"]]
    nets, notes = {}, []
    if T:
        fails = 0
        with ThreadPoolExecutor(3) as ex:
            def one(t):
                k = online.key(t["new_artist"], t["new_title"])
                r = cache.read("net", k)
                if r is None and not job.stop and fails < 6:
                    r = online.lookup(t["new_artist"], t["new_title"])
                    if r["full"]:
                        cache.write("net", k, r)
                return r

            fs = [(t, ex.submit(one, t)) for t in T]
            for i, (t, f) in enumerate(fs, 1):
                try:
                    nets[t["path"]] = f.result()
                    fails = 0
                except online.Offline as e:
                    fails += 1
                    if fails == 6:
                        notes.append(f"Catalogues arrêtés en route : {e}.")
                job.tick.emit(i, len(T), f"Catalogues en ligne : {i} sur {len(T)}")
    out = [x for t in T for x in proposals(t, nets.get(t["path"]), None)]
    rank = {"sure": 0, "moyenne": 1, "faible": 2}
    out.sort(key=lambda x: (rank[x["conf"]], names.plain(x["tr"]["new_artist"]), names.plain(x["tr"]["new_title"])))
    return out, notes


# ---- relecture par Claude, dans une conversation ordinaire : un fichier aller, un fichier retour
COLS = ["id", "fichier", "dossier", "artiste", "titre", "annee", "style", "indices"]


def export(path, tracks, cache=None):
    """Écrit le fichier à relire. « indices » : ce que les catalogues ont répondu, pour aider la relecture."""
    n = 0
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLS)
        for t in tracks:
            if t["error"]:
                continue
            c = current(t)
            net = cache.read("net", online.key(t["new_artist"], t["new_title"])) if cache else None
            tips = " / ".join(dict.fromkeys(f"{x['artist']} - {x['title']} ({x['year'] or '?'}{', ' + x['genre'] if x.get('genre') else ''})"
                                            for x in (net or {}).get("rows", [])[:5]))
            w.writerow([t["audio_id"], t["stem"], t["folder"], c["artist"], c["title"], c["year"] or "", c["style"] or "", tips])
            n += 1
    return n


PROMPT = f"""Voici le fichier CSV de mes morceaux de DJ (mariages, anniversaires, fêtes en France). Contrôle les colonnes artiste, titre, annee et style, puis rends-moi un fichier CSV corrigé : mêmes colonnes, séparées par des points-virgules, toutes les lignes, sans toucher à id, fichier et dossier.

- artiste, titre : orthographe officielle, accents et majuscules compris. Corrige fautes, inversions artiste/titre et résidus de téléchargement. Garde la version entre parenthèses (Extended Mix, Remix, nom du remixeur…). Invités dans l'artiste : « A feat. B ».
- annee : première sortie de la chanson par cet artiste, pas celle d'une compilation ou d'une réédition. Pour un remix, l'année du morceau d'origine.
- style : un seul, parmi {", ".join(STYLES)}.
- indices : réponses de catalogues en ligne, qui peuvent se tromper.

Si tu n'es pas sûr, laisse la valeur actuelle. Dis-moi à la fin combien de lignes tu as changées."""


def import_csv(path, tracks):
    raw = open(path, "rb").read()
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = raw.decode("cp1252", "replace")
    head = s.split("\n", 1)[0]
    rows = list(csv.DictReader(s.splitlines(), delimiter=max(";,\t", key=head.count)))
    if not rows or not {"id", "artiste", "titre"} <= set(rows[0]):
        raise ValueError("Ce fichier n'a pas les colonnes attendues (id, artiste, titre, annee, style).")
    by = {}
    for t in tracks:
        by.setdefault(t["audio_id"], []).append(t)
    out = []
    for r in rows:
        y = online._year((r.get("annee") or "").strip())
        st = (r.get("style") or "").strip()
        a = dict(artist=names.nfc(r["artiste"] or "").strip(), title=names.nfc(r["titre"] or "").strip(), year=y,
                 style=st if st in STYLES else classify.family(st), conf="sure", why="fichier corrigé")
        for t in by.get((r["id"] or "").strip(), []):
            out += proposals(t, None, a)
    return out
