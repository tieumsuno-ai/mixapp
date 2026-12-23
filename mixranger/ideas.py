"""Idées et améliorations, calculées sur la bibliothèque. Chaque idée pointe vers ses morceaux."""
from __future__ import annotations
from collections import Counter, defaultdict
import statistics as st
from . import classify
from .audio import real_kbps
from .dupes import LOSSLESS, fake, quality
from .names import base_title, full_title, main_artist


def mmss(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def build(tracks, removed: set) -> list[dict]:
    T = [t for t in tracks if t["path"] not in removed]
    good = [t for t in T if not t["error"]]
    out = []

    def add(title, text, rows, level="idée", always=False):
        if rows or always:
            out.append(dict(title=title, text=text, rows=rows, level=level))

    s = lambda n: "s" if n > 1 else ""
    r = [t for t in T if t["error"]]
    add(f"{len(r)} fichier{s(len(r))} illisible{s(len(r))}",
        "À retélécharger : risque de plantage ou de silence en pleine soirée.", r, "urgent")
    r = [t for t in good if fake(t)]
    add(f"{len(r)} faux « 320 kb/s »",
        "Le fichier annonce une haute qualité, mais l'aigu est coupé comme dans un MP3 à 128 ou 160 kb/s. "
        "Ça s'entend sur une grosse sono. À racheter ou retélécharger en priorité.", r, "urgent")
    r = [t for t in good if t["ext"].lower() not in LOSSLESS and not fake(t) and quality(t) < 192]
    add(f"{len(r)} morceau{'x' if len(r) > 1 else ''} sous 192 kb/s",
        "Correct à la maison, faible devant 100 personnes. Commence par ceux que tu joues le plus.", r, "urgent")
    lo = [t for t in good if t.get("loud") is not None]
    if len(lo) > 8:
        med = st.median(t["loud"] for t in lo)
        r = sorted((t for t in lo if t["loud"] < med - 6), key=lambda t: t["loud"])
        add(f"{len(r)} morceau{'x' if len(r) > 1 else ''} nettement moins fort{s(len(r))} que les autres",
            "Active l'auto-gain dans les réglages de Serato, sinon le volume va chuter à l'enchaînement.", r)
    r = [t for t in good if (t.get("silence_start") or 0) >= 2]
    add(f"{len(r)} morceau{'x' if len(r) > 1 else ''} avec un blanc au début",
        "Plus de 2 secondes de silence. Pose un point cue sur le premier son dans Serato.", r)
    r = [t for t in good if not t["new_artist"]]
    add(f"{len(r)} morceau{'x' if len(r) > 1 else ''} sans artiste",
        "Ni les tags ni le nom du fichier ne le donnent. Écris-le toi-même dans l'onglet Noms.", r)
    r = [t for t in good if classify.style(t) is None]
    add(f"{len(r)} morceau{'x' if len(r) > 1 else ''} sans style",
        "Direction « À classer ». Tu peux les ranger par lot dans l'onglet Dossiers Serato.", r)
    r = [t for t in good if classify.decade(t) is None]
    add(f"{len(r)} morceau{'x' if len(r) > 1 else ''} sans année",
        "Impossible de les classer par décennie. Attention aussi aux compilations : leur année est souvent "
        "celle du disque, pas celle du titre.", r)
    g = defaultdict(list)
    for t in good:
        if t["new_artist"]:
            g[(main_artist(t["new_artist"]), base_title(t["new_title"]))].append(t)
    r = [t for rows in g.values() if len({full_title(x["new_title"]) for x in rows}) > 1 for t in rows]
    add(f"{sum(1 for v in g.values() if len({full_title(x['new_title']) for x in v}) > 1)} titre(s) en plusieurs versions",
        "Radio, extended, remix… Ce ne sont pas des doublons, je n'y touche pas. Pour mixer, garde l'extended ; "
        "pour les demandes du public, la version radio.", r)
    b = [t for t in good if t.get("bpm")]
    if len(b) >= 30:
        n = len(b)
        zone = [t for t in b if 100 <= t["bpm"] < 116]
        if len(zone) < n * .08:
            add(f"Peu de morceaux entre 100 et 115 BPM ({len(zone)} sur {n})",
                "C'est le palier qui relie le début de soirée au dancefloor. Disco, funk et latino le comblent bien.",
                zone, always=True)
        cam = Counter(t["camelot"] for t in b if t.get("camelot"))
        k, c = cam.most_common(1)[0]
        add(f"{c} morceaux dans la même tonalité ({k})",
            "L'enchaînement est harmonieux à coup sûr. Fais-en une crate « joker » pour les longs mix.",
            sorted((t for t in b if t.get("camelot") == k), key=lambda t: t["bpm"]))
    if len(good) >= 30:
        c = Counter(classify.style(t) for t in good)
        thin = [n for n in ("Disco & Funk", "Latino", "Slows & Ballades", "Variété française", "Rock & Metal",
                            "Zouk & Antilles") if c.get(n, 0) < 10]
        if thin:
            add("Styles peu fournis : " + ", ".join(thin),
                "Moins de 10 titres dans ces styles, souvent demandés en mariage et en anniversaire.",
                [t for t in good if classify.style(t) in thin], always=True)
    r = [t for t in good if t["duration"] > 900]
    add(f"{len(r)} fichier{s(len(r))} de plus de 15 minutes",
        "Des mix entiers, sans doute. Range-les à part : ils servent de secours si tu dois quitter les platines.", r)
    return out
