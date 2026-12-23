"""« Ambiance » d'un morceau : ce que l'oreille ressent d'entraînant ou de posé,
mesuré indépendamment du volume auquel le fichier a été gravé.

Cinq mesures simples, prises sur trois extraits de 30 s (début, milieu, fin) :
  pulse  : régularité et force du battement (un beat de danse ≈ 1, un violon ≈ 0)
  attack : vigueur des attaques (percussions franches ou notes liées)
  bass   : part du grave (kick, basse) dans le son
  bright : part des aigus (charleys, synthés, guitares saturées)
  dense  : son plein et continu, ou au contraire aéré, avec des respirations
`energy()` les combine en une seule note de 0 (très calme) à 1 (à fond).

Rapide (moins d'une seconde par morceau) : pas besoin de refaire l'analyse du
tempo et de la tonalité des morceaux déjà connus.
"""

from __future__ import annotations

import sqlite3
import time

import numpy as np
from scipy.signal import stft

from .audio_io import read_mono

SR = 22050
HOP = 512
VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS vibe (
    track_id INTEGER PRIMARY KEY,
    mtime    REAL NOT NULL,       -- fichier mesuré (à refaire s'il change)
    version  INTEGER NOT NULL,
    pulse REAL, attack REAL, bass REAL, bright REAL, dense REAL, energy REAL
);
"""


def _excerpts(y: np.ndarray, sr: int, seconds: float = 30.0):
    n = int(seconds * sr)
    if len(y) <= 3 * n:
        return [y]
    # sans le tout début ni la toute fin (intros et outros souvent dépouillées)
    return [y[int(p * len(y)) - n // 2:int(p * len(y)) + n // 2] for p in (0.25, 0.5, 0.75)]


def _measure(y: np.ndarray, sr: int) -> dict | None:
    if len(y) < 4 * sr or float(np.abs(y).max()) < 1e-4:
        return None
    y = y / (np.sqrt(np.mean(y ** 2)) + 1e-9)              # même volume pour tous
    f, _t, Z = stft(y, sr, nperseg=2048, noverlap=2048 - HOP, boundary=None, padded=False)
    P = np.abs(Z) ** 2
    tot = P.sum() + 1e-12
    bass = float(P[(f >= 30) & (f < 150)].sum() / tot)
    bright = float(P[f >= 3000].sum() / tot)

    # attaques : hausse du niveau (en dB) dans 24 bandes, comme le ressent l'oreille
    edges = np.geomspace(40, 10000, 25)
    B = np.stack([P[(f >= a) & (f < b)].sum(0) if ((f >= a) & (f < b)).any() else P[np.argmin(np.abs(f - a))]
                  for a, b in zip(edges[:-1], edges[1:])])
    L = 10 * np.log10(B + B.max() * 1e-5)
    flux = np.maximum(np.diff(L, axis=1), 0).mean(0)
    fps = sr / HOP
    attack = float(np.percentile(flux, 95) - np.median(flux))

    # battement : autocorrélation de la courbe d'attaques entre 60 et 180 BPM
    e = flux - np.convolve(flux, np.ones(int(fps)) / int(fps), "same")
    F = np.fft.rfft(e, 2 * len(e))
    ac = np.fft.irfft(np.abs(F) ** 2)[:len(e)]
    ac /= ac[0] + 1e-12
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 60) + 1
    pulse = float(np.clip(ac[lo:hi].max(), 0, 1))

    # densité : écart entre passages forts et faibles, à l'échelle de 0,2 s
    lv = P.sum(0)
    k = max(1, int(0.2 * fps))
    lv = 10 * np.log10(np.convolve(lv, np.ones(k) / k, "valid") + 1e-9)
    dense = float(np.percentile(lv, 95) - np.percentile(lv, 10))
    return dict(pulse=pulse, attack=attack, bass=bass, bright=bright, dense=dense)


def _ramp(x, a, b):
    return float(np.clip((x - a) / (b - a), 0, 1))


def energy(m: dict) -> float:
    """0 = très calme … 1 = à fond."""
    bass = _ramp(m["bass"], 0.03, 0.35)
    # un battement régulier n'entraîne vraiment que porté par le grave (sinon : valse, boîte à musique)
    return round(0.38 * _ramp(m["pulse"], 0.10, 0.60) * (0.45 + 0.55 * bass)
                 + 0.20 * _ramp(m["attack"], 2.0, 9.0)
                 + 0.17 * bass
                 + 0.10 * _ramp(m["bright"], 0.005, 0.12)
                 + 0.15 * _ramp(-m["dense"], -16.0, -3.0), 3)


def measure(y: np.ndarray, sr: int = SR) -> dict | None:
    parts = [m for m in (_measure(x, sr) for x in _excerpts(y, sr)) if m]
    if not parts:
        return None
    m = {k: float(np.median([p[k] for p in parts])) for k in parts[0]}
    m["energy"] = energy(m)
    return m


# ------------------------------------------------------------------ enregistrement

def todo(conn: sqlite3.Connection, max_s: float) -> list[dict]:
    """Morceaux dont l'ambiance reste à mesurer (jamais ceux de plus de 10 min)."""
    conn.executescript(SCHEMA)
    return [dict(r) for r in conn.execute(
        "SELECT t.id, t.path, t.mtime FROM tracks t LEFT JOIN vibe v "
        "ON v.track_id = t.id AND v.mtime = t.mtime AND v.version = ? "
        "WHERE v.track_id IS NULL AND COALESCE(t.duration, 0) <= ?", (VERSION, max_s))]


def store(conn: sqlite3.Connection, r: dict, m: dict | None):
    m = m or {}                                   # illisible ou silence : noté, pour ne pas réessayer
    conn.execute("INSERT OR REPLACE INTO vibe VALUES (?,?,?,?,?,?,?,?,?)",
                 (r["id"], r["mtime"], VERSION, m.get("pulse"), m.get("attack"), m.get("bass"),
                  m.get("bright"), m.get("dense"), m.get("energy")))
    conn.commit()


def measure_file(path: str) -> dict | None:
    try:
        return measure(read_mono(path, SR))
    except Exception:
        return None


def measure_library(conn, max_s, progress=None, should_stop=None, wait=None):
    """Mesure tout ce qui manque, un morceau à la fois, en laissant souffler
    l'ordinateur (au plus la moitié d'un cœur)."""
    rows = todo(conn, max_s)
    for i, r in enumerate(rows, 1):
        if wait is not None:
            wait()
        if should_stop is not None and should_stop():
            return
        t0 = time.perf_counter()
        store(conn, r, measure_file(r["path"]))
        if progress:
            progress(i, len(rows))
        time.sleep(min(3.0, time.perf_counter() - t0))
