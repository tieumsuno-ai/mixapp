"""Priorité des fils de calcul « de fond » (analyse, temps forts, pochettes).

Sur Mac, un fil marqué « arrière-plan » passe sur les cœurs économes (puces
Apple) et cède toujours la place à ce que tu utilises : le Mac ne rame plus,
même pendant l'analyse d'une grosse bibliothèque. Sur Windows et Linux, on
baisse simplement la priorité du fil."""

import os
import sys


def background():
    try:
        if sys.platform == "darwin":
            import ctypes
            lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            QOS_CLASS_BACKGROUND = 0x09
            lib.pthread_set_qos_class_self_np(QOS_CLASS_BACKGROUND, 0)
        elif sys.platform.startswith("win"):
            import ctypes
            k = ctypes.windll.kernel32
            THREAD_MODE_BACKGROUND_BEGIN = 0x00010000
            if not k.SetThreadPriority(k.GetCurrentThread(), THREAD_MODE_BACKGROUND_BEGIN):
                k.SetThreadPriority(k.GetCurrentThread(), -2)        # THREAD_PRIORITY_LOWEST
        else:
            import threading
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
    except Exception:
        pass
