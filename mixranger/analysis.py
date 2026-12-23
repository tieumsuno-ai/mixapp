"""BPM et tonalité (Camelot) : moteur repris de MixApp.

Tout est calculé une seule fois par morceau puis stocké en base.
Bibliothèques : pedalboard (lecture MP3, Mac/Windows/Linux) et librosa.
"""

from __future__ import annotations

import librosa
import numpy as np

SR = 22050          # fréquence d'échantillonnage pour l'analyse (suffisant, 2x plus rapide)
HOP = 512
BPM_MIN, BPM_MAX = 78.0, 160.0   # plage « DJ » : 64 BPM -> 128, 180 -> 90

NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
NOTES_FR = ["Do", "Do#", "Ré", "Mib", "Mi", "Fa", "Fa#", "Sol", "Lab", "La", "Sib", "Si"]

# Profils de tonalité de Krumhansl-Kessler (majeur / mineur). Testés contre
# ceux de Temperley et d'EDMA sur de vrais morceaux de soirée : les plus justes.
_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


# ---------------------------------------------------------------- utilitaires

def camelot(pitch_class: int, minor: bool) -> str:
    fifths = (pitch_class * 7) % 12
    if minor:
        return f"{(fifths + 4) % 12 + 1}A"
    return f"{(fifths + 7) % 12 + 1}B"


def key_label(pitch_class: int, minor: bool) -> str:
    return NOTES[pitch_class] + ("m" if minor else "")


def camelot_neighbors(code: str) -> set[str]:
    """Tonalités compatibles : même code, ±1, et relative majeur/mineur."""
    n, letter = int(code[:-1]), code[-1]
    other = "B" if letter == "A" else "A"
    return {code, f"{(n % 12) + 1}{letter}", f"{((n - 2) % 12) + 1}{letter}", f"{n}{other}"}


# ---------------------------------------------------------------- tempo

def _fold_bpm(bpm: float) -> float:
    while bpm < BPM_MIN:
        bpm *= 2
    while bpm >= BPM_MAX:
        bpm /= 2
    return bpm


TEMPO_HOP = 256   # ~11,6 ms de résolution pour caler la grille
ONSET_LATENCY = 0.014
KEY_SR = 11025


def _grid_scores(env: np.ndarray, frames_per_sec: float, bpms: np.ndarray, n_phase: int = 48):
    """Pour chaque tempo candidat : meilleur score de grille et phase associée.

    Le score est la force d'attaque moyenne lue sur une grille régulière.
    Une grille au bon tempo et à la bonne phase tombe sur toutes les attaques
    (kicks, caisses claires) ; un tempo double tombe aussi entre les temps,
    un demi-tempo en rate la moitié : leur moyenne est plus faible.
    """
    idx = np.arange(len(env))
    best_score = np.empty(len(bpms))
    best_phase = np.empty(len(bpms))
    for i, bpm in enumerate(bpms):
        period = frames_per_sec * 60.0 / bpm
        phases = np.linspace(0, period, n_phase, endpoint=False)
        k = np.arange(int((len(env) - period) / period))
        pos = phases[:, None] + k[None, :] * period
        vals = np.interp(pos.ravel(), idx, env).reshape(pos.shape)
        s = vals.mean(axis=1)
        j = int(np.argmax(s))
        best_score[i], best_phase[i] = s[j], phases[j]
    return best_score, best_phase


def detect_tempo(y: np.ndarray, sr: int = SR):
    """Renvoie (bpm, first_beat, beat_times) avec une grille à tempo constant.

    Recherche en deux passes (grossière sur 78–160 BPM, puis fine à 0,01 BPM)
    du tempo et de la phase qui alignent le mieux une grille régulière sur les
    attaques du morceau. Pas de numba : fonctionne pareil sur Mac et Windows.
    """
    def _norm(e):
        e = np.maximum(e - np.median(e), 0)
        return e / e.max() if e.max() > 0 else e

    # Attaques sur tout le spectre + attaques dans le grave (kick, basse).
    # Le grave compte double : sinon la grille se cale sur les charleys,
    # qui tombent souvent sur les contretemps en house.
    env_all = _norm(librosa.onset.onset_strength(y=y, sr=sr, hop_length=TEMPO_HOP))
    mel_low = librosa.feature.melspectrogram(y=y, sr=sr, hop_length=TEMPO_HOP,
                                             n_mels=16, fmax=180)
    env_low = _norm(librosa.onset.onset_strength(S=librosa.power_to_db(mel_low), sr=sr,
                                                 hop_length=TEMPO_HOP))
    env = env_all + 2 * env_low
    if env.max() <= 0:
        return 120.0, 0.0, np.array([])
    env /= env.max()
    fps = sr / TEMPO_HOP

    # Passe grossière (pas de 0,5 BPM) sur des fenêtres de 20 s : sur tout un
    # morceau long, une grille fausse de 0,25 BPM dériverait de plus d'un temps.
    coarse = np.arange(BPM_MIN, BPM_MAX, 0.5)
    win = int(20 * fps)
    starts = range(0, max(1, len(env) - win + 1), win) if len(env) > win else [0]
    sc = np.mean([_grid_scores(env[s:s + win], fps, coarse, n_phase=24)[0] for s in starts],
                 axis=0)
    b0 = coarse[int(np.argmax(sc))]
    fine = np.arange(b0 - 0.6, b0 + 0.6, 0.01)
    sc, ph = _grid_scores(env, fps, fine, n_phase=64)
    j = int(np.argmax(sc))
    bpm = float(fine[j])
    # Précision au centième : un arrondi à l'entier ferait dériver la grille de
    # plusieurs dizaines de ms sur un morceau de 4 minutes (l'affichage arrondit).
    bpm = round(bpm, 2)
    period = 60.0 / bpm
    # La courbe d'attaques réagit ~14 ms après le début réel du son (mesuré)
    first = ph[j] / fps - ONSET_LATENCY
    # Un kick tout au début du fichier : ne pas renvoyer la grille au temps suivant
    first = max(first, 0.0) if first > -0.03 else first % period
    # Premier temps réellement audible (ignore le silence de début)
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    t_rms = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=HOP)
    audible = t_rms[np.argmax(rms > rms.max() * 0.05)] if rms.max() > 0 else 0.0
    while first + period * 0.5 < audible:
        first += period
    grid = np.arange(first, len(y) / sr, period)
    return round(bpm, 1), float(first), grid


# ---------------------------------------------------------------- tonalité

def harmonic_part(y: np.ndarray, sr: int = SR) -> np.ndarray:
    """Partie harmonique (voix, accords, mélodie) sans la batterie, à 11 kHz.

    11 kHz suffisent pour les notes (jusqu'à Do8) : analyse 3x plus rapide.
    """
    y = librosa.resample(y, orig_sr=sr, target_sr=KEY_SR)
    return librosa.effects.harmonic(y, margin=4, n_fft=1024)


def detect_key(y: np.ndarray, sr: int = SR, yh: np.ndarray | None = None):
    """Renvoie (pitch_class, minor, confiance)."""
    if yh is None:
        yh = harmonic_part(y, sr)
    sr = KEY_SR
    # 2) chroma NON normalisé par trame : les passages sans notes (kick seul,
    #    silences) pèsent peu ; on ignore l'extrême grave (< Do2) où sonne le kick
    chroma = librosa.feature.chroma_cqt(y=yh, sr=sr, hop_length=HOP * 2, norm=None,
                                        fmin=librosa.note_to_hz("C2"), n_octaves=6)
    profile = chroma.mean(axis=1)
    best = (-2.0, 0, False)
    scores = []
    for pc in range(12):
        for minor, tmpl in ((False, _MAJOR), (True, _MINOR)):
            r = np.corrcoef(profile, np.roll(tmpl, pc))[0, 1]
            scores.append(r)
            if r > best[0]:
                best = (r, pc, minor)
    scores.sort(reverse=True)
    confidence = float(scores[0] - scores[1])
    return best[1], best[2], confidence


