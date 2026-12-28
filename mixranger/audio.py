"""Analyse du son : BPM, tonalité (moteur de MixApp), vraie qualité, volume, silence, empreinte."""
from __future__ import annotations
import os
import subprocess
import sys
import tempfile

import numpy as np
import soundfile as sf
import soxr
from . import analysis as A

MAX_S = 900


def cutoff(x: np.ndarray, sr: int):
    """Fréquence où l'aigu est coupé net par une compression MP3, ou None (pas de coupure nette)."""
    n = 4096
    if sr < 44100 or len(x) < n * 40:
        return None
    pos = np.linspace(len(x) * .1, len(x) * .9 - n, 400).astype(int)
    fr = np.stack([x[p:p + n] for p in pos]) * np.hanning(n)
    P = np.abs(np.fft.rfft(fr, axis=1)) ** 2
    e = P.sum(1)
    P = P[e >= np.median(e)]                       # les passages forts seulement
    db = 10 * np.log10(P.mean(0) + 1e-12)
    f = np.fft.rfftfreq(n, 1 / sr)
    w = max(1, int(300 / (f[1])))
    db = np.convolve(db, np.ones(w) / w, "same")
    k = int(500 / f[1])
    ref = db[np.searchsorted(f, 2000):np.searchsorted(f, 8000)].mean()
    db = np.maximum(db, ref - 75)                  # bruit de quantification : ignoré
    lo, hi = np.searchsorted(f, 10000), np.searchsorted(f, min(20900, sr / 2 - 700))
    drop = db[lo - k:hi - k] - db[lo + k:hi + k]
    hit = np.flatnonzero(drop >= 18)
    if not len(hit):
        return None
    i = hit[0] + int(np.argmax(drop[hit[0]:hit[0] + 2 * k]))   # la première chute nette
    above = db[lo + i + k:np.searchsorted(f, sr / 2 - 500)]
    # une vraie coupure : presque plus rien au-dessus (un disque ancien, lui, baisse en pente douce)
    return float(f[lo + i]) if len(above) and above.max() < db[lo + i - k] - 15 else None


def real_kbps(cut):
    """Débit d'origine probable d'après la coupure (repères de l'encodeur LAME)."""
    if cut is None:
        return None
    for lim, k in ((11800, 64), (15300, 96), (16700, 128), (17900, 160), (19200, 192), (19900, 256)):
        if cut < lim:
            return k
    return 320


def envelope(x, sr):
    """Empreinte : volume du grave et de l'aigu, 4 fois par seconde."""
    h = sr // 4
    n = len(x) // h
    if n < 40:
        return None
    y = x[:n * h].reshape(n, h)
    hi = np.diff(y, axis=1)
    e = np.stack([(y ** 2).mean(1), (hi ** 2).mean(1)])
    return (10 * np.log10(e + 1e-7)).astype(np.float32)


def similar(a, b) -> float:
    """Ressemblance de deux empreintes (1 = même enregistrement), décalage de ±3 s accepté."""
    best = -1.0
    for lag in range(-12, 13):
        u, v = (a[:, lag:], b) if lag >= 0 else (a, b[:, -lag:])
        n = min(u.shape[1], v.shape[1])
        if n < 40:
            continue
        r = []
        for i in range(2):
            p, q = u[i, :n] - u[i, :n].mean(), v[i, :n] - v[i, :n].mean()
            d = np.sqrt((p * p).sum() * (q * q).sum())
            r.append((p * q).sum() / d if d > 1e-6 else 0)
        best = max(best, min(r))
    return float(best)


def _blocks(path):
    """Lit tant que c'est lisible : des octets parasites en fin de fichier ne condamnent pas un morceau."""
    out = []
    with sf.SoundFile(path) as f:
        while True:
            try:
                b = f.read(f.samplerate * 5, dtype="float32", always_2d=True)
            except Exception:
                break
            if not len(b):
                break
            out.append(b)
        return (np.concatenate(out) if out else np.zeros((0, 1), "float32")), f.samplerate


def load(path, duration=0):
    err = None
    try:
        x, sr = _blocks(path)
        if len(x) >= sr * min(20, .5 * duration) and len(x):
            return x, sr
    except Exception as e:
        err = e
    if sys.platform == "darwin":                         # second avis : le décodeur du Mac
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "a.wav")
            r = subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16", path, w], capture_output=True, timeout=180)
            if r.returncode == 0 and os.path.exists(w):
                x, sr = _blocks(w)
                if len(x) >= sr:
                    return x, sr
    raise ValueError(str(err or "son illisible"))


def analyze(path: str, duration=0) -> dict:
    x, sr = load(path, duration)
    if not len(x):
        raise ValueError("fichier audio vide")
    m = x.mean(axis=1)
    peak = float(np.abs(x).max())
    out = {"cutoff": cutoff(m, sr), "peak": round(peak, 3)}
    h = sr // 10
    lv = 10 * np.log10((m[:len(m) // h * h].reshape(-1, h) ** 2).mean(1) + 1e-10)
    loud = lv[lv > lv.max() - 20] if len(lv) else np.array([-99.])
    out["loud"] = round(float(10 * np.log10(np.mean(10 ** (loud / 10)))), 1)
    on = np.flatnonzero(lv > -50)
    out["silence_start"] = round(float(on[0] / 10), 1) if len(on) else None
    out["silence_end"] = round(float((len(lv) - 1 - on[-1]) / 10), 1) if len(on) else None
    y = soxr.resample(m, sr, A.SR, quality="HQ").astype(np.float32) if sr != A.SR else m
    out["env"] = envelope(y, A.SR)
    if 20 <= len(y) / A.SR <= MAX_S and len(on):
        # 3 minutes au milieu du morceau : largement assez, et deux fois plus rapide
        k = max(0, (len(y) - 180 * A.SR) // 2)
        z = y[k:k + 180 * A.SR]
        out["bpm"] = A.detect_tempo(z)[0]
        pc, minor, _ = A.detect_key(z)
        out["camelot"], out["key"] = A.camelot(pc, minor), A.key_label(pc, minor)
    return out
