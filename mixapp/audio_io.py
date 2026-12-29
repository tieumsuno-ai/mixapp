"""Lecture des fichiers audio.

On utilise libsndfile (via soundfile, fourni tout compilé pour Mac et Windows)
et non le lecteur MP3 de pedalboard : sur certains MP3 (beaucoup d'extended
mixes du commerce), ce dernier décale un canal de plusieurs centaines de
millisecondes par rapport à l'autre, ce qui donne un son « en écho ».
"""

from __future__ import annotations

import numpy as np
import soundfile as sf
import soxr


def _salvage(path: str):
    """Beaucoup de vieux MP3 finissent par quelques octets parasites : on garde
    tout ce qui se lit avant, au lieu de refuser le morceau entier."""
    out = []
    with sf.SoundFile(path) as f:
        rate = f.samplerate
        while True:
            try:
                b = f.read(rate * 5, dtype="float32", always_2d=True)
            except Exception:
                break
            if not len(b):
                break
            out.append(b)
    x = np.concatenate(out) if out else np.zeros((0, 1), np.float32)
    if len(x) < rate * 20:
        raise ValueError("fichier audio illisible")
    return x, rate


def read(path: str, sr: int) -> np.ndarray:
    """Renvoie l'audio (échantillons, canaux) en float32 à la fréquence `sr`."""
    try:
        x, file_sr = sf.read(path, dtype="float32", always_2d=True)
    except Exception:
        x, file_sr = _salvage(path)
    if file_sr != sr:
        x = soxr.resample(x, file_sr, sr, quality="HQ").astype(np.float32)
    return np.ascontiguousarray(x)


def read_stereo(path: str, sr: int) -> np.ndarray:
    x = read(path, sr)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    return np.ascontiguousarray(x[:, :2])


def read_mono(path: str, sr: int) -> np.ndarray:
    return read(path, sr).mean(axis=1).astype(np.float32)
