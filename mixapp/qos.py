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


def background():
    set_level("fond")
