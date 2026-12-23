"""Priorité des fils de calcul de fond (analyse, temps forts, pochettes).

Sur Mac, la « qualité de service » d'un fil dit au système à quel point il
est pressé : « utilitaire » pour le travail de fond (le Mac reste fluide, sans
que le calcul soit mis à l'arrêt), « initié par l'utilisateur » quand le
résultat est attendu tout de suite (morceau « À suivre »). Sur Windows et
Linux, on règle simplement la priorité du fil."""

import os
import sys

_MAC = {"fond": 0x11, "presse": 0x19}           # QOS_CLASS_UTILITY, QOS_CLASS_USER_INITIATED
_WIN = {"fond": -1, "presse": 0}                # THREAD_PRIORITY_BELOW_NORMAL, NORMAL
_NIX = {"fond": 10, "presse": 0}


def set_level(level: str = "fond"):
    try:
        if sys.platform == "darwin":
            import ctypes
            lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            lib.pthread_set_qos_class_self_np(_MAC[level], 0)
        elif sys.platform.startswith("win"):
            import ctypes
            k = ctypes.windll.kernel32
            k.SetThreadPriority(k.GetCurrentThread(), _WIN[level])
        else:
            import threading
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), _NIX[level])
    except Exception:
        pass


def ram_gb() -> float | None:
    """Mémoire de l'ordinateur, en Go (None si inconnue)."""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class St(ctypes.Structure):
                _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong)] + \
                    [(n, ctypes.c_ulonglong) for n in ("total", "avail", "pt", "pa", "vt", "va", "ve")]
            s = St()
            s.len = ctypes.sizeof(St)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
                return None
            return s.total / 2 ** 30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except Exception:
        return None


def prep_workers() -> int:
    """Morceaux préparés en même temps : selon les cœurs, et selon la mémoire
    (environ 1 Go par morceau, en laissant 4 Go au système et aux autres applis)."""
    n = min(6, (os.cpu_count() or 2) - 2)
    gb = ram_gb()
    if gb:
        n = min(n, int(round(gb)) - 4)
    return max(1, n)


class Awake:
    """Empêche la mise en veille automatique pendant un long calcul (l'écran peut
    s'éteindre). À utiliser avec `with`, dans le fil qui fait le travail."""

    def __enter__(self):
        self.p = None
        try:
            if sys.platform == "darwin":
                import subprocess
                self.p = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])
            elif sys.platform.startswith("win"):
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        except Exception:
            pass
        return self

    def __exit__(self, *a):
        try:
            if self.p:
                self.p.terminate()
                self.p.wait(2)
            elif sys.platform.startswith("win"):
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        except Exception:
            pass


def background():
    set_level("fond")
