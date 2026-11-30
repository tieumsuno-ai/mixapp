"""MixApp — lecteur MP3 qui enchaîne les morceaux au tempo."""

import os
import sys
from pathlib import Path

__version__ = "0.4.0"
BUILD_DATE = ""          # renseignée par GitHub au moment de fabriquer les installateurs
try:
    from ._build import BUILD_DATE, VERSION as __version__  # noqa: F401
except ImportError:
    pass


def version_text() -> str:
    """« MixApp 0.4.49 · 28 nov. 2026 », ou « version de développement »."""
    if not BUILD_DATE:
        return "MixApp · version de développement"
    mois = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
    y, m, d = (int(x) for x in BUILD_DATE.split("-"))
    return f"MixApp {__version__} · {d} {mois[m - 1]} {y}"


def _user_cache_dir() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    elif sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "MixApp"


# Calcul numérique : un seul fil par bibliothèque. Sinon OpenBLAS / OpenMP
# gardent des fils qui « tournent à vide » en attendant du travail, et
# l'appli occupe plusieurs cœurs pour rien pendant la soirée.
for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
           "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_k, "1")
os.environ.setdefault("NUMBA_NUM_THREADS", "2")

# librosa compile certaines fonctions (numba) et garde le résultat en cache.
# Sans réglage, ce cache s'écrirait à côté du code, c'est-à-dire *dans*
# l'application installée (MixApp.app, Program Files…) : écriture refusée ou
# signature de l'appli abîmée. On le place dans le dossier de cache de l'utilisateur.
try:
    _numba_cache = _user_cache_dir() / "numba"
    _numba_cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("NUMBA_CACHE_DIR", str(_numba_cache))
except OSError:
    pass
