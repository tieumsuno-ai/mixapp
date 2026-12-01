"""Diagnostic de consommation (raccourci ⌘⇧D / Ctrl+Maj+D).

Pendant 15 secondes, on regarde ce que fait chaque fil de l'appli (pile Python
relevée 50 fois par seconde), combien de redessins Qt ont lieu et sur quels
éléments, et le processeur pris par l'appli. Le résultat est un simple fichier
texte « MixApp-diagnostic.txt » dans Téléchargements, sans aucune donnée
personnelle à part les noms des morceaux en cours."""

import collections
import os
import platform
import sys
import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication

DURATION = 15.0
STEP = 0.02
IDLE = ("wait", "sleep", "select", "_wait_for_tstate_lock", "get", "accept", "recv",
        "read", "poll", "acquire", "_worker", "run_forever", "exec", "_poll")


class _Paints(QObject):
    def __init__(self):
        super().__init__()
        self.area = collections.Counter()
        self.count = collections.Counter()
        self.timers = collections.Counter()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Paint:
            r = ev.rect()
            k = f"{type(obj).__name__}:{obj.objectName()}"
            self.area[k] += r.width() * r.height()
            self.count[k] += 1
        elif t == QEvent.Timer:
            self.timers[f"{type(obj).__name__}:{obj.objectName()}"] += 1
        return False


def _where(frame):
    """Dernière fonction de MixApp dans la pile, et la fonction la plus profonde."""
    stack = traceback.extract_stack(frame)
    deep = stack[-1]
    mine = next((f for f in reversed(stack) if "mixapp" in f.filename.replace("\\", "/")), None)
    d = f"{Path(deep.filename).name}:{deep.lineno} {deep.name}"
    m = f"{Path(mine.filename).name}:{mine.lineno} {mine.name}" if mine else "—"
    src = (deep.line or "")
    if any(x in src for x in ("sleep(", ".wait(", ".get(", "select(", ".join(")):
        return m, d, "sleep"
    return m, d, deep.name


def _out_path():
    for p in (Path.home() / "Downloads", Path.home() / "Desktop", Path.home()):
        if p.is_dir():
            return p / "MixApp-diagnostic.txt"
    return Path("MixApp-diagnostic.txt")


def run(window, on_done=None):
    """Lance le diagnostic ; l'interface reste utilisable pendant la mesure."""
    app = QApplication.instance()
    paints = _Paints()
    app.installEventFilter(paints)
    samples = collections.defaultdict(collections.Counter)   # fil -> (mixapp, profond) -> n
    busy = collections.Counter()
    total = collections.Counter()
    names = {}
    stop = threading.Event()
    def sample_once(me):
        for t in threading.enumerate():
            names[t.ident] = t.name
        for tid, fr in sys._current_frames().items():
            if tid == me:
                continue
            m, d, fn = _where(fr)
            name = names.get(tid, str(tid))
            if name == "MainThread" and fn == "main":
                total["MainThread (boucle Qt : dessin en C++ ou attente)"] += 1
                continue
            total[name] += 1
            if fn != "sleep" and not any(fn == x or fn.endswith(x) for x in IDLE):
                busy[name] += 1
                samples[name][(m, d)] += 1

    def sampler():
        me = threading.get_ident()
        while not stop.is_set():
            try:
                sample_once(me)
            except Exception:
                pass
            time.sleep(STEP)

    th = threading.Thread(target=sampler, name="diagnostic", daemon=True)
    c0, t0 = os.times(), time.time()
    th.start()

    def finish():
        stop.set()
        th.join(1)
        app.removeEventFilter(paints)
        c1, dt = os.times(), time.time() - t0
        cpu = (c1.user + c1.system - c0.user - c0.system) / dt * 100
        L = []
        add = L.append
        add(f"MixApp — diagnostic du {time.strftime('%d/%m/%Y %H:%M:%S')}")
        try:
            from . import version_text
            add(version_text())
        except Exception:
            pass
        add(f"Système : {platform.platform()} · {platform.machine()} · Python {platform.python_version()} · "
            f"{os.cpu_count()} cœurs")
        scr = window.screen() if hasattr(window, "screen") else app.primaryScreen()
        add(f"Écran : {scr.size().width()}x{scr.size().height()} × {scr.devicePixelRatio()} · "
            f"fenêtre {window.width()}x{window.height()} · plein écran={window.isFullScreen()}")
        deck = getattr(window, "deck", None)
        if deck is not None:
            add(f"Vue Platines visible={deck.isVisible()} · mode={getattr(deck, 'mode', '?')} · "
                f"auto_léger={getattr(deck, 'auto_light', '?')}")
        add(f"Analyse en cours={getattr(window, '_analysis_running', '?')} · "
            f"pochettes en ligne={window.settings.get('covers_online', True)}")
        try:
            n, ok, todo = window.conn.execute(
                "SELECT count(*), count(bpm), sum(analyzed_mtime IS NULL OR analyzed_mtime != mtime) "
                "FROM tracks").fetchone()
            add(f"Bibliothèque : {n} morceaux · {ok} analysés · {todo or 0} à analyser · "
                f"{len(window.settings.get('roots', []))} dossier(s) · temps forts={window.settings.get('highlights')}")
        except Exception:
            pass
        try:
            add(f"Dossiers de musique : {window.settings.get('roots')}")
            add(f"Playlists retirées : {len(window.settings.get('removed', []))} · "
                f"dossiers glissés hors bibliothèque : {window.settings.get('external', [])}")
            fol = [r[0] for r in window.conn.execute("SELECT DISTINCT folder FROM tracks LIMIT 5")]
            add(f"Exemples de dossiers en base : {fol}")
            add(f"Playlists affichées : {window.playlist_list.count()} · "
                f"préparation en cours={bool(getattr(window, '_prep', {}).get('running'))}")
        except Exception:
            pass
        add("")
        add(f"PROCESSEUR : {cpu:.0f} % d'un cœur en moyenne sur {dt:.0f} s")
        add("")
        add("FILS (part du temps où le fil travaillait, d'après les relevés)")
        for name, n in sorted(total.items(), key=lambda kv: -busy[kv[0]]):
            add(f"  {100 * busy[name] / max(1, n):5.1f} %  {name}")
        add("")
        add("OÙ TRAVAILLENT LES FILS (les 8 endroits les plus fréquents par fil)")
        for name in sorted(samples, key=lambda k: -busy[k]):
            if busy[name] < 3:
                continue
            add(f"  [{name}]")
            for (m, d), n in samples[name].most_common(8):
                add(f"    {100 * n / max(1, total[name]):5.1f} %  {m}   ←  {d}")
        add("")
        W = max(1, window.width() * window.height())
        add(f"REDESSINS : {sum(paints.area.values()) / dt / W:.2f} fenêtres entières par seconde")
        for k, a in paints.area.most_common(15):
            add(f"  {a / dt / W:6.2f} fen/s  {paints.count[k] / dt:6.1f} /s  {k}")
        add("")
        add("HORLOGES QT (déclenchements par seconde)")
        for k, n in paints.timers.most_common(12):
            add(f"  {n / dt:6.1f} /s  {k}")
        text = "\n".join(L)
        out = None
        try:                                   # toujours dans le dossier de l'appli
            from . import db
            d = db.data_dir() / "diagnostics"
            d.mkdir(parents=True, exist_ok=True)
            (d / time.strftime("diagnostic-%Y%m%d-%H%M%S.txt")).write_text(text, encoding="utf-8")
            for old in sorted(d.glob("diagnostic-*.txt"))[:-5]:
                old.unlink()
            out = d
        except Exception:
            pass
        try:                                   # et dans Téléchargements si macOS le permet
            p = _out_path()
            p.write_text(text, encoding="utf-8")
            out = p
        except Exception:
            pass
        if on_done:
            on_done(out)

    QTimer.singleShot(int(DURATION * 1000), finish)
