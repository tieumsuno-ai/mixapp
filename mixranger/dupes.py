"""Doublons : retrouve les copies d'un même enregistrement et désigne la meilleure."""
from __future__ import annotations
from collections import defaultdict
from .audio import real_kbps, similar
from .names import full_title, main_artist
from .scan import audio_id

LOSSLESS = {".wav", ".aif", ".aiff", ".flac"}


def quality(tr) -> int:
    """Débit réel estimé : un « 320 » fabriqué à partir d'un 128 compte pour 128."""
    k = 1000 if tr["ext"].lower() in LOSSLESS else tr["kbps"]
    r = real_kbps(tr.get("cutoff"))
    if fake(tr):
        return min(k, r)
    return k


def fake(tr) -> bool:
    r = real_kbps(tr.get("cutoff"))
    k = 1000 if tr["ext"].lower() in LOSSLESS else tr["kbps"]
    return bool(r and r <= 160 and k >= 250)


def score(tr):
    tags = sum(bool(tr.get(k)) for k in ("artist", "title", "genre", "year"))
    # à qualité équivalente (à 10 kb/s près), on garde celui qui a tes points cue
    return (not tr["error"], quality(tr) // 32, tr["cues"] > 0, tr["cues"], tags,
            round(tr["duration"]), -len(tr["stem"]), tr["path"])


def why(best, other) -> str:
    q1, q2 = quality(best), quality(other)
    if other["error"]:
        return "l'autre est illisible"
    if q1 // 32 != q2 // 32:
        t = "sans perte" if best["ext"].lower() in LOSSLESS else f"{q1} kb/s"
        return f"meilleur son ({t} contre {q2}{' réels' if fake(other) else ''} kb/s)"
    if best["cues"] > other["cues"]:
        return "même son, avec tes points cue"
    if best["audio_id"] == other["audio_id"]:
        return "copies identiques, noms ou tags plus complets"
    return "qualité égale, tags plus complets"


def find(tracks: list[dict], same_folder=False) -> list[dict]:
    """[{rows (meilleur d'abord), sure, kind, reason}]. sure = suppression proposée d'office."""
    parent = {t["path"]: t["path"] for t in tracks}
    by = {t["path"]: t for t in tracks}
    link = {}

    def root(p):
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    def join(a, b, kind):
        ra, rb = root(a["path"]), root(b["path"])
        if ra != rb:
            parent[rb] = ra
        link.setdefault(frozenset((a["path"], b["path"])), kind)

    fold = lambda t: t["folder"] if same_folder else ""
    # 1. même son à l'octet près (vérifié sur tout le fichier)
    g = defaultdict(list)
    for t in tracks:
        g[(fold(t), t["audio_id"])].append(t)
    for rows in g.values():
        if len(rows) > 1:
            h = defaultdict(list)
            for t in rows:
                try:
                    h[audio_id(t["path"], full=True)].append(t)
                except OSError:
                    pass
            for same in h.values():
                for o in same[1:]:
                    join(same[0], o, "exact")
    # 2. même artiste, même titre, même version, même durée
    ok = [t for t in tracks if not t["error"] and t["duration"] > 0]
    g = defaultdict(list)
    for t in ok:
        ft = full_title(t["new_title"])
        if ft:
            g[(fold(t), ft)].append(t)
    for rows in g.values():
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                if abs(a["duration"] - b["duration"]) > 4 or root(a["path"]) == root(b["path"]):
                    continue
                x, y = main_artist(a["new_artist"]), main_artist(b["new_artist"])
                named = x == y and x
                s = similar(a["env"], b["env"]) if a.get("env") is not None and b.get("env") is not None else None
                if s is not None and s >= .9:
                    join(a, b, "titre")
                elif named and s is None:
                    join(a, b, "titre?")          # son pas encore comparé
                elif named and s >= .6:
                    join(a, b, "titre?")
    # 3. même enregistrement sous des noms différents
    g = defaultdict(list)
    for t in ok:
        if t.get("env") is not None:
            for k in (0, 1):
                g[(fold(t), int(t["duration"] // 2) + k)].append(t)
    for rows in g.values():
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                if abs(a["duration"] - b["duration"]) <= 2 and root(a["path"]) != root(b["path"]) \
                        and (a.get("bpm") is None or b.get("bpm") is None or abs(a["bpm"] - b["bpm"]) < 1) \
                        and similar(a["env"], b["env"]) >= .96:
                    join(a, b, "son")
    groups = defaultdict(list)
    for p in parent:
        groups[root(p)].append(by[p])
    out = []
    for rows in groups.values():
        if len(rows) < 2:
            continue
        rows.sort(key=score, reverse=True)
        ps = {r["path"] for r in rows}
        kinds = {k for pair, k in link.items() if pair <= ps}
        worst = "son" if "son" in kinds else "titre?" if "titre?" in kinds else "titre" if "titre" in kinds else "exact"
        out.append(dict(rows=rows, kind=worst, sure=worst in ("exact", "titre"), reason=why(rows[0], rows[1]),
                        label={"exact": "Copies identiques", "titre": "Même enregistrement",
                               "titre?": "Même titre : à écouter", "son": "Noms différents : à écouter"}[worst]))
    out.sort(key=lambda d: (not d["sure"], full_title(d["rows"][0]["new_title"])))
    return out
