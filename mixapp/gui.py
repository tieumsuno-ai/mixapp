"""Interface graphique de MixApp (PySide6 / Qt) — Mac et Windows.

    python -m mixapp            (ou double-clic sur MixApp.pyw)

Disposition :
  ┌ recherche ─────────────────────────────────────────── [Dossiers…] ┐
  │ Playlists │ Morceaux (playlist ou résultats)        │ File d'attente │
  ├───────────┴──────────────────────────────────────────┴───────────────┤
  │ En cours : titre, BPM, tonalité, progression, transition en cours    │
  │ [■ Stop] [⏭ Suivant]   volume                 état de l'analyse      │
  └──────────────────────────────────────────────────────────────────────┘

Raccourcis : ⌘/Ctrl+F recherche · Entrée = Jouer ensuite · ⌘/Ctrl+Entrée =
Ajouter à la file · ⌘/Ctrl+→ ou touche « piste suivante » = Suivant (écho ;
2 appuis rapides = coupe nette) · Suppr = retirer de la file.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QIcon, QKeySequence, QPainter,
                           QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QProxyStyle, QPushButton, QSizePolicy, QSlider, QStackedWidget, QStyle, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import analysis, covers, db, library, search
from .engine import Engine
from . import theme
from .theme import c as tc
from . import artwork
from . import moods, neon
from .moodview import MoodsMixin
from .updateview import UpdateMixin
from .deckview import DeckView
from .widgets import Choice, Equalizer, FindEdit, LineSplitter, MixBadge, SeekBar, ThemeSwitch, make_icon
from .transitions import SR

APP_NAME = "MixApp"
MOD = "⌘" if sys.platform == "darwin" else "Ctrl"

STYLE = """
* { font-family: "Inter", -apple-system, "Segoe UI", "Helvetica Neue", Arial; font-size: 13px; }
QMainWindow, QDialog, QWidget { background: #07070b; color: #f5f5fa; }
QLabel, QSlider, QCheckBox { background: transparent; }
QFrame#side { background: #0f0f16; border-left: 1px solid #2b2b3a; }
QFrame#player { background: #12121b; }
QToolTip { background: #171722; color: #f5f5fa; border: 1px solid #2b2b3a; padding: 5px; }
QLineEdit { background: #0f0f16; border: 1px solid #0f0f16; border-radius: 12px;
            padding: 11px 14px; font-size: 15px; color: #f5f5fa; }
QLineEdit:focus { border-color: #00e4fe; }
QListWidget, QTableWidget { background: transparent; border: none; outline: 0; }
QListWidget::item { padding: 6px 8px; border-radius: 8px; }
QListWidget::item:selected, QTableWidget::item:selected { background: #26263a; color: #f5f5fa; }
QHeaderView::section { background: #07070b; color: #8a8a9c; border: none; padding: 6px; font-size: 11px; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 0; }
QScrollBar::handle:vertical { background: #2b2b3a; border-radius: 4px; min-height: 34px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
QPushButton { background: #171722; border: 1px solid #171722; border-radius: 12px;
            padding: 10px 15px; color: #f5f5fa; font-size: 14px; font-weight: 600; }
QPushButton:hover { background: #20202e; }
QPushButton:checked { color: #00e4fe; }
QPushButton:disabled { color: #5c5c6e; }
QPushButton#primary { background: #00e5ff; border-color: #00e5ff; color: #001014; font-weight: 800; }
QPushButton#primary:hover { background: #6ff0ff; }
QPushButton#primary:disabled { background: #171722; border-color: #171722; color: #5c5c6e; }
QPushButton#play, QPushButton#deck, QPushButton#stop, QPushButton#next {
            border: none; border-radius: 16px; font-weight: 800; font-size: 16px; padding: 0 19px; }
QPushButton#play { background: #00e5ff; color: #001014; }
QPushButton#play:hover { background: #6ff0ff; }
QPushButton#deck { background: #ffae1a; color: #1a0f00; }
QPushButton#deck:hover { background: #ffc65c; }
QPushButton#stop { background: #ff2bd6; color: #1c0017; }
QPushButton#stop:hover { background: #ff74e4; }
QPushButton#next { background: #c6ff1a; color: #101600; }
QPushButton#next:hover { background: #d9ff6b; }
QPushButton#deck:disabled, QPushButton#stop:disabled, QPushButton#next:disabled { background: #171722; color: #5c5c6e; }
QPushButton#flat { background: transparent; border: none; padding: 4px; }
QPushButton#flat:hover { background: #20202e; }
QPushButton#dupes { background: transparent; border: none; padding: 0; color: #ffae1b; font-weight: 700; font-size: 15px; }
QPushButton#tab { background: transparent; border: none; padding: 2px 6px 8px 0; font-size: 18px;
            font-weight: 800; color: #8a8a9c; }
QPushButton#tab:hover { color: #c9c9d6; }
QPushButton#tab:checked { color: #00e4fe; }
QPushButton#mini { border-radius: 8px; padding: 5px 9px; font-size: 13px; }
QPushButton#hl { background: transparent; border: 2px solid #3a3a48; border-radius: 16px; color: #8a8a9c;
            font-weight: 800; font-size: 15px; padding: 0 14px; }
QPushButton#hl:hover { border-color: #5c5c6e; }
QPushButton#hl:checked { border-color: #c6ff1b; color: #c6ff1b; }
QComboBox { background: #171722; border: 1px solid #171722; border-radius: 10px; padding: 7px 10px;
            color: #c9c9d6; font-weight: 600; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #171722; color: #f5f5fa; selection-background-color: #26263a;
            selection-color: #f5f5fa; border: 1px solid #2b2b3a; }
QMenu { background: #171722; border: 1px solid #2b2b3a; padding: 5px; }
QMenu::item { padding: 7px 22px; border-radius: 6px; background: transparent; }
QMenu::item:selected { background: #26263a; }
QLabel#fact { background: #171722; border-radius: 14px; color: #c9c9d6; font-size: 14px; padding: 12px 15px; }
QLabel#remain, QLabel#pos { color: #f5f5fa; font-weight: 700; font-size: 15px; min-width: 50px; }
QLabel#counter { color: #8a8a9c; font-size: 13px; }
QLabel#sub { color: #8a8a9c; font-size: 15px; }
QLabel#section { color: #8a8a9c; font-size: 11px; font-weight: 700; letter-spacing: 2px; }
QLabel#nowTitle { font-size: 20px; font-weight: 800; color: #f5f5fa; }
QLabel#mixlen { color: #f5f5fa; font-weight: 700; }
QLabel#slab { color: #8a8a9c; font-weight: 600; }
QLabel#nowInfo { color: #8a8a9c; font-size: 13px; }
QLabel#artist { color: #8a8a9c; font-size: 19px; }
QLabel#transition { color: #ff2bd7; font-weight: 700; }
QFrame#nextpl { background: #171722; border-radius: 12px; }
QFrame#nextpl QLabel { background: transparent; }
QFrame#nextpl QComboBox { border: none; padding: 4px 2px; }
QProgressBar { background: #26263a; border: none; border-radius: 4px; height: 8px; }
QProgressBar::chunk { border-radius: 4px;
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00e3fd, stop:1 #c6ff1c); }
QSlider::groove:horizontal { background: #3a3a48; height: 6px; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #f5f5fa; height: 6px; border-radius: 3px; }
QSlider#mix::sub-page:horizontal { background: #c6ff1b; }
QSlider::handle:horizontal { background: #f5f5fa; width: 14px; margin: -5px 0; border-radius: 7px; }
QSplitter::handle { background: transparent; }
"""


def effective_duration(r: dict, last: bool = False) -> float:
    """Temps qu'un morceau occupe réellement dans le mix (s).

    Il commence à être entendu au début de son intro (superposée au précédent)
    et laisse la place au suivant au début de son outro. Le dernier morceau
    est joué jusqu'au bout.
    """
    d = float(r.get("duration") or 0)
    if not r.get("bpm"):
        return max(0.0, d - (0 if last else 6))
    start = float(r.get("first_beat") or 0)
    end = d if last else float(r.get("outro_start") or d)
    return max(0.0, end - start)


def _fmt_long(s):
    s = max(0, int(s or 0))
    h, m = divmod(s // 60, 60)
    return f"{h} h {m:02d}" if h else f"{m} min"


def _fmt(s):
    s = max(0, int(s or 0))
    return f"{s // 60}:{s % 60:02d}"


# ------------------------------------------------------------------ réglages

def settings_path() -> Path:
    return db.data_dir() / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(settings_path().read_text("utf-8"))
    except (OSError, ValueError):
        return {"roots": [], "volume": 0.9}


def save_settings(s: dict):
    settings_path().write_text(json.dumps(s, ensure_ascii=False, indent=2), "utf-8")


# ------------------------------------------------------------------ sortie audio

class AudioOutput:
    """Envoie le son du moteur à la carte son (sounddevice).

    Si MIXAPP_FAKE_AUDIO=1 (tests sans carte son), un fil lit le moteur au
    rythme du temps réel sans rien jouer.
    """

    def __init__(self, engine: Engine):
        self.engine = engine
        self.stream = None
        self._fake = None

    def start(self):
        if os.environ.get("MIXAPP_FAKE_AUDIO"):
            self._fake = True
            speed = float(os.environ.get("MIXAPP_FAKE_SPEED", "1"))

            def loop():
                while self._fake:
                    self.engine.pull(1024)
                    time.sleep(1024 / SR / speed)
            threading.Thread(target=loop, daemon=True).start()
            return
        import sounddevice as sd

        # Écriture « bloquante » depuis un fil dédié : la carte son lit dans un
        # tampon géré en C (~0,6 s), sans avoir besoin de Python. Si Python est
        # occupé un instant (préparation d'un mix, analyse…), le son continue :
        # plus de craquements, contrairement au mode « callback ».
        self.stream = sd.OutputStream(samplerate=SR, channels=2, dtype="float32",
                                      blocksize=0, latency=0.4)
        self.stream.start()
        self._run = True

        def writer():
            block = 1024
            while self._run:
                try:
                    self.stream.write(self.engine.pull(block))
                except Exception:
                    if not self._run:
                        break
                    time.sleep(0.01)
        self._thread = threading.Thread(target=writer, daemon=True, name="mixapp-audio")
        self._thread.start()

    def stop(self):
        self._fake = False
        self._run = False
        if getattr(self, "_thread", None) is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None


# ------------------------------------------------------------------ signaux inter-fils

class ElideLabel(QLabel):
    """Texte sur une ligne qui se termine par « … » s'il manque de place
    (au lieu d'élargir la fenêtre ou d'être coupé net)."""

    def __init__(self, text=""):
        super().__init__(text)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(40)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.setFont(self.font())
        txt = p.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width())
        p.drawText(self.rect(), int(self.alignment()) | Qt.AlignVCenter, txt)
        p.end()


class StableLabel(QLabel):
    """Étiquette pour les textes qui changent souvent (temps, « dans 0:42 »…).
    Tant que le nouveau texte tient dans la place déjà prise, on le redessine
    simplement, sans relancer la mise en page de la fenêtre (qui redessinait
    aussi le « Le saviez-vous ? » plusieurs fois par seconde)."""

    def __init__(self, text=""):
        super().__init__(text)
        self._txt = text

    def text(self):
        return self._txt

    def setText(self, t):
        t = t or ""
        if t == self._txt:
            return
        self._txt = t
        fm = self.fontMetrics()
        m = self.contentsMargins()
        need = fm.horizontalAdvance(t) + m.left() + m.right() + 2
        if not self.isVisible() or need > self.width() or not t or not super().text():
            super().setText(t)          # place à agrandir (rare) : mise en page normale
        else:
            self.update()

    def paintEvent(self, e):
        if self._txt == super().text():
            return super().paintEvent(e)
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.setFont(self.font())
        p.drawText(self.contentsRect(), int(self.alignment()) | Qt.AlignVCenter, self._txt)
        p.end()


ROWS_MIME = "application/x-mixapp-rows"
AUDIO_EXT = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".aif", ".aiff", ".ogg"}


def _drag_pill(text):
    """Petite étiquette qui suit la souris pendant un glisser."""
    f = QApplication.font()
    f.setBold(True)
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(f)
    w, h = fm.horizontalAdvance(text) + 28, fm.height() + 14
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 229, 255, 245))
    p.drawRoundedRect(QRectF(0, 0, w, h), 9, 9)
    p.setPen(QColor("#001014"))
    p.setFont(f)
    p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, text)
    p.end()
    return pm


def _plural(n):
    return f"{n} morceau" + ("x" if n > 1 else "")


class DragTable(QTableWidget):
    """Liste des morceaux : on peut glisser la sélection vers « À suivre »."""

    rows_getter = None

    def startDrag(self, actions):
        rows = self.rows_getter() if self.rows_getter else []
        if not rows:
            return
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag
        md = QMimeData()
        md.setData(ROWS_MIME, json.dumps([r["id"] for r in rows]).encode())
        d = QDrag(self)
        d.setMimeData(md)
        d.setPixmap(_drag_pill(f"＋ {_plural(len(rows))} à suivre"))
        d.exec(Qt.CopyAction)


class QueueList(QListWidget):
    """« À suivre » : accepte les morceaux glissés depuis la liste, des fichiers
    du Finder / de l'Explorateur, et le glisser pour changer l'ordre."""

    def __init__(self, on_rows, on_files, on_move):
        super().__init__()
        self._on_rows, self._on_files, self._on_move = on_rows, on_files, on_move
        self._drop_at = None
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)

    def startDrag(self, actions):
        pos = sorted({self.row(it) for it in self.selectedItems()})
        if not pos:
            return
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag
        md = QMimeData()
        md.setData("application/x-mixapp-queue", json.dumps(pos).encode())
        d = QDrag(self)
        d.setMimeData(md)
        d.setPixmap(_drag_pill("↕ " + _plural(len(pos))))
        d.exec(Qt.MoveAction)

    def _accepts(self, md):
        return md.hasFormat(ROWS_MIME) or md.hasFormat("application/x-mixapp-queue") or md.hasUrls()

    def _index_at(self, y):
        for i in range(self.count()):
            r = self.visualItemRect(self.item(i))
            if y < r.center().y():
                return i
        return self.count()

    def dragEnterEvent(self, e):
        if self._accepts(e.mimeData()):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if not self._accepts(e.mimeData()):
            e.ignore()
            return
        self._drop_at = self._index_at(e.position().toPoint().y())
        self.viewport().update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._drop_at = None
        self.viewport().update()

    def dropEvent(self, e):
        md = e.mimeData()
        at = self._index_at(e.position().toPoint().y())
        self._drop_at = None
        self.viewport().update()
        if md.hasFormat("application/x-mixapp-queue"):
            self._on_move(json.loads(bytes(md.data("application/x-mixapp-queue")).decode()), at)
        elif md.hasFormat(ROWS_MIME):
            self._on_rows(json.loads(bytes(md.data(ROWS_MIME)).decode()), at)
        elif md.hasUrls():
            self._on_files([u.toLocalFile() for u in md.urls() if u.isLocalFile()], at)
        e.setDropAction(Qt.CopyAction)
        e.accept()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        if self.count() <= 1 and self._drop_at is None:
            r = self.viewport().rect().adjusted(8, 0, -8, -8)
            r.setTop(max(r.top(), r.bottom() - 64))
            p.setPen(QPen(QColor(tc("#3a3a48")), 1.5, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(r), 10, 10)
            p.setPen(QColor(tc("#8a8a9c")))
            fm = "Finder" if sys.platform == "darwin" else "l'Explorateur"
            p.drawText(QRectF(r), Qt.AlignCenter, f"Glisse ici des morceaux de la liste\nou des MP3 depuis {fm}")
        if self._drop_at is not None:
            if self.count() == 0:
                y = 4
            elif self._drop_at < self.count():
                y = self.visualItemRect(self.item(self._drop_at)).top()
            else:
                y = self.visualItemRect(self.item(self.count() - 1)).bottom()
            c = QColor(tc("#00e4fe"))
            p.setPen(QPen(c, 3))
            p.drawLine(10, y, self.viewport().width() - 6, y)
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(10, y), 5, 5)
        p.end()


class Bus(QObject):
    log = Signal(str)
    library_changed = Signal()
    analysis_progress = Signal(int, int)
    playback_ready = Signal(object)       # Engine ou Exception
    cover_ready = Signal(int, object)     # id du morceau, octets de l'image (ou None)
    info_ready = Signal(str, object)      # clé du morceau, infos (année, anecdote…)
    hl_ready = Signal()                   # un passage « temps forts » de plus est calculé
    prep = Signal(int, int, str)          # préparation : faits, total, état
    update = Signal(dict)                 # nouvelle version : étape, téléchargement…
    mood_counts = Signal(object)         # {mood: nombre de morceaux}
    mood_next = Signal(str, object)      # le mood repart pour un tour : nouveaux morceaux
    vibe_progress = Signal(int, int)     # écoute des ambiances
    after_used = Signal()                 # la playlist « choisie » a été enchaînée
    drop_ready = Signal(int, object, int)  # fichier glissé prêt : place, morceau, total


# ------------------------------------------------------------------ fenêtre principale

class MainWindow(MoodsMixin, UpdateMixin, QMainWindow):
    def __init__(self, db_path=None):
        # curseur de texte fixe : son clignotement faisait redessiner toute la
        # fenêtre deux fois par seconde (coûteux sur les grands écrans Retina)
        QApplication.setCursorFlashTime(0)
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 780)
        self.db_path = db_path
        self.conn = db.connect(db_path)
        self.settings = load_settings()
        self.bus = Bus()
        self.engine: Engine | None = None
        self.output: AudioOutput | None = None
        self.observer = None
        self.current_folder: str | None = None
        self._groups: set[str] = set()
        self._last_big_fill = 0.0
        self._sync_timer = None
        self._sync_note = ""
        self._last_sync = 0.0
        self._watched: list[str] = []
        self.shown_rows: list[dict] = []
        self.mode = "playlist"            # ou "search"
        self._analysis_running = False
        self._analysis_again = False
        self._hl_cache: dict = {}
        # passages « temps forts » par morceau : {chemin|mtime: {"court": win, "moyen": win}}
        from . import trackinfo
        self.info_cache = trackinfo.InfoCache(db.data_dir() / "infos.json")
        self._hl_file = db.data_dir() / "highlights2.json"
        from . import vocals as V
        self.vocals_ok = V.available()
        self.vocal_cache = V.VocalCache(db.data_dir() / "vocals")
        self._vocal_lock = threading.Lock()       # protège seulement le dictionnaire ci-dessous
        self._vocal_locks: dict = {}              # un verrou par morceau : pas d'attente croisée
        try:
            self._hl_store = json.loads(self._hl_file.read_text())
        except Exception:
            self._hl_store = {}
        self._hl_queue: list = []
        self._hl_queued: set = set()
        self._hl_urgent: set = set()
        self._hl_wake = threading.Event()
        self._hl_lock = threading.Lock()
        self._hl_event = threading.Event()
        threading.Thread(target=self._hl_worker, daemon=True).start()
        self.played_ids: set[int] = set()     # morceaux déjà joués pendant la session
        self.logos: set[str] = set()          # images « logo » partagées par plusieurs MP3
        self.cover_pix: dict[int, QPixmap] = {}
        self.cover_full: dict = {}            # grandes pochettes gardées : les 12 dernières
        self._full_wanted: set = set()
        self._cover_wanted: dict[int, dict] = {}
        self._cover_urgent: list[dict] = []
        self._cover_lock = threading.Lock()
        self._cover_event = threading.Event()
        threading.Thread(target=self._cover_worker, daemon=True).start()

        theme.set_light(self.settings.get("theme") == "clair")
        self._build_ui()
        self._connect()
        if theme.is_light():
            self.apply_theme()
        self.refresh_playlists()
        QTimer.singleShot(200, self._startup)

    # ---------------------------------------------------------------- construction

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        from . import version_text
        neon.load_fonts()
        self.version_label = QLabel(version_text(), self)
        self.version_label.setObjectName("version")
        self._ss(self.version_label, "color: #5c5c6e; font-size: 10px; background: transparent;")
        self.version_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        root.setMinimumSize(1, 1)                    # c'est _arrange qui adapte tout à la taille
        self.setMinimumSize(1000, 640)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        v.addLayout(body, 1)
        main = QVBoxLayout()
        main.setContentsMargins(24, 22, 22, 14)
        main.setSpacing(14)
        self.main_layout = main
        body.addLayout(main, 1)

        # barre du haut
        top = QHBoxLayout()
        top.setSpacing(9)
        self.logo = QLabel()
        self._update_logo()
        top.addWidget(self.logo)
        top.addSpacing(16)
        self.search_box = QLineEdit()
        self.search_box.setToolTip("Rechercher un titre ou un artiste (Ctrl/⌘ F), puis Entrée = « Jouer ensuite »\n"
                                   "Filtres possibles : bpm:120-128  cle:8A  genre:house")
        self.search_box.setPlaceholderText("Rechercher un titre, un artiste…")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.setMinimumWidth(120)
        top.addWidget(self.search_box, 1)
        self.btn_folders = QPushButton("Dossiers")
        self.btn_folders.setToolTip("Tes dossiers de musique : ajouter, retirer, playlists retirées")
        top.addWidget(self.btn_folders)
        self.btn_view = QPushButton("◎  Platines")
        self.btn_view.setCheckable(True)
        self.btn_view.setToolTip("Vue Platines : pochettes, formes d'onde, platines, table de mixage\n"
                                 "et pads pour choisir la prochaine transition (V)")
        top.addWidget(self.btn_view)
        self.deck = DeckView(self._deck_cover, lambda t: self.vocal_map(t, compute=False),
                             self.settings.get("animations", "fluides"))
        for wd in (self.deck.mode_box, self.deck.drawer_btn):       # réglages propres aux platines
            top.addWidget(wd)
            wd.hide()
        top.addWidget(self._build_update_button())
        self.btn_full = QPushButton()
        self.btn_full.setObjectName("flat")
        self.btn_full.setIcon(make_icon("fullscreen", 18, tc("#c9c9d6")))
        self.btn_full.setIconSize(QSize(18, 18))
        self.btn_full.setToolTip("Plein écran (F11 · ⌃⌘F sur Mac) — Échap pour sortir")
        top.addWidget(self.btn_full)
        self.theme_switch = ThemeSwitch(theme.is_light())
        self.theme_switch.setToolTip("Thème clair ☀ / sombre ☾ (T)")
        top.addWidget(self.theme_switch)
        main.addLayout(top)

        # playlists
        split = LineSplitter(Qt.Horizontal)
        split.setHandleWidth(30)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 8, 0, 0)
        self._build_moods(lv)
        lv.addWidget(self._build_playlist_tools())
        self.playlist_list = QListWidget()
        self.playlist_list.setItemDelegate(neon.PlaylistDelegate(self.playlist_list))
        self.playlist_list.setToolTip("Glisse ici un dossier de MP3 pour l'ajouter")
        self.playlist_list.setAcceptDrops(True)
        self.playlist_list.viewport().setAcceptDrops(True)
        self.playlist_list.viewport().installEventFilter(self)
        self.playlist_list.installEventFilter(self)
        self.playlist_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lv.addWidget(self.playlist_list, 1)
        lv.addWidget(self.mood_list, 1)
        drop_hint = QLabel("↧ glisse un dossier de MP3 ici")
        self._ss(drop_hint, "color:#8a8a9c; font-size:12px;")
        drop_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lv.addWidget(drop_hint)
        self.drop_hint = drop_hint
        left.setMinimumWidth(150)
        split.addWidget(left)

        # morceaux
        mid = QWidget()
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(6)
        self.mid_layout = mv
        self.tracks_title = neon.BigTitle("Choisis une playlist", (54, 46, 38, 32, 26), lines=1)
        mv.addWidget(self.tracks_title)
        th = QHBoxLayout()
        th.setSpacing(12)
        self.tracks_sub = QLabel("")
        self.tracks_sub.setObjectName("sub")
        self.tracks_sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        th.addWidget(self.tracks_sub, 1)
        self.dupes_btn = QPushButton("")
        self.dupes_btn.setObjectName("dupes")
        self.dupes_btn.setCursor(Qt.PointingHandCursor)
        self.dupes_btn.setToolTip("Morceaux en double dans tes playlists : rien n'est supprimé de ton\n"
                                  "ordinateur, l'appli les masque seulement (tu peux tout réafficher)")
        self.dupes_btn.hide()
        th.addWidget(self.dupes_btn)
        mv.addLayout(th)
        mv.addSpacing(4)
        self.table = DragTable(0, 7)
        self.table.rows_getter = self._selected_rows
        self.table.setItemDelegate(neon.RowDelegate(self.table))
        self.table.setDragEnabled(True)
        self.table.setDragDropMode(QAbstractItemView.DragOnly)
        self.table.installEventFilter(self)
        self.table.setToolTip("Cyan : en cours · grisé : déjà joué\n"
                              "Tonalité en vert : s'enchaîne parfaitement avec le morceau en cours,\n"
                              "en orange : possible, en gris : tempo trop éloigné (enchaînement en écho)")
        self.table.setHorizontalHeaderLabels(["", "Titre", "Artiste", "BPM", "Clé", "Durée", ""])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(60)
        h = self.table.horizontalHeader()
        h.setMinimumSectionSize(20)
        for c, wdt in ((0, 46), (2, 230), (3, 60), (4, 74), (5, 72), (6, 116)):
            h.setSectionResizeMode(c, QHeaderView.Fixed)
            self.table.setColumnWidth(c, wdt)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnHidden(2, True)          # l'artiste est écrit sous le titre
        self.table.setColumnHidden(6, True)
        mv.addWidget(self.table, 1)
        self._build_mood_page(mv)
        actions = QHBoxLayout()
        actions.setSpacing(9)
        self.btn_play_here = QPushButton("▶  Lancer la playlist ici")
        self.btn_play_here.setToolTip("Lance la playlist à partir du morceau sélectionné (Entrée ou double-clic)")
        self.btn_play_here.setObjectName("primary")
        self.btn_play_next = QPushButton("Jouer ensuite")
        self.btn_play_next.setToolTip("Les morceaux sélectionnés passeront juste après celui en cours (★)\n"
                                      f"Sélection multiple : {MOD}+clic ou Maj+clic")
        self.btn_enqueue = QPushButton("Ajouter à la file")
        self.btn_enqueue.setToolTip("Ajoute les morceaux sélectionnés après les autres demandes\n"
                                    f"Sélection multiple : {MOD}+clic ou Maj+clic")
        actions.addWidget(self.btn_play_here)
        actions.addWidget(self.btn_play_next)
        actions.addWidget(self.btn_enqueue)
        self.btn_mix_again = QPushButton("Autre mélange")
        self.btn_mix_again.setToolTip("D'autres morceaux du même mood, sans couper celui qui joue")
        self.btn_keep = QPushButton("Garder comme playlist")
        self.btn_keep.setToolTip("Enregistre ces morceaux comme playlist dans MixApp (aucun fichier n'est touché)")
        for b in (self.btn_mix_again, self.btn_keep):
            b.hide()
            actions.addWidget(b)
        actions.addStretch(1)
        mv.addSpacing(4)
        mv.addLayout(actions)
        mv.addSpacing(4)
        self.fact_label = QLabel("")
        self.fact_label.setObjectName("fact")
        self.fact_label.setWordWrap(True)
        self.fact_label.setOpenExternalLinks(True)
        self.fact_label.setTextFormat(Qt.RichText)
        self.fact_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.fact_label.setToolTip("Le saviez-vous ? Année de sortie (MusicBrainz) et anecdote tirée de "
                                   "Wikipédia, sans rien inventer")
        self.fact_label.hide()                       # montré dès qu'un morceau joue
        mv.addWidget(self.fact_label)
        split.addWidget(mid)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([200, 800])
        split.splitterMoved.connect(lambda *_: setattr(self, "_split_moved", True))
        split.setCollapsible(1, False)
        self.split = split
        self.stack = QStackedWidget()
        self.stack.addWidget(split)
        self.stack.addWidget(self.deck)
        main.addWidget(self.stack, 1)

        # panneau de droite : morceau en cours et « À suivre » (le même dans les deux vues)
        side = QFrame()
        side.setObjectName("side")
        self.side = side
        rv = QVBoxLayout(side)
        rv.setSpacing(0)
        self.side_layout = rv
        self.cover = neon.CoverView()
        self.cover.setToolTip("Pochette (cherchée sur internet si besoin)")
        self.cover.setPixmap(self._placeholder(400))
        rv.addWidget(self.cover)
        rv.addSpacing(18)
        self.now_title = neon.BigTitle("Rien en cours")
        rv.addWidget(self.now_title)
        self.now_info = ElideLabel("Choisis une playlist")
        self.now_info.setObjectName("artist")
        rv.addWidget(self.now_info)
        rv.addSpacing(10)
        self.chips = neon.Chips()
        rv.addWidget(self.chips)
        rv.addSpacing(16)
        qh = QHBoxLayout()
        qh.setSpacing(6)
        lab = QLabel("À SUIVRE")
        lab.setObjectName("section")
        qh.addWidget(lab, 1)
        self.btn_up = QPushButton("↑")
        self.btn_up.setToolTip("Monter les morceaux choisis dans « À suivre »")
        self.btn_down = QPushButton("↓")
        self.btn_down.setToolTip("Descendre les morceaux choisis dans « À suivre »")
        self.btn_remove = QPushButton("Retirer")
        self.btn_remove.setToolTip("Retirer les morceaux choisis de « À suivre » (Suppr)\n"
                                   f"Sélection multiple : {MOD}+clic ou Maj+clic")
        for b in (self.btn_up, self.btn_down, self.btn_remove):
            b.setObjectName("mini")
            qh.addWidget(b)
        rv.addLayout(qh)
        rv.addSpacing(4)
        self.counter = StableLabel("")
        self.counter.setToolTip("Temps restant de la soirée, nombre de morceaux et heure de fin estimée")
        self.counter.setObjectName("counter")
        self.transition_label = StableLabel("")
        self.transition_label.setObjectName("transition")
        for lab in (self.counter, self.transition_label):
            lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            rv.addWidget(lab)
        rv.addSpacing(4)
        self.queue_list = QueueList(self._drop_rows, self._drop_files, self._drop_move)
        self.queue_list.setItemDelegate(neon.QueueDelegate(self.queue_list))
        self.queue_list.installEventFilter(self)
        self.queue_list.setToolTip("Les prochains morceaux : ● déjà prêt · ★ demande prioritaire\n"
                                   f"{MOD}/Maj+clic : plusieurs à la fois · glisse pour changer l'ordre")
        self.queue_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.queue_list.setUniformItemSizes(True)
        self.queue_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.queue_list.setMinimumHeight(56)
        rv.addWidget(self.queue_list, 1)
        rv.addSpacing(10)
        # ce qui joue quand la playlist en cours est finie
        nx = QFrame()
        nx.setObjectName("nextpl")
        nh = QHBoxLayout(nx)
        nh.setContentsMargins(13, 7, 9, 7)
        nh.setSpacing(2)
        self.next_pl_box = nh
        self.next_pl_label = QLabel("")
        self.next_pl_label.setTextFormat(Qt.RichText)
        self.next_pl_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.next_pl_label.setToolTip("Ce qui joue quand la playlist en cours est finie")
        self.next_pl_mode = Choice()
        for k, t in (("next", "Playlist suivante"), ("repeat", "Recommencer cette playlist"),
                     ("stop", "S'arrêter à la fin"), ("choose", "Choisir une playlist…")):
            self.next_pl_mode.addItem(t, k)
        mode = self.settings.get("after_playlist", "next")
        self.next_pl_mode.setCurrentIndex(max(0, self.next_pl_mode.findData(mode)))
        self.next_pl_mode.activated.connect(self._on_next_mode)
        self.next_pl_mode.setMaximumWidth(160)
        self.next_pl_mode.setToolTip("Ce qui joue quand la playlist en cours est finie")
        nh.addWidget(self.next_pl_label, 1)
        nh.addWidget(self.next_pl_mode)
        rv.addWidget(nx)
        body.addWidget(side)

        # barre du bas : lecture
        player = QFrame()
        player.setObjectName("player")
        player.setFixedHeight(132)
        pv = QVBoxLayout(player)
        pv.setContentsMargins(24, 12, 24, 17)
        pv.setSpacing(11)
        row2 = QHBoxLayout()
        row2.setSpacing(12)
        self.pos_label = StableLabel("0:00")
        self.pos_label.setObjectName("pos")
        self.progress = SeekBar()
        self.progress.setFixedHeight(10)
        self.progress.setToolTip("Clique ou glisse pour avancer / reculer dans le morceau")
        self.progress.seek.connect(self._on_seek)
        self.remain_label = StableLabel("-0:00")
        self.remain_label.setObjectName("remain")
        self.remain_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.remain_label.setToolTip("Temps restant du morceau en cours")
        row2.addWidget(self.pos_label)
        row2.addWidget(self.progress, 1)
        row2.addWidget(self.remain_label)
        pv.addLayout(row2)
        row3 = QHBoxLayout()
        row3.setSpacing(9)
        self.btn_play = QPushButton("  Lecture")
        self.btn_play.setObjectName("play")
        self.btn_play.setIcon(make_icon("play", 22, "#001014"))
        self.btn_play.setToolTip("Lecture / pause (espace) — la pause part en écho, la reprise repart au même endroit")
        self.btn_stop33 = QPushButton("  Stop 33 tours")
        self.btn_stop33.setObjectName("deck")
        self.btn_stop33.setToolTip("Arrêt : le disque ralentit jusqu'à l'arrêt (S) · 2e appui : arrêt immédiat")
        self.btn_pullup = QPushButton("  Stop pull-up")
        self.btn_pullup.setObjectName("stop")
        self.btn_pullup.setToolTip("Arrêt façon DJ : scratch, rembobinage, écho (P) · 2e appui : arrêt immédiat")
        self.btn_stop = self.btn_pullup         # compatibilité
        self.btn_next = QPushButton("  Suivant")
        self.btn_next.setObjectName("next")
        self.btn_next.setToolTip("Sortie en écho vers le morceau suivant (→) · 2 appuis rapides : coupe nette")
        for b in (self.btn_play, self.btn_stop33, self.btn_pullup, self.btn_next):
            b.setIconSize(QSize(22, 22))
            b.setFixedHeight(58)
            row3.addWidget(b)
        # au milieu : l'égaliseur, remplacé par le curseur A → B pendant un mix ; messages dessous
        cv = QVBoxLayout()
        cv.setContentsMargins(14, 0, 14, 0)
        cv.setSpacing(3)
        self.eq = Equalizer(lambda: self.engine)
        self.eq.setToolTip("Égaliseur : la musique en direct")
        self.mix_badge = MixBadge()
        self.live = QStackedWidget()
        self.live.setFixedHeight(38)
        for wd in (self.eq, self.mix_badge):
            hold = QFrame()
            hold.setObjectName("player")
            hl = QHBoxLayout(hold)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(wd)
            self.live.addWidget(hold)
        self.mix_badge.active_changed.connect(lambda on: self.live.setCurrentIndex(1 if on else 0))
        cv.addWidget(self.live)
        self.status = ElideLabel("")
        self.status.setAlignment(Qt.AlignCenter)
        self._ss(self.status, "color:#8a8a9c; font-size:12px;")
        cv.addWidget(self.status)
        row3.addLayout(cv, 1)
        self.btn_hl = QPushButton("★ Temps forts")
        self.btn_hl.setObjectName("hl")
        self.btn_hl.setCheckable(True)
        self.btn_hl.setToolTip("Ne mixer que les meilleurs moments de chaque morceau (refrain / drop),\n"
                               "sans les longues intros et outros. Activable à tout moment :\n"
                               "s'applique dès le prochain enchaînement. (H)")
        self.btn_dj = QPushButton("⇅ Flow DJ")
        self.btn_dj.setObjectName("hl")
        self.btn_dj.setCheckable(True)
        self.btn_dj.setToolTip("Flow DJ : l'appli choisit elle-même l'ordre des morceaux pour des\n"
                               "enchaînements fluides — tempos proches (≤ 5 %), tonalités compatibles,\n"
                               "énergie qui monte. Les demandes « Jouer ensuite » restent prioritaires. (D)")
        self.btn_hl.setChecked(bool(self.settings.get("highlights")))
        self.btn_dj.setChecked(bool(self.settings.get("dj_order")))
        for b in (self.btn_hl, self.btn_dj):
            b.setFixedHeight(58)
            row3.addWidget(b)
        tip = ("Durée des transitions : Auto (l'appli choisit selon les morceaux)\n"
               "ou de 2 à 15 secondes. L'appli garde des mesures entières pour rester\n"
               "dans le rythme, et raccourcit si des clés frottent ou s'il y a des paroles.")
        self.mix_len = QSlider(Qt.Horizontal)
        self.mix_len.setObjectName("mix")
        self.mix_len.setRange(1, 15)            # 1 = Auto, puis 2 à 15 secondes
        ms = self.settings.get("mix_seconds")
        self.mix_len.setValue(int(ms) if ms else 1)
        self.mix_len.setPageStep(1)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(int(self.settings.get("volume", 0.9) * 100))
        self.mix_len_label = StableLabel("Auto")
        self.volume_label = StableLabel(str(self.volume.value()))
        self.slider_boxes = []
        for name, sl, val, t in (("Transition", self.mix_len, self.mix_len_label, tip),
                                 ("Volume", self.volume, self.volume_label, "Volume")):
            box = QFrame()
            box.setObjectName("player")
            bv = QVBoxLayout(box)
            bv.setContentsMargins(9, 6, 0, 6)
            bv.setSpacing(5)
            bh = QHBoxLayout()
            nl = QLabel(name)
            nl.setObjectName("slab")
            val.setObjectName("mixlen")
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            val.setMinimumWidth(34)
            bh.addWidget(nl)
            bh.addStretch(1)
            bh.addWidget(val)
            bv.addLayout(bh)
            bv.addWidget(sl)
            for x in (box, nl, val, sl):
                x.setToolTip(t)
            self.slider_boxes.append(box)
            row3.addWidget(box)
        self._show_mix_len(self.mix_len.value())
        pv.addLayout(row3, 1)
        v.addWidget(player)

        self._update_buttons()

    def _update_logo(self):
        self.logo.setText("<span style='font-family:Inter Display;font-size:27px;font-weight:900;"
                          f"letter-spacing:-1px'>MIX<span style='color:{tc('#00e4fe')}'>APP</span></span>")

    def _connect(self):
        self.search_box.textChanged.connect(self._on_search_changed)
        self._search_timer = QTimer(self, singleShot=True, interval=150)
        self._search_timer.timeout.connect(self.run_search)
        self.btn_folders.clicked.connect(self.show_folders)
        self.playlist_list.currentItemChanged.connect(self._on_playlist_selected)
        self.playlist_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.playlist_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.playlist_list.customContextMenuRequested.connect(self._playlist_menu)
        self.table.itemDoubleClicked.connect(lambda *_: self.on_double_click())
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.btn_play_here.clicked.connect(self.play_from_selection)
        self.btn_play_next.clicked.connect(lambda: self.queue_selected(front=True))
        self.btn_enqueue.clicked.connect(lambda: self.queue_selected(front=False))
        self.btn_remove.clicked.connect(self.remove_from_queue)
        self.btn_up.clicked.connect(lambda: self.move_in_queue(-1))
        self.btn_down.clicked.connect(lambda: self.move_in_queue(+1))
        self.btn_play.clicked.connect(self.play_pause)
        self.btn_stop33.clicked.connect(lambda: self.styled_stop("turntable"))
        self.btn_pullup.clicked.connect(lambda: self.styled_stop("pullup"))
        self.btn_next.clicked.connect(self.skip)
        self.btn_view.toggled.connect(self._on_view)
        QShortcut(QKeySequence(Qt.Key_V), self, activated=self.btn_view.toggle)
        self._build_prep_banner()
        self._connect_moods()
        self.bus.vibe_progress.connect(self._on_vibe_progress)
        QShortcut(QKeySequence(Qt.Key_M), self, activated=lambda: self.tab_mood.setChecked(True))
        self.bus.drop_ready.connect(self._on_drop_ready)
        self.bus.after_used.connect(self._on_after_used)
        self._sc_diag = QShortcut(QKeySequence("Ctrl+Shift+D"), self, context=Qt.ApplicationShortcut)
        self._sc_diag.activated.connect(lambda: self.run_diagnostic())
        self._sc_diag2 = QShortcut(QKeySequence("F12"), self, context=Qt.ApplicationShortcut)
        self._sc_diag2.activated.connect(lambda: self.run_diagnostic())
        self._cpu_hist, self._last_auto_diag = [], 0.0
        self._cpu_timer = QTimer(self)
        self._cpu_timer.timeout.connect(self._watch_cpu)
        self._cpu_timer.start(5000)
        self.deck.style_chosen.connect(self._on_pad_style)
        self.deck.action.connect(self._on_pad_action)
        self.deck.mode_changed.connect(self._on_anim_mode)
        self.deck.drawer_btn.toggled.connect(self._on_drawer)
        if self.settings.get("view") == "platines":
            self.btn_view.setChecked(True)
        self.btn_full.clicked.connect(self.toggle_fullscreen)
        self.btn_hl.toggled.connect(lambda _: self._on_highlights())
        self.btn_dj.toggled.connect(lambda _: self._on_dj())
        self.volume.valueChanged.connect(self._on_volume)
        self._dupes_timer = QTimer(self, singleShot=True, interval=1500)
        self._dupes_timer.timeout.connect(self.check_dupes)
        self.dupes_btn.clicked.connect(self.show_dupes)
        QTimer.singleShot(2500, self.check_dupes)
        self._mix_len_timer = QTimer(self, singleShot=True, interval=350)
        self._mix_len_timer.timeout.connect(self._apply_mix_len)
        self.mix_len.valueChanged.connect(self._on_mix_len)
        self.theme_switch.toggled.connect(self._on_theme)
        QShortcut(QKeySequence(Qt.Key_T), self,
                  activated=lambda: self.theme_switch.setLight(not self.theme_switch.light))

        self.bus.log.connect(self._on_log)
        self.bus.library_changed.connect(self._on_library_changed)
        self.bus.analysis_progress.connect(self._on_analysis_progress)
        self.bus.playback_ready.connect(self._on_playback_ready)
        self.bus.cover_ready.connect(self._on_cover_ready)
        self.bus.info_ready.connect(self._on_info_ready)
        self._hl_refresh = QTimer(self, singleShot=True, interval=400)
        self._hl_refresh.timeout.connect(self._update_playlist_header)
        self.bus.hl_ready.connect(self._hl_refresh.start)

        QShortcut(QKeySequence.Find, self, activated=lambda: (self.search_box.setFocus(),
                                                               self.search_box.selectAll()))
        for seq in (QKeySequence("Ctrl+Right"), QKeySequence(Qt.Key_MediaNext)):
            QShortcut(seq, self, activated=self.skip, context=Qt.ApplicationShortcut)
        QShortcut(QKeySequence(Qt.Key_MediaPlay), self, activated=self.play_pause,
                  context=Qt.ApplicationShortcut)
        QShortcut(QKeySequence(Qt.Key_MediaTogglePlayPause), self, activated=self.play_pause,
                  context=Qt.ApplicationShortcut)
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self.play_pause)
        QShortcut(QKeySequence(Qt.Key_S), self, activated=lambda: self.styled_stop("turntable"))
        QShortcut(QKeySequence(Qt.Key_P), self, activated=lambda: self.styled_stop("pullup"))
        QShortcut(QKeySequence(Qt.Key_Right), self, activated=self.skip)
        QShortcut(QKeySequence(Qt.Key_H), self, activated=self.btn_hl.toggle)
        QShortcut(QKeySequence(Qt.Key_D), self, activated=self.btn_dj.toggle)
        for seq in (QKeySequence(Qt.Key_F11), QKeySequence("Ctrl+Meta+F")):
            QShortcut(seq, self, activated=self.toggle_fullscreen)
        QShortcut(QKeySequence(Qt.Key_Escape), self,
                  activated=lambda: self.isFullScreen() and self.toggle_fullscreen())
        QShortcut(QKeySequence(Qt.Key_Return), self.table, activated=lambda: self.queue_selected(True))
        QShortcut(QKeySequence("Ctrl+Return"), self.table, activated=lambda: self.queue_selected(False))
        QShortcut(QKeySequence(Qt.Key_Delete), self.queue_list, activated=self.remove_from_queue)
        QShortcut(QKeySequence(Qt.Key_Backspace), self.queue_list, activated=self.remove_from_queue)
        self.search_box.returnPressed.connect(lambda: (self.table.setFocus(), self.table.selectRow(0)))

        self.ui_timer = QTimer(self, interval=200)
        self.ui_timer.timeout.connect(self.refresh_player)
        self.ui_timer.start()
        self._session_timer = QTimer(self, interval=5000)
        self._session_timer.timeout.connect(self._save_session)
        self._session_timer.start()
        QTimer.singleShot(6000, self._check_update)

    # ---------------------------------------------------------------- démarrage / dossiers

    def _startup(self):
        self._follow_moved_roots()
        roots = [r for r in self.settings.get("roots", []) if Path(r).is_dir()]
        if not roots:
            QMessageBox.information(
                self, APP_NAME,
                "Bienvenue !\n\nChoisis le dossier qui contient ta musique.\n"
                "Chaque sous-dossier contenant des MP3 deviendra une playlist.")
            self.choose_folders()
        else:
            self.start_library_tasks()
            self._offer_resume()

    # ------------------------------------------------------------ reprise après coupure

    def _session_file(self):
        return db.data_dir() / "soiree.json"

    def _save_session(self):
        """Toutes les 5 s pendant la musique : de quoi reprendre la soirée si
        l'appli se ferme par accident. Effacé quand la musique s'arrête normalement."""
        eng = self.engine
        if eng is None or eng.finished or eng.stopping and not eng.pausing:
            return
        t, pos = eng.now_playing()
        if t is None:
            return
        with eng.lock:
            nxt = [eng.pending.b.row] if eng.pending is not None and eng.pending.b is not None else []
            data = {"quand": time.time(), "id": t.id, "path": t.row["path"], "pos": round(pos, 1),
                    "dossier": eng.source_of(t.row),
                    "demandes": [r["id"] for r in nxt + list(eng.priority) if r["id"] != t.id],
                    "suite": [r["id"] for r in eng.auto[eng.auto_idx:]],
                    "joues": [r["id"] for r in eng.history]}
        try:
            tmp = self._session_file().with_suffix(".tmp")
            tmp.write_text(json.dumps(data), "utf-8")
            os.replace(tmp, self._session_file())       # jamais de fichier à moitié écrit
        except OSError:
            pass

    def _clear_session(self):
        try:
            self._session_file().unlink()
        except OSError:
            pass

    def _load_session(self):
        """La soirée interrompue (moins de 12 h), avec ses morceaux encore présents."""
        try:
            d = json.loads(self._session_file().read_text("utf-8"))
            if time.time() - d["quand"] > 12 * 3600:
                raise ValueError("trop ancienne")
            ids = [d["id"], *d["demandes"], *d["suite"], *d["joues"]]
            rows = {}
            for i in dict.fromkeys(ids):
                r = self.conn.execute("SELECT * FROM tracks WHERE id=?", (i,)).fetchone()
                if r is not None:
                    rows[i] = dict(r)
            cur = rows.get(d["id"])
            if cur is None or cur["path"] != d["path"] or not Path(cur["path"]).exists():
                raise ValueError("morceau absent")
        except (OSError, ValueError, KeyError, TypeError):
            self._clear_session()
            return None
        for k in ("demandes", "suite", "joues"):
            d[k] = [rows[i] for i in d[k] if i in rows]
        d["row"] = cur
        return d

    def _offer_resume(self):
        if self.engine is not None or os.environ.get("MIXAPP_TOUR"):
            return
        d = self._load_session()
        if d is None:
            return
        from PySide6.QtWidgets import QCheckBox, QDialog
        dlg = QDialog(self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setModal(True)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(24, 22, 24, 20)
        head = QHBoxLayout()
        head.setSpacing(18)
        r = d["row"]
        cov = neon.CoverView()
        cov.setFixedSize(96, 96)
        data = None
        try:
            data = covers.get_cover(r, self.logos, online=False)
        except Exception:
            pass
        pm = QPixmap()
        if not (data and pm.loadFromData(data)):
            pm = artwork.generate(r.get("title") or r["filename"], r.get("artist") or "", 300)
        cov.setPixmap(pm)
        head.addWidget(cov, alignment=Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        title = QLabel("La soirée s'est interrompue")
        title.setObjectName("nowTitle")
        col.addWidget(title)
        h = time.localtime(d["quand"])
        n = len(d["demandes"]) + len(d["suite"])
        art = f" · {r['artist']}" if r.get("artist") else ""
        txt = f"À {h.tm_hour} h {h.tm_min:02d}, pendant « {r.get('title') or r['filename']} »{art}"
        if d.get("dossier"):
            txt += f"\nPlaylist « {self._display_name(d['dossier'])} »"
            txt += f" · encore {_plural(n)} à suivre" if n else " · c'était le dernier morceau"
        sub = QLabel(txt)
        sub.setObjectName("nowInfo")
        sub.setWordWrap(True)
        col.addWidget(sub)
        q = QLabel("Reprendre là où la musique s'est arrêtée ?")
        q.setContentsMargins(0, 8, 0, 2)
        col.addWidget(q)
        soft = QCheckBox("Reprendre 10 s avant, en fondu")
        soft.setChecked(True)
        col.addWidget(soft)
        head.addLayout(col, 1)
        v.addLayout(head)
        v.addSpacing(12)
        row = QHBoxLayout()
        row.addStretch(1)
        new, go = QPushButton("Nouvelle soirée"), QPushButton("Reprendre la soirée")
        go.setObjectName("primary")
        go.setDefault(True)
        new.setAutoDefault(False)
        new.clicked.connect(dlg.reject)
        go.clicked.connect(dlg.accept)
        row.addWidget(new)
        row.addWidget(go)
        v.addLayout(row)
        dlg.setFixedWidth(600)
        self._resume_dialog = dlg
        ok = dlg.exec()
        self._resume_dialog = None
        if ok:
            self._resume(d, soft.isChecked())
        else:
            self._clear_session()

    def _resume(self, d, soft):
        rows = [d["row"]] + [r for r in d["suite"] if r["id"] != d["id"]]
        self.now_info.setText("Reprise de la soirée…")
        for i in range(self.playlist_list.count()):            # rouvre la playlist en cours
            if self.playlist_list.item(i).data(Qt.UserRole) == d.get("dossier"):
                self.playlist_list.setCurrentRow(i)
        self.played_ids |= {r["id"] for r in d["joues"]} - {d["id"]}
        for r in rows:
            r["_src"] = d.get("dossier") or r["folder"]
        if str(d.get("dossier")).startswith("mood:") and d["dossier"][5:] in moods.BY_ID:
            self.tab_mood.setChecked(True)
            self.show_mood(d["dossier"][5:], rows)

        def setup(eng):
            with eng.lock:
                eng.history[:0] = [r for r in d["joues"] if r["id"] != d["id"]]
                eng.priority.extend(d["demandes"])
            eng.seek(max(0.0, d["pos"] - (10.0 if soft else 0.0)))
            if soft:
                eng.volume = 0.0                               # le son remonte en 3 s (voir _fade_in)
        self._launch(rows, 0, setup, soft)

    def _fade_in(self):
        """Remonte le volume de zéro à la réglette en 3 s."""
        t0, eng = time.time(), self.engine

        def step():
            if self.engine is not eng or eng is None:
                return
            k = min(1.0, (time.time() - t0) / 3.0)
            eng.volume = self.volume.value() / 100 * k
            if k < 1.0:
                QTimer.singleShot(40, step)
        step()

    def choose_folders(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de musique à ajouter",
                                             str(Path.home() / "Music"))
        if d:
            self.add_folders([d])

    def add_folders(self, dirs):
        """Ajoute des dossiers de musique (bouton ou glisser-déposer)."""
        roots = self.settings.setdefault("roots", [])
        added = []
        for d in dirs:
            d = str(Path(d).resolve())
            inside = any(library.under(d, r) for r in roots)
            if not inside:
                # un dossier parent remplace ses sous-dossiers déjà ajoutés
                roots[:] = [r for r in roots if not library.under(r, d, strict=True)]
                roots.append(d)
                added.append(d)
        # ajouter à nouveau un dossier = remettre les playlists retirées qu'il contient
        rem = self.settings.get("removed", [])
        back = [f for f in rem for d in dirs
                if library.under(f, Path(d).resolve())]
        if back:
            self.settings["removed"] = [f for f in rem if f not in back]
        save_settings(self.settings)
        if self.observer is not None and (added or back):
            try:
                self.observer.stop()
            except Exception:
                pass
            self.observer = None
        if added:
            self.status.setText(f"Ajout de {len(added)} dossier(s)…")
        elif back:
            self.status.setText(f"{len(back)} playlist{'s' if len(back) > 1 else ''} remise"
                                f"{'s' if len(back) > 1 else ''} : nouvelle analyse en cours…")
        else:
            self.status.setText("Dossier déjà dans la bibliothèque")
        self.start_library_tasks()

    # ------------------------------------------------------------ dossiers et playlists retirées

    def _removed(self):
        return list(self.settings.get("removed", []))

    def _upcoming_rows(self):
        try:
            return [r for _, r in self.engine.upcoming(3)]
        except Exception:
            return []

    def _watch_cpu(self):
        """Si l'appli consomme beaucoup pendant une minute, un diagnostic est
        enregistré tout seul (au plus une fois par demi-heure)."""
        now, c = time.time(), os.times()
        cpu = c.user + c.system
        hist = self._cpu_hist
        hist.append((now, cpu))
        while hist and now - hist[0][0] > 60:
            hist.pop(0)
        if len(hist) < 10 or getattr(self, "_diag_running", False):
            return
        rate = (hist[-1][1] - hist[0][1]) / max(1e-6, hist[-1][0] - hist[0][0]) * 100
        if rate > 70 and now - self._last_auto_diag > 1800:
            self._last_auto_diag = now
            self.run_diagnostic(auto=True)

    def run_diagnostic(self, auto=False):
        """⌘⇧D / Ctrl+Maj+D : mesure de 15 s, résultat dans Téléchargements."""
        if getattr(self, "_diag_running", False):
            return
        from . import diag
        self._diag_running = True
        if not auto:
            self.status.setText("Diagnostic en cours (15 s)… continue comme d'habitude")

        def done(path):
            self._diag_running = False
            if not auto:
                self.status.setText(f"Diagnostic enregistré : {path}" if path else "Diagnostic : écriture impossible")
        diag.run(self, done)

    def _restart_watch(self):
        if self.observer is not None:
            try:
                self.observer.stop()
            except Exception:
                pass
            self.observer = None

    def _forget(self, folder, recursive):
        """MixApp oublie un dossier : base, analyses et pochettes de ses morceaux.
        Aucun fichier de musique n'est touché."""
        gone = library.forget(self.conn, folder, recursive)
        paths = {g["path"] for g in gone}
        keys = {self._hl_key(g) for g in gone}
        import hashlib
        cdir = covers.cache_dir()
        for pth in paths:
            k = hashlib.md5(pth.encode("utf-8")).hexdigest()
            for f in cdir.glob(k + ".*"):
                try:
                    f.unlink()
                except OSError:
                    pass
        for k in keys:
            try:
                self.vocal_cache.mem.pop(k, None)
                self.vocal_cache._file(k).unlink(missing_ok=True)
            except OSError:
                pass
            self._hl_store.pop(k, None)
            self.info_cache.data.pop(k, None)
        try:
            self._hl_file.write_text(json.dumps(self._hl_store))
            self.info_cache.path.write_text(json.dumps(self.info_cache.data, ensure_ascii=False))
        except Exception:
            pass
        hidden = self.settings.get("hidden", {})
        for f in list(hidden):
            if library.nfc(f) == library.nfc(folder) or (recursive and library.under(f, folder, strict=True)):
                hidden.pop(f, None)
        return gone

    def _after_forget(self, folders):
        if self.current_folder and any(
                library.under(self.current_folder.removeprefix(library.ALL), f)
                for f in folders):
            self.current_folder = None
            self._fill_table([], False)
        self.refresh_playlists(keep=True)
        if self.current_folder is None and self.playlist_list.count():
            self.playlist_list.setCurrentRow(0)
        save_settings(self.settings)
        self._on_analysis_progress(0, 0)

    def _ask(self, title, text, ok_text, icon="turntable"):
        """Petite fenêtre de confirmation au style de l'appli ; « Annuler » par défaut."""
        from PySide6.QtWidgets import QDialog
        dlg = QDialog(self)
        dlg.setWindowTitle(APP_NAME)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(22, 20, 22, 18)
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(make_icon(icon, 30, tc("#00e4fe")).pixmap(30, 30))
        head.addWidget(ic, alignment=Qt.AlignTop)
        col = QVBoxLayout()
        t = QLabel(title)
        t.setObjectName("nowTitle")
        col.addWidget(t)
        sub = QLabel(text)
        sub.setObjectName("nowInfo")
        col.addWidget(sub)
        head.addSpacing(10)
        head.addLayout(col, 1)
        v.addLayout(head)
        v.addSpacing(10)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Annuler")
        ok = QPushButton(ok_text)
        ok.setObjectName("primary")
        for b in (cancel, ok):
            b.setAutoDefault(False)
            row.addWidget(b)
        cancel.setDefault(True)
        cancel.clicked.connect(dlg.reject)
        ok.clicked.connect(dlg.accept)
        v.addLayout(row)
        dlg.setStyleSheet(theme.css("QDialog { background: #0f0f16; }"))
        cancel.setFocus()
        return dlg.exec() == QDialog.Accepted

    def remove_playlist(self, folder):
        self.remove_playlists([folder])

    def remove_playlists(self, folders):
        folders = list(dict.fromkeys(m for f in folders for m in library.members(self.conn, f)))
        saved = [f for f in folders if f.startswith(library.SAVED)]
        if saved:                               # playlists de MixApp : la liste seulement
            names = ", ".join(f"« {self._display_name(f)} »" for f in saved)
            if not self._ask("Supprimer cette playlist de MixApp ?" if len(saved) == 1 else
                             f"Supprimer ces {len(saved)} playlists de MixApp ?",
                             f"{names}\nSeule la liste est oubliée : les morceaux restent dans leurs playlists\n"
                             "d'origine et aucun fichier n'est touché.", "Supprimer la liste"):
                return
            for f in saved:
                library.delete_list(self.conn, f)
            if self.current_folder in saved:
                self.current_folder = None
                self._fill_table([], False)
            self.refresh_playlists(keep=True)
            if self.current_folder is None and self.playlist_list.count():
                self.playlist_list.setCurrentRow(0)
            folders = [f for f in folders if f not in saved]
            if not folders:
                return
        n = sum(len(library.playlist_tracks(self.conn, f)) for f in folders)
        mx = f"{n} morceau{'x' if n > 1 else ''}"
        if len(folders) == 1:
            name = self._display_name(folders[0])
            title, ok = f"Retirer « {name} » de MixApp ?", "Retirer la playlist"
            text = (f"{mx} · leurs fichiers restent sur ton ordinateur.\n"
                    "La playlist n'apparaîtra plus, même si le dossier est toujours là.\n")
            done = f"« {name} » retirée de MixApp (fichiers intacts)"
        else:
            title, ok = f"Retirer ces {len(folders)} playlists de MixApp ?", "Retirer les playlists"
            text = (f"{mx} en tout · leurs fichiers restent sur ton ordinateur.\n"
                    "Ces playlists n'apparaîtront plus, même si les dossiers sont toujours là.\n")
            done = f"{len(folders)} playlists retirées de MixApp (fichiers intacts)"
        if not self._ask(title, text + "Pour les retrouver : Dossiers de musique… › Playlists retirées.", ok):
            return
        rem = self.settings.setdefault("removed", [])
        for folder in folders:
            if folder not in rem:
                rem.append(folder)
            self._forget(folder, recursive=False)
        self._restart_watch()
        self._after_forget(folders)
        self.start_library_tasks()
        self.status.setText(done)

    def restore_playlist(self, folder):
        rem = self.settings.setdefault("removed", [])
        if folder in rem:
            rem.remove(folder)
        save_settings(self.settings)
        self._restart_watch()
        self.start_library_tasks()

    def remove_root(self, root, ask=True):
        if ask and not self._ask(f"Retirer le dossier « {Path(root).name} » ?",
                                 "MixApp oublie ce dossier et toutes ses playlists.\n"
                                 "Aucun fichier n'est supprimé de ton ordinateur ;\n"
                                 "tu pourras l'ajouter à nouveau plus tard.",
                                 "Retirer le dossier"):
            return False
        roots = self.settings.setdefault("roots", [])
        if root in roots:
            roots.remove(root)
        self.settings["removed"] = [f for f in self.settings.get("removed", [])
                                    if not library.under(f, root)]
        self._forget(root, recursive=True)
        self._restart_watch()
        self._after_forget([root])
        self.start_library_tasks()
        return True

    def _root_stats(self, root):
        rows = self.conn.execute("SELECT folder FROM tracks").fetchall()
        r = Path(root)
        folders = [library.nfc(x[0]) for x in rows if library.under(x[0], r)]
        return len(set(folders)), len(folders)

    def show_folders(self):
        """Fenêtre « Dossiers de musique » : ajouter, retirer, oublier les
        dossiers introuvables, remettre une playlist retirée."""
        from PySide6.QtWidgets import QDialog, QScrollArea
        dlg = QDialog(self)
        dlg.setWindowTitle("Dossiers de musique")
        dlg.setMinimumWidth(750)
        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(10)
        title = QLabel("Dossiers de musique")
        title.setObjectName("nowTitle")
        outer.addWidget(title)
        sub = QLabel("Chaque sous-dossier contenant des MP3 devient une playlist. "
                     "Retirer un dossier ne supprime aucun fichier : MixApp l'oublie, c'est tout.")
        sub.setWordWrap(True)
        sub.setObjectName("nowInfo")
        outer.addWidget(sub)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("fbody")
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 4, 0, 4)
        v.setSpacing(10)
        area.setWidget(body)
        outer.addWidget(area, 1)
        bottom = QHBoxLayout()
        add = QPushButton("Ajouter un dossier…")
        prep_all = QPushButton("Tout préparer")
        prep_all.setToolTip("Analyse complète de toute la bibliothèque, une fois pour toutes")
        prep_all.setAutoDefault(False)
        prep_all.clicked.connect(lambda: (self.prepare(None), dlg.accept()))
        clean = QPushButton()
        close = QPushButton("Fermer")
        close.setObjectName("primary")
        for b in (add, clean, close):
            b.setAutoDefault(False)
        close.setDefault(True)
        bottom.addWidget(add)
        bottom.addWidget(prep_all)
        bottom.addStretch(1)
        bottom.addWidget(clean)
        bottom.addWidget(close)
        outer.addLayout(bottom)

        def short(p):
            home = str(Path.home())
            return "~" + p[len(home):] if p.startswith(home) else p

        def why(p):
            pp = Path(p)
            on_drive = (sys.platform == "darwin" and str(pp).startswith("/Volumes/")) or \
                       (sys.platform.startswith("win") and pp.drive and not Path(pp.drive + "\\").exists())
            return "disque débranché ?" if on_drive else "dossier supprimé ou déplacé"

        def build():
            while v.count():
                it = v.takeAt(0)
                wdg = it.widget()
                if wdg is not None:
                    wdg.hide()
                    wdg.setParent(None)
                    wdg.deleteLater()
            roots = list(self.settings.get("roots", []))
            missing = [r for r in roots if not Path(r).is_dir()]
            for r in roots:
                lost = r in missing
                fr = QFrame()
                fr.setObjectName("frowLost" if lost else "frow")
                h = QHBoxLayout(fr)
                h.setContentsMargins(14, 10, 10, 10)
                col = QVBoxLayout()
                col.setSpacing(1)
                t = QLabel(("⚠  " if lost else "") + (Path(r).name or r))
                t.setObjectName("fTitle")
                col.addWidget(t)
                pl = QLabel(short(r))
                pl.setObjectName("fPath")
                col.addWidget(pl)
                npl, ntr = self._root_stats(r)
                info = f"{npl} playlist{'s' if npl > 1 else ''} · {ntr} morceau{'x' if ntr > 1 else ''}"
                il = QLabel(f"Introuvable ({why(r)}) · {info}" if lost else info)
                il.setObjectName("fWarn" if lost else "fInfo")
                col.addWidget(il)
                h.addLayout(col, 1)
                b = QPushButton("Retirer")
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, r=r: (self.remove_root(r), build()))
                h.addWidget(b, alignment=Qt.AlignVCenter)
                v.addWidget(fr)
            if not roots:
                e = QLabel("Aucun dossier pour l'instant : clique sur « Ajouter un dossier… ».")
                e.setObjectName("fInfo")
                v.addWidget(e)
            rem = [f for f in self.settings.get("removed", [])]
            if rem:
                sec = QLabel("PLAYLISTS RETIRÉES")
                sec.setObjectName("fSec")
                v.addSpacing(4)
                v.addWidget(sec)
                for f in rem:
                    fr = QFrame()
                    fr.setObjectName("frow")
                    h = QHBoxLayout(fr)
                    h.setContentsMargins(14, 6, 10, 6)
                    lb = QLabel(f"{self._display_name(f)}  <span style='color:{tc('#8a8a9c')}'>· {short(f)}</span>")
                    h.addWidget(lb, 1)
                    b = QPushButton("Remettre")
                    b.setAutoDefault(False)
                    b.clicked.connect(lambda _=False, f=f: (self.restore_playlist(f), build()))
                    h.addWidget(b)
                    v.addWidget(fr)
            v.addStretch(1)
            clean.setText(f"Oublier les dossiers introuvables ({len(missing)})")
            clean.setVisible(bool(missing))
            body.adjustSize()
            area.setMinimumHeight(min(440, body.sizeHint().height() + 8))

        def forget_missing():
            missing = [r for r in self.settings.get("roots", []) if not Path(r).is_dir()]
            n = len(missing)
            if not missing or not self._ask(
                    f"Oublier {n} dossier{'s' if n > 1 else ''} introuvable{'s' if n > 1 else ''} ?",
                    "Leurs playlists disparaissent de MixApp.\n"
                    "Si c'est un disque débranché, rien n'est perdu : rebranche-le\n"
                    "et ajoute le dossier à nouveau.", "Oublier"):
                return
            for r in missing:
                self.remove_root(r, ask=False)
            build()

        add.clicked.connect(lambda: (self.choose_folders(), build()))
        clean.clicked.connect(forget_missing)
        close.clicked.connect(dlg.accept)
        dlg.setStyleSheet(theme.css("""
            QDialog { background: #0f0f16; }
            QWidget#fbody, QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }
            QFrame#frow, QFrame#frowLost { background: #171722; border: 1px solid #2b2b3a; border-radius: 10px; }
            QFrame#frowLost { border-color: #ffae1b; }
            QFrame#frow QLabel, QFrame#frowLost QLabel { background: transparent; border: none; }
            QLabel#fTitle { font-weight: 600; }
            QLabel#fPath, QLabel#fInfo { color: #8a8a9c; font-size: 12px; }
            QLabel#fWarn { color: #ffae1b; font-size: 12px; }
            QLabel#fSec { color: #8a8a9c; font-size: 11px; font-weight: 600; letter-spacing: 1px; }
        """))
        build()
        self._folders_dialog = dlg
        dlg.exec()
        self._folders_dialog = None

    def _playlist_menu(self, pos):
        it = self.playlist_list.itemAt(pos)
        if it is None:
            return
        # jamais une playlist que la recherche cache
        sel = [x for x in self.playlist_list.selectedItems() if not x.isHidden()]
        if it in sel and len(sel) > 1:                  # plusieurs playlists sélectionnées
            folders = [x.data(Qt.UserRole) for x in sel]
            n = len(folders)
            menu = QMenu(self)
            a_prep = menu.addAction(f"Préparer ces {n} playlists (analyse complète)")
            menu.addSeparator()
            a_rem = menu.addAction(f"Retirer ces {n} playlists de MixApp…")
            act = menu.exec(self.playlist_list.viewport().mapToGlobal(pos))
            if act is a_prep:
                self.prepare(folders)
            elif act is a_rem:
                self.remove_playlists(folders)
            return
        folder = it.data(Qt.UserRole)
        menu = QMenu(self)
        a_play = menu.addAction("Lire cette playlist")
        a_prep = menu.addAction("Préparer cette playlist (analyse complète)")
        a_show = menu.addAction("Afficher dans le Finder" if sys.platform == "darwin"
                                else "Afficher dans l'Explorateur")
        menu.addSeparator()
        a_rem = menu.addAction("Retirer de MixApp…")
        real = folder[len(library.ALL):] if folder.startswith(library.ALL) else folder
        a_show.setEnabled(Path(real).is_dir())
        act = menu.exec(self.playlist_list.viewport().mapToGlobal(pos))
        if act is a_play:
            self.playlist_list.setCurrentItem(it)
            self.table.clearSelection()
            self.play_from_selection()
        elif act is a_show:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(real))
        elif act is a_rem:
            self.remove_playlist(folder)
        elif act is a_prep:
            self.prepare([folder])

    def eventFilter(self, obj, ev):
        # Espace / → dans les listes : ce sont les touches du lecteur (sinon la
        # liste les « mange » pour sa propre navigation, surtout sous Windows)
        if ev.type() == ev.Type.KeyPress and obj in (self.table, self.queue_list, self.playlist_list) \
                and not ev.modifiers():
            if ev.key() == Qt.Key_Space:
                self.play_pause()
                return True
            if ev.key() == Qt.Key_Right:
                self.skip()
                return True
            if obj is self.queue_list and ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
                self.remove_from_queue()
                return True
        if obj is self.playlist_list.viewport():
            t = ev.type()
            if t in (ev.Type.DragEnter, ev.Type.DragMove):
                md = ev.mimeData()
                if md.hasUrls() and any(Path(u.toLocalFile()).is_dir() for u in md.urls()):
                    ev.acceptProposedAction()
                    self.playlist_list.setStyleSheet("QListWidget { border: 2px dashed #00e5ff; border-radius: 10px; }")
                    return True
            elif t == ev.Type.DragLeave:
                self.playlist_list.setStyleSheet("")
            elif t == ev.Type.Drop:
                self.playlist_list.setStyleSheet("")
                dirs = [u.toLocalFile() for u in ev.mimeData().urls()
                        if Path(u.toLocalFile()).is_dir()]
                if dirs:
                    ev.acceptProposedAction()
                    self.add_folders(dirs)
                    return True
        return super().eventFilter(obj, ev)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def start_library_tasks(self):
        """Scan + analyse en arrière-plan, puis surveillance des dossiers."""
        if self._sync_timer is None:
            self._sync_timer = QTimer(self, interval=20_000)
            self._sync_timer.timeout.connect(self._check_roots)
            self._sync_timer.start()
            QApplication.instance().applicationStateChanged.connect(self._on_app_state)
        roots = self._live_roots()
        if not roots:
            return
        self._run_scan_and_analysis(roots)
        if self.observer is None:
            self._watched = roots
            try:
                self.observer = library.watch(lambda: db.connect(self.db_path), roots,
                                              on_change=self._after_watch_change,
                                              exclude=self._removed)
            except Exception as e:  # watchdog absent ou dossier inaccessible
                self.bus.log.emit(f"Surveillance des dossiers indisponible : {e}")

    def _live_roots(self):
        return [r for r in self.settings.get("roots", []) if Path(r).is_dir()]

    def _follow_moved_roots(self) -> bool:
        """Dossier de musique renommé ou déplacé d'un cran : MixApp le suit tout seul."""
        try:
            moved = library.follow_roots(self.conn, self.settings.get("roots", []))
        except Exception:
            sys.excepthook(*sys.exc_info())
            return False
        if not moved:
            return False
        new = []
        for x in [moved.get(x, x) for x in self.settings["roots"]]:
            if not any(library.under(x, y) for y in new):
                new = [y for y in new if not library.under(y, x)] + [x]
        self.settings["roots"] = new

        def at(f):
            for a, b in moved.items():
                if library.under(f, a):
                    return str(Path(b, *Path(f).parts[len(Path(a).parts):]))
            return f
        self.settings["removed"] = [at(f) for f in self.settings.get("removed", [])]
        self.settings["hidden"] = {at(f): [at(x) for x in v]
                                   for f, v in self.settings.get("hidden", {}).items()}
        save_settings(self.settings)
        self._sync_note = " · dossier de musique retrouvé : " + ", ".join(Path(b).name for b in moved.values())
        return True

    def _check_roots(self):
        """Disque rebranché, dossier renommé… : la surveillance repart au bon endroit."""
        if len(self._live_roots()) < len(self.settings.get("roots", [])):
            self._follow_moved_roots()
        if self._live_roots() != self._watched:
            if self.observer is not None:
                try:
                    self.observer.stop()
                except Exception:
                    pass
                self.observer = None
            self._watched = self._live_roots()
            self.start_library_tasks()

    def _on_app_state(self, state):
        """Retour dans MixApp : relecture des dossiers (disques réseau, surveillance en
        panne…), jamais pendant que la musique joue."""
        if state != Qt.ApplicationActive:
            return
        self._check_roots()
        playing = self.engine is not None and not self.engine.paused
        if playing or self._analysis_running or time.time() - self._last_sync < 60:
            return
        self._last_sync = time.time()
        roots = self._live_roots()

        def work():
            try:
                conn = db.connect(self.db_path)
                try:
                    res = library.scan(conn, roots, self._removed())
                finally:
                    conn.close()
                if res.added or res.updated or res.removed:
                    self._after_watch_change(res)
            except Exception as e:
                self.bus.log.emit(f"⚠ {e}")
        if roots:
            threading.Thread(target=work, daemon=True).start()

    def _note_sync(self, res):
        bits = [f"{n} {w}{'s' if n > 1 else ''}" for n, w in (
            (res.added, "ajouté"), (res.moved, "déplacé"), (res.removed, "retiré"),
            (res.updated - res.moved, "modifié")) if n > 0]
        if bits:
            self._sync_note = f" · {time.strftime('%H:%M')} : " + ", ".join(bits)

    def _after_watch_change(self, res):
        # appelé depuis le fil de surveillance : le scan est fait, on l'affiche et on analyse le nouveau
        self._note_sync(res)
        self.bus.library_changed.emit()
        roots = self._live_roots()
        self._run_scan_and_analysis(roots)

    def _run_scan_and_analysis(self, roots):
        if self._analysis_running:
            self._analysis_again = True
            return
        self._analysis_running = True

        def work():
            try:
                while True:
                    self._analysis_again = False
                    conn = db.connect(self.db_path)
                    self.bus.log.emit("Lecture des dossiers…")
                    self._note_sync(library.scan(conn, roots, self._removed()))
                    self._last_sync = time.time()
                    self.bus.library_changed.emit()
                    paths = [r[0] for r in conn.execute("SELECT path FROM tracks")]
                    self.logos = covers.logo_hashes(paths)
                    analysis.analyze_library(
                        conn, progress=lambda d, t: self.bus.analysis_progress.emit(d, t),
                        should_stop=lambda: bool(self._prep.get("running")))
                    self._start_genres()
                    self._measure_vibes(conn)
                    conn.close()
                    self.bus.library_changed.emit()
                    if not self._analysis_again:
                        break
            except Exception as e:
                self.bus.log.emit(f"⚠ {e}")
            finally:
                self._analysis_running = False
                self.bus.analysis_progress.emit(0, 0)
        threading.Thread(target=work, daemon=True).start()

    def _on_analysis_progress(self, done, total):
        if self._prep.get("running"):
            return                          # la préparation affiche sa propre progression
        if total == 0:
            n = self.conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
            self.status.setText(f"{n} morceaux · bibliothèque à jour{self._sync_note}")
        else:
            self.status.setText(f"Analyse des morceaux : {done}/{total}")
        if total and done % 5 == 0:
            self._on_library_changed()

    def _on_library_changed(self):
        if self.engine is not None:
            try:
                self.engine.relocate({r["id"]: (r["path"], r["folder"], r["filename"]) for r in
                                      self.conn.execute("SELECT id, path, folder, filename FROM tracks")})
            except Exception:
                sys.excepthook(*sys.exc_info())
        self._dupes_timer.start()
        self.refresh_playlists(keep=True)
        if self.mode == "search":
            self.run_search()
        elif self.mode == "moods":
            self.count_moods()
        elif self.mode == "playlist" and self.current_folder:
            # une très longue liste n'est redessinée qu'une fois par demi-minute pendant l'analyse
            if len(self.shown_rows) > 1000 and self._analysis_running and time.time() - self._last_big_fill < 30:
                return
            self._last_big_fill = time.time()
            self.show_playlist(self.current_folder, keep_selection=True)

    def _on_log(self, msg):
        self.status.setText(msg)

    # ---------------------------------------------------------------- jaquettes

    def _placeholder(self, size: int) -> QPixmap:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0, 0, size, size, size * 0.05, size * 0.05)
        p.fillPath(path, QColor(tc("#171722")))
        p.setPen(QColor(tc("#5c5c6e")))
        f = QFont()
        f.setPixelSize(int(size * 0.45))
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignCenter, "♪")
        p.end()
        return pm

    def _rounded(self, data: bytes, size: int) -> QPixmap | None:
        src = QPixmap()
        if not src.loadFromData(data):
            return None
        src = src.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0, 0, size, size, size * 0.12, size * 0.12)
        p.setClipPath(path)
        p.drawPixmap((size - src.width()) // 2, (size - src.height()) // 2, src)
        p.end()
        return pm

    def want_cover(self, row: dict, urgent: bool = False):
        """Demande (sans bloquer) la jaquette d'un morceau."""
        if row["id"] in self.cover_pix:
            return
        with self._cover_lock:
            if urgent:
                self._cover_urgent.append(row)
            else:
                self._cover_wanted.setdefault(row["id"], row)
        self._cover_event.set()

    def _cover_worker(self):
        from . import qos
        qos.background()
        done = set()
        while True:
            self._cover_event.wait()
            with self._cover_lock:
                if self._cover_urgent:
                    r = self._cover_urgent.pop()
                elif self._cover_wanted:
                    r = self._cover_wanted.pop(next(iter(self._cover_wanted)))
                else:
                    self._cover_event.clear()
                    continue
            if r["id"] in done and r["id"] not in self._full_wanted:
                continue
            try:
                data = covers.get_cover(r, self.logos,
                                        online=self.settings.get("covers_online", True))
            except Exception:
                data = None
            done.add(r["id"])
            self.bus.cover_ready.emit(r["id"], data)

    # ------------------------------------------------------------ « le saviez-vous ? »
    def _show_info(self, r):
        key = self._hl_key(r)
        self._info_key = key
        e = self.info_cache.get(key)
        if e is not None:
            self._render_info(r, e)
            return
        self._render_info(r, {})          # tout de suite : la fiche du morceau (jamais vide)
        if not self.settings.get("covers_online", True):
            return

        def work(row=dict(r), k=key):
            from . import trackinfo
            try:
                info = trackinfo.lookup(row.get("artist") or "", row.get("title") or "")
            except Exception:
                info = None
            if info is not None:
                self.info_cache.put(k, info)
                self.bus.info_ready.emit(k, (row, info))
        threading.Thread(target=work, daemon=True).start()

    def _on_info_ready(self, key, payload):
        if key == getattr(self, "_info_key", None):
            self._render_info(*payload)

    def _render_info(self, r, e):
        """« Le saviez-vous ? » : jamais vide, jamais inventé. Dans l'ordre :
        anecdote Wikipédia sur le morceau, sinon sur l'artiste, sinon la fiche
        du morceau tirée de l'analyse de MixApp."""
        import html
        from . import trackinfo
        src_css = f'style="color:{tc("#8a8a9c")}; font-size:11px;"'
        link = lambda: (f'<a style="color:{tc("#00e4fe")};" href="{e.get("url", "")}">'
                        f'{html.escape(e.get("source", "Wikipédia"))}</a>')
        parts = [f'<span style="color:{tc("#ffae1b")}; font-size:11px; font-weight:700; letter-spacing:1px;">'
                 'LE SAVIEZ-VOUS ?</span>']
        if e.get("year"):
            parts.append(f"<b>{html.escape(r.get('artist') or '')}</b> · sorti en {e['year']}")
        fact = e.get("fact") or e.get("artist_fact")
        if fact:
            if len(fact) > 230:
                fact = fact[:227].rsplit(" ", 1)[0] + "…"
            lead = "" if e.get("fact") else "Sur l'artiste : "
            parts.append(f"<i>{lead}{html.escape(fact)}</i> {link()}")
        else:
            rows = list(self.engine.auto) if self.engine is not None else list(self.shown_rows)
            base = r.get("_base") or r
            live = next((x for x in rows if x.get("id") == base.get("id")), base)
            txt = trackinfo.fiche(live, rows)
            if txt is None:
                d = live.get("duration") or 0
                folder = self._display_name(Path(live.get("folder") or ".").name) if live.get("folder") else ""
                txt = (f"Morceau de la playlist {folder}" if folder else "Morceau") + \
                       (f", durée {int(d // 60)}:{int(d % 60):02d}" if d else "") + \
                       ". Analyse du tempo et de la clé en cours…"
            parts.append(html.escape(txt))
            parts.append(f'<span {src_css}>Source : analyse du morceau par MixApp</span>')
        self.fact_label.setText("<br>".join(parts))
        self.fact_label.show()

    def _generated(self, row: dict, size: int) -> QPixmap:
        """Pochette créée par l'appli (en attendant la vraie, ou si elle n'existe pas)."""
        cache = self.__dict__.setdefault("_gen_pix", {})
        k = (row["id"], size)
        pm = cache.get(k)
        if pm is None:
            pm = cache[k] = artwork.generate(row.get("title") or row.get("filename") or "",
                                             row.get("artist") or "", size, radius=0.12)
        return pm

    def _row_of(self, track_id):
        for r in self.shown_rows:
            if r["id"] == track_id:
                return r
        t = self.engine.cache.get(track_id) if self.engine else None
        return t.row if t is not None else None

    def _small_placeholder(self):
        if not hasattr(self, "_small_ph"):
            self._small_ph = self._placeholder(52)
        return self._small_ph

    def _on_cover_ready(self, track_id, data):
        if track_id in self._full_wanted:         # grande pochette (en cours / à suivre)
            self._full_wanted.discard(track_id)
            big = QPixmap()
            if data and big.loadFromData(data) and not big.isNull():
                if max(big.width(), big.height()) > 900:
                    big = big.scaled(900, 900, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            else:
                big = None
            self.cover_full[track_id] = big
            while len(self.cover_full) > 12:
                self.cover_full.pop(next(iter(self.cover_full)))
        pm = self._rounded(data, 168) if data else None
        if pm is None:                            # aucune image : pochette créée par l'appli
            row = self._row_of(track_id) or {"id": track_id, "title": "", "artist": ""}
            pm = self._generated(row, 168)
        self.cover_pix[track_id] = pm
        self._queue_sig = None            # forcer le rafraîchissement des icônes
        self._show_current_cover()
        for i, r in enumerate(self.shown_rows):      # vignette dans la liste des morceaux
            if r["id"] == track_id:
                it = self.table.item(i, 1)
                if it is not None:
                    it.setIcon(QIcon(self.cover_pix[track_id]))

    def _show_current_cover(self):
        t = self.engine.now_playing()[0] if self.engine else None
        if t is None:
            self.cover.setPixmap(self._placeholder(400))
            return
        if self.cover_pix.get(t.id) is None:
            self.want_cover(t.row, urgent=True)
        self.cover.setPixmap(self._deck_cover(t))

    # ---------------------------------------------------------------- playlists / morceaux

    def _display_name(self, folder: str) -> str:
        return self._raw_display_name(folder).replace("_", " ")

    def _raw_display_name(self, folder: str) -> str:
        if folder.startswith("mood:"):
            return moods.BY_ID[folder[5:]].name if folder[5:] in moods.BY_ID else "Mood"
        if folder.startswith(library.SAVED):
            return folder[len(library.SAVED):]
        if folder.startswith(library.ALL):
            return Path(folder[len(library.ALL):]).name
        for r in self.settings.get("roots", []):
            try:
                rel = Path(folder).relative_to(r)
                parts = rel.parts
                if parts:
                    if len(parts) == 1 and library.ALL + str(folder) in getattr(self, "_groups", ()):
                        return parts[0] + " › sans sous-dossier"
                    return " › ".join(parts[-2:]) if len(parts) > 1 else parts[0]
                return Path(folder).name
            except ValueError:
                continue
        return Path(folder).name

    def refresh_playlists(self, keep=False):
        cur = self.current_folder
        bar = self.playlist_list.verticalScrollBar()
        at = bar.value()
        self.playlist_list.blockSignals(True)
        self.playlist_list.clear()
        external = {library.nfc(f) for f in self.settings.get("external", [])}
        try:
            pls = library.playlists(self.conn, self.settings.get("roots", []))
            self._groups = {p["folder"] for p in pls if p["folder"].startswith(library.ALL)}
            pls = library.sort_playlists(pls, self.settings.get("pl_sort", "nom"),
                                         lambda p: self._display_name(p["folder"]))
        except Exception:
            sys.excepthook(*sys.exc_info())
            pls = []
        ready_of = {}
        try:
            if self._groups:
                ready_of = {p["folder"]: self._folder_ready(p["folder"]) for p in pls
                            if not p["folder"].startswith((library.ALL, library.SAVED))}
        except Exception:
            sys.excepthook(*sys.exc_info())
        for pl in pls:
            if library.nfc(pl["folder"]) in external:
                continue                    # morceaux glissés d'ailleurs : pas une playlist
            try:
                f = pl["folder"]
                if f.startswith(library.ALL):       # prête si tous ses sous-dossiers le sont
                    ready = all(ok for d, ok in ready_of.items() if library.under(d, f[len(library.ALL):]))
                else:
                    ready = ready_of[f] if f in ready_of else self._folder_ready(f)
            except Exception:
                sys.excepthook(*sys.exc_info())
                ready = False
            it = QListWidgetItem(f"{self._display_name(pl['folder'])}" + ("   ✓" if ready else ""))
            it.setToolTip(f"{pl['count']} morceaux · {_fmt(pl['duration'])} · "
                          f"{pl['analyzed']}/{pl['count']} analysés"
                          + (" · prête pour la soirée" if ready else " · clic droit › Préparer"))
            it.setData(Qt.UserRole, pl["folder"])
            it.setData(neon.ROW, {"name": self._display_name(pl["folder"]), "count": pl["count"], "ready": ready})
            self.playlist_list.addItem(it)
            if keep and pl["folder"] == cur:
                self.playlist_list.setCurrentItem(it)
        self.playlist_list.blockSignals(False)
        self._playlist_order = [self.playlist_list.item(i).data(Qt.UserRole)
                                for i in range(self.playlist_list.count())]
        self._filter_playlists()
        self.playlist_list.doItemsLayout()
        bar.setValue(at)                        # la liste ne saute pas pendant l'analyse
        self._update_next_label()

    def _build_playlist_tools(self):
        """Au-dessus des playlists : recherche dans les noms, nombre et tri."""
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(5)
        self.pl_find = FindEdit()
        self.pl_find.setPlaceholderText("Chercher une playlist")
        self.pl_find.setToolTip("Cherche dans les noms de tes playlists\nEntrée : ouvre la première trouvée · Échap : efface")
        self.pl_find.setClearButtonEnabled(True)
        self.pl_find.setFixedHeight(38)
        self._ss(self.pl_find, "QLineEdit { background:#171722; padding:0 10px; font-size:14px; border-radius:11px; }")
        self.pl_find.textChanged.connect(self._filter_playlists)
        self.pl_find.returnPressed.connect(self._open_first_found)
        v.addWidget(self.pl_find)
        h = QHBoxLayout()
        h.setContentsMargins(4, 0, 0, 0)
        h.setSpacing(4)
        self.pl_count = ElideLabel("")
        self._ss(self.pl_count, "color:#8a8a9c; font-size:12px;")
        self.btn_sort = QPushButton("")
        self.btn_sort.setCursor(Qt.PointingHandCursor)
        self.btn_sort.setToolTip("Trier les playlists\n« Playlist suivante » suit l'ordre affiché")
        self._ss(self.btn_sort, "QPushButton { background:transparent; border:none; padding:3px 2px; color:#c9c9d6; "
                                "font-size:13px; font-weight:600; } QPushButton:hover { color:#f5f5fa; }")
        self.btn_sort.clicked.connect(self._sort_menu)
        h.addWidget(self.pl_count, 1)
        h.addWidget(self.btn_sort)
        v.addLayout(h)
        self.pl_tools = box
        self._sort_label()
        return box

    def _sort_label(self):
        names = dict(library.SORTS)
        self.btn_sort.setText(names.get(self.settings.get("pl_sort", "nom"), names["nom"]) + "  ▾")

    def _sort_menu(self):
        menu = QMenu(self)
        now = self.settings.get("pl_sort", "nom")
        for i, (key, text) in enumerate(library.SORTS):
            if i in (2, 4):
                menu.addSeparator()
            act = menu.addAction(make_icon("check" if key == now else "none", 16, tc("#00e4fe")), text)
            act.setIconVisibleInMenu(True)
            act.setData(key)
        r = self.btn_sort.rect()
        pos = self.btn_sort.mapToGlobal(r.bottomRight())
        pos.setX(pos.x() - menu.sizeHint().width())
        pos.setX(max(pos.x(), self.mapToGlobal(QPoint(8, 0)).x()))
        act = menu.exec(pos)
        if act is not None:
            self.sort_playlists(act.data())

    def sort_playlists(self, how):
        self.settings["pl_sort"] = how
        save_settings(self.settings)
        self._sort_label()
        self.refresh_playlists(keep=True)
        self.playlist_list.scrollToTop()

    def _filter_playlists(self, *_):
        """Cache les playlists dont le nom ne contient pas tous les mots tapés.
        L'ordre des enchaînements, lui, ne change pas."""
        words = library.plain(self.pl_find.text()).split()
        n = self.playlist_list.count()
        seen = 0
        for i in range(n):
            it = self.playlist_list.item(i)
            name = library.plain(it.data(neon.ROW)["name"]) if words else ""
            ok = all(x in name for x in words)
            it.setHidden(not ok)
            seen += ok
        if words:
            txt = f"{seen} trouvée{'s' if seen > 1 else ''}" if seen else "Aucune trouvée"
        else:
            txt = f"{n} playlist{'s' if n > 1 else ''}"
        self.pl_count.setText(txt)

    def _open_first_found(self):
        for i in range(self.playlist_list.count()):
            it = self.playlist_list.item(i)
            if not it.isHidden():
                self.playlist_list.setCurrentItem(it)
                self.show_playlist(it.data(Qt.UserRole))
                return

    def _on_playlist_selected(self, item, _prev=None):
        if item is None:
            return
        self.search_box.blockSignals(True)
        self.search_box.clear()
        self.search_box.blockSignals(False)
        self.show_playlist(item.data(Qt.UserRole))

    def show_playlist(self, folder, keep_selection=False):
        self.mode = "playlist"
        self.current_folder = folder
        if not self.table.isVisibleTo(self) or self.btn_keep.isVisibleTo(self):
            self._set_mid("table")
        rows = self._visible_rows(folder)
        if self.btn_dj.isChecked() and rows:
            from . import ordering
            rows = ordering.dj_order(rows, rows[0]["id"])
        self._fill_table(rows, keep_selection)
        self._update_playlist_header()
        # (plus de calcul « temps forts » pour toute la playlist affichée : trop
        # lourd sur une grosse bibliothèque ; seuls les morceaux « À suivre »
        # sont calculés, juste à temps)

    # ------------------------------------------------------------ doublons

    def _visible_rows(self, folder):
        """Morceaux d'une playlist, sans ceux masqués comme doublons."""
        return [dict(r) for r in library.visible_tracks(self.conn, folder, self.settings.get("hidden", {}))]

    def check_dupes(self):
        """Cherche les doublons ; masque d'office les copies identiques ; affiche
        le lien « doublons à vérifier » s'il reste des choix à faire."""
        from . import dupes
        try:
            rows = [dict(r) for r in self.conn.execute("SELECT * FROM tracks")]
        except Exception:
            return
        hidden = self.settings.setdefault("hidden", {})
        done = set(self.settings.get("dupes_done", []))
        res = dupes.analyse(rows, hidden, done)
        changed = False
        for a in res["auto"]:
            lst = hidden.setdefault(a["folder"], [])
            for r in a["hide"]:
                if r["path"] not in lst:
                    lst.append(r["path"])
                    changed = True
        if changed:
            save_settings(self.settings)
            if self.current_folder and self.mode == "playlist":
                self.show_playlist(self.current_folder, keep_selection=True)
        self._dupes = res
        todo = len(res["versions"]) + len(res["cross"])
        if todo:
            self.dupes_btn.setText(f"⚠  {todo} doublon{'s' if todo > 1 else ''} à vérifier")
            self.dupes_btn.show()
        elif res["auto"]:
            n = sum(len(a["hide"]) for a in res["auto"])
            self.dupes_btn.setText(f"{n} doublon{'s' if n > 1 else ''} masqué{'s' if n > 1 else ''}")
            self.dupes_btn.show()
        else:
            self.dupes_btn.hide()

    def show_dupes(self):
        from PySide6.QtWidgets import QButtonGroup, QCheckBox, QDialog, QRadioButton, QScrollArea
        from . import dupes
        res = getattr(self, "_dupes", None)
        if res is None:
            self.check_dupes()
            res = self._dupes
        dlg = QDialog(self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setModal(True)
        dlg.setStyleSheet(theme.css("""
            QDialog, QScrollArea, QWidget#dbody { background:#0f0f16; }
            QFrame#card { background:#171722; border-radius:10px; }
            QFrame#card QLabel, QRadioButton, QCheckBox { background: transparent; }
            QLabel#h { font-size:15px; font-weight:700; color:#f5f5fa; }
            QLabel#tag { font-size:11px; font-weight:700; letter-spacing:1px; }
            QLabel#sub { color:#a4a4b4; }
            QLabel#hint { color:#ffae1b; font-size:12px; }
            QRadioButton, QCheckBox { spacing:8px; padding:3px 0; color:#c9c9d6; }
            QRadioButton::indicator, QCheckBox::indicator { width:14px; height:14px;
                border:2px solid #8a8a9c; background:#0f0f16; }
            QRadioButton::indicator { border-radius:9px; }
            QCheckBox::indicator { border-radius:4px; }
            QRadioButton::indicator:checked, QCheckBox::indicator:checked {
                background:#00e4fe; border-color:#00e4fe; }"""))
        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(24, 22, 24, 20)
        t = QLabel("Doublons trouvés dans tes playlists")
        t.setObjectName("nowTitle")
        outer.addWidget(t)
        sub = QLabel("Rien n'est supprimé de ton ordinateur : l'appli masque seulement les morceaux "
                     "en double.\nTu peux tout réafficher plus tard.")
        sub.setObjectName("sub")
        outer.addWidget(sub)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("dbody")
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 6, 8, 6)
        v.setSpacing(12)
        area.setWidget(inner)
        outer.addWidget(area, 1)
        name = lambda f: self._display_name(Path(f).name)
        short = lambda t: re.sub(r"\s*[\(\[].*", "", t or "").strip() or (t or "")
        dur = lambda r: _fmt(r.get("duration") or 0)

        def card(tag, color, title, where):
            f = QFrame()
            f.setObjectName("card")
            l = QVBoxLayout(f)
            l.setContentsMargins(16, 12, 16, 12)
            l.setSpacing(4)
            for txt, obj, css in ((tag, "tag", f"color:{color};"), (title, "h", ""), (where, "sub", "")):
                lab = QLabel(txt)
                lab.setObjectName(obj)
                if css:
                    lab.setStyleSheet(theme.css(css))
                lab.setWordWrap(True)
                l.addWidget(lab)
            v.addWidget(f)
            return l

        def hint(layout, widget, txt):
            row = QHBoxLayout()
            row.addWidget(widget)
            if txt:
                h = QLabel("★ " + txt)
                h.setObjectName("hint")
                row.addWidget(h)
            row.addStretch(1)
            layout.addLayout(row)

        actions = []          # fonctions appelées sur « Appliquer mes choix »
        unhide = []
        for a in res["auto"]:
            k = a["keep"]
            l = card("COPIES IDENTIQUES · MASQUÉES AUTOMATIQUEMENT", "#8a8a9c",
                     (k.get("title") or k.get("filename") or "") + " — " + (k.get("artist") or ""),
                     f"{name(a['folder'])} · {len(a['hide']) + 1} fichiers identiques")
            row = QHBoxLayout()
            kb = dupes.bitrate_kbps(k)
            row.addWidget(QLabel("On garde la meilleure copie : " + (f"{kb} kbps, " if kb else "") + dur(k)))
            row.addStretch(1)
            b = QPushButton("Réafficher l'autre" if len(a["hide"]) == 1 else "Réafficher les autres")
            b.setCheckable(True)
            b.toggled.connect(lambda on, b=b: b.setText("Sera réaffiché" if on else "Réafficher"))
            row.addWidget(b)
            l.addLayout(row)
            unhide.append((a, b))
        for g in res["versions"]:
            r0 = g["suggest"]
            l = card("PLUSIEURS VERSIONS · À TOI DE CHOISIR", "#ffae1b",
                     short(r0.get("title")) + " — " + (r0.get("artist") or ""),
                     f"{name(g['folder'])} · {len(g['rows'])} versions")
            grp = QButtonGroup(dlg)
            opts = []
            for r in sorted(g["rows"], key=lambda r: r is not g["suggest"]):
                rb = QRadioButton(f"{dupes.version_name(r.get('title') or '')} · {dur(r)}")
                rb.setChecked(r is g["suggest"])
                grp.addButton(rb)
                hint(l, rb, g["reason"] if r is g["suggest"] else "")
                opts.append((rb, r))
            both = QRadioButton("Garder toutes les versions" if len(g["rows"]) > 2 else "Garder les deux")
            grp.addButton(both)
            hint(l, both, "")

            def act(g=g, opts=opts, both=both):
                if both.isChecked():
                    return
                keep = next(r for rb, r in opts if rb.isChecked())
                lst = self.settings.setdefault("hidden", {}).setdefault(g["folder"], [])
                for rb, r in opts:
                    if r is not keep and r["path"] not in lst:
                        lst.append(r["path"])
            actions.append((g["key"], act))
        for c in res["cross"]:
            l = card("DANS PLUSIEURS PLAYLISTS · À VALIDER", "#00e4fe",
                     short(c["title"]) + " — " + (c["artist"] or ""),
                     f"présent dans {len(c['folders'])} playlists · coche celles où il reste")
            boxes = []
            for f in sorted(c["folders"], key=lambda f: f != c["suggest"]):
                cb = QCheckBox(name(f))
                cb.setChecked(f == c["suggest"])
                hint(l, cb, c["reason"] if f == c["suggest"] else "")
                boxes.append((cb, f))

            def act(c=c, boxes=boxes):
                if not any(cb.isChecked() for cb, _ in boxes):
                    return                                    # tout décoché : on ne masque rien
                for cb, f in boxes:
                    if not cb.isChecked():
                        lst = self.settings.setdefault("hidden", {}).setdefault(f, [])
                        for r in c["folders"][f]:
                            if r["path"] not in lst:
                                lst.append(r["path"])
            actions.append((c["key"], act))
        if not (res["auto"] or res["versions"] or res["cross"]):
            v.addWidget(QLabel("Aucun doublon dans tes playlists."))
        v.addStretch(1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        later = QPushButton("Plus tard")
        ok = QPushButton("Appliquer mes choix")
        ok.setObjectName("primary")
        later.clicked.connect(dlg.reject)
        ok.clicked.connect(dlg.accept)
        btns.addWidget(later)
        btns.addWidget(ok)
        outer.addSpacing(6)
        outer.addLayout(btns)
        dlg.resize(640, min(760, 220 + 150 * (len(res["auto"]) + len(res["versions"]) + len(res["cross"]))))
        self._dupes_dialog = dlg
        accepted = dlg.exec() == QDialog.Accepted
        self._dupes_dialog = None
        if not accepted:
            return
        done = self.settings.setdefault("dupes_done", [])
        for key, act in actions:
            act()
            if key not in done:
                done.append(key)
        for a, b in unhide:
            if b.isChecked():
                lst = self.settings.setdefault("hidden", {}).get(a["folder"], [])
                for r in a["hide"]:
                    if r["path"] in lst:
                        lst.remove(r["path"])
                if a["key"] not in done:
                    done.append(a["key"])
        save_settings(self.settings)
        self.check_dupes()
        if self.current_folder and self.mode == "playlist":
            self.show_playlist(self.current_folder, keep_selection=True)
        self.status.setText("Doublons mis à jour (aucun fichier supprimé)")

    def _update_playlist_header(self):
        if self.mode != "playlist" or not self.current_folder:
            return
        rows = self.shown_rows
        mode = self._hl_mode()
        if mode:
            total = self.mix_duration(rows, mode)
            extra = " en temps forts"
        else:
            total = sum(effective_duration(r, i == len(rows) - 1) for i, r in enumerate(rows))
            extra = " en mix"
        self.tracks_title.setText(self._display_name(self.current_folder))
        n = len(rows)
        self.tracks_sub.setText(f"<b style='color:{tc('#c6ff1b')}'>{_plural(n)}</b> · {_fmt_long(total)}{extra}")

    def _on_search_changed(self, _text):
        self._search_timer.start()

    def run_search(self):
        q = self.search_box.text().strip()
        if q and self.mode in ("mood", "moods"):
            self._before_search = self.current_mood or ""
        elif not q and getattr(self, "_before_search", None) is not None:
            k, self._before_search = self._before_search, None
            if self.tab_mood.isChecked():
                self.show_mood(k) if k else self.show_moods()
                return
        if not q:
            if self.current_folder:
                self.show_playlist(self.current_folder)
            else:
                self._fill_table([])
            return
        self.mode = "search"
        self._set_mid("table")
        rows = [dict(r) for r in search.search(self.conn, q, limit=200)]
        self.tracks_title.setText("Recherche")
        self.tracks_sub.setText(f"<b style='color:{tc('#c6ff1b')}'>{len(rows)} résultat{'s' if len(rows) > 1 else ''}</b>")
        self._fill_table(rows)

    def _current_track_row(self):
        if self.engine is None:
            return None
        t, _ = self.engine.now_playing()
        return t.row if t else None

    def _fill_table(self, rows, keep_selection=False):
        sel_ids = {r["id"] for r in self._selected_rows()} if keep_selection else set()
        self.shown_rows = rows
        cur = self._current_track_row()
        cur_id = cur["id"] if cur else None
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            is_cur = r["id"] == cur_id
            played = r["id"] in self.played_ids and not is_cur
            comp = search.compatibility(cur, r) if (cur and not is_cur) else "inconnu"
            data = {"cur": is_cur, "played": played, "comp": comp,
                    "title": r.get("title") or r["filename"], "artist": r.get("artist") or "",
                    "bpm": f"{r['bpm']:.0f}" if r.get("bpm") else "…", "key": r.get("camelot") or "",
                    "dur": _fmt(r.get("duration")),
                    "why": r.get("_why") if self.mode == "mood" else None}
            cells = [QTableWidgetItem("▶" if is_cur else ""), QTableWidgetItem(data["title"]),
                     QTableWidgetItem(data["artist"]), QTableWidgetItem(data["bpm"]),
                     QTableWidgetItem(data["key"]), QTableWidgetItem(data["dur"]),
                     QTableWidgetItem(str(r["id"]))]
            for it in cells:
                it.setData(neon.ROW, data)
            if r.get("camelot"):
                cells[4].setToolTip(f"{r['camelot']} · {r['key_name']}" + {
                    "vert": "\nS'enchaîne parfaitement avec le morceau en cours",
                    "orange": "\nS'enchaîne avec un tempo un peu différent",
                    "rouge": "\nTempo trop éloigné : enchaînement en écho"}.get(comp, ""))
            pm = self.cover_pix.get(r["id"])
            if pm is None:
                self.want_cover(r)                 # chargée au fil de l'eau (internet)
                pm = self._generated(r, 52)
            cells[1].setIcon(QIcon(pm))
            for c, it in enumerate(cells):
                self.table.setItem(i, c, it)
            if r["id"] in sel_ids:
                self.table.selectionModel().select(
                    self.table.model().index(i, 0),
                    QItemSelectionModel.Select | QItemSelectionModel.Rows)
        self._update_buttons()

    def _selected_rows(self):
        """Morceaux sélectionnés dans la liste, dans l'ordre de la liste."""
        sm = self.table.selectionModel()
        idx = sorted({i.row() for i in sm.selectedRows()}) if sm else []
        return [self.shown_rows[i] for i in idx if i < len(self.shown_rows)]

    def _selected_row(self):
        idx = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not idx:
            return None
        i = idx[0].row()
        return self.shown_rows[i] if i < len(self.shown_rows) else None

    def _update_buttons(self):
        has_sel = self._selected_row() is not None
        playing = self.engine is not None
        self.btn_play_here.setEnabled(has_sel or (self.mode in ("playlist", "mood") and bool(self.shown_rows)))
        self.btn_play_next.setEnabled(has_sel and playing)
        self.btn_enqueue.setEnabled(has_sel and playing)
        self.btn_next.setEnabled(playing)
        self.btn_stop33.setEnabled(playing)
        self.btn_pullup.setEnabled(playing)
        for b, icon, col in ((self.btn_stop33, "turntable", "#1a0f00"), (self.btn_pullup, "pullup", "#1c0017"),
                             (self.btn_next, "next", "#101600")):
            if b.property("lit") != (playing, theme.is_light()):
                b.setProperty("lit", (playing, theme.is_light()))
                b.setIcon(make_icon(icon, 22, col if playing else tc("#5c5c6e")))
        self._update_play_icon()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._arrange()
        self._place_version()
        self._place_prep()

    def _place_version(self):
        lab = getattr(self, "version_label", None)
        if lab is None:
            return
        lab.adjustSize()
        lab.move(self.width() - lab.width() - 16, self.height() - lab.height() - 1)
        lab.raise_()

    def showEvent(self, e):
        super().showEvent(e)
        self._arrange()

    def _arrange(self):
        """Adapte le panneau de droite et la barre du bas à la taille de la fenêtre."""
        W, H = self.width(), self.height()
        decks = self.btn_view.isChecked()
        small = H < 880
        sw = (304 if W >= 1240 else 264) if decks else int(min(490, max(290, W * 0.306)))
        m = 20 if decks or W < 1240 else 30
        key = (W, H, decks)
        if getattr(self, "_arranged", None) == key:
            return
        self._arranged = key
        self.side.setFixedWidth(sw)
        if not getattr(self, "_split_moved", False):       # largeur choisie à la souris : on n'y touche plus
            left = 200 if W < 1100 else 232
            self.split.setSizes([left, max(300, W - sw - 76 - left)])
        self.side_layout.setContentsMargins(m, 22 if decks or small else 28, m, 14)
        for wd in (self.cover, self.now_title, self.now_info, self.chips):
            wd.setVisible(not decks)
        for i in (1, 4, 6):                                 # espaces entre ces éléments
            it = self.side_layout.itemAt(i)
            it.changeSize(0, 0 if decks else (18, 0, 0, 0, 10, 0, 16)[i])
        self.side_layout.invalidate()
        self.transition_label.setVisible(not decks and not small)
        self.now_title.set_sizes((32, 28, 24, 21) if small else (40, 34, 29, 25))
        if not decks:
            room = H - 132 - (374 if small else 470)
            self.cover.setFixedHeight(int(max(110, min(sw - 2 * m, room))))
        self.next_pl_box.setDirection(QHBoxLayout.TopToBottom if sw < 360 else QHBoxLayout.LeftToRight)
        self.tracks_title.set_sizes((40, 34, 28, 24) if small else (54, 46, 38, 32, 26))
        level = 0 if W >= 1530 else 1 if W >= 1240 else 2
        for box in self.slider_boxes:
            box.setFixedWidth((158, 112, 104)[level])
        for b, names in ((self.btn_stop33, ("  Stop 33 tours", "  33 tours", "")),
                         (self.btn_pullup, ("  Stop pull-up", "  Pull-up", "")),
                         (self.btn_next, ("  Suivant", "  Suivant", "")),
                         (self.btn_hl, ("★ Temps forts", "★", "★")), (self.btn_dj, ("⇅ Flow DJ", "⇅", "⇅"))):
            b.setText(names[level])
            if b.property("tip0") is None:
                b.setProperty("tip0", b.toolTip())
            tip = b.property("tip0")
            b.setToolTip(names[0].strip() + "\n" + tip if level else tip)
        self.deck.mode_box.setVisible(decks and level < 2)
        self.logo.setVisible(not decks or level < 2)
        self._compact = level == 2
        self._sync_update_button()
        self.mood_page.from_lab.setVisible(W >= 1240)
        if self.mode == "mood":
            QTimer.singleShot(0, lambda: self._mood_columns(self.mode == "mood"))
        self._play_icon = None
        self._update_play_icon()

    def _update_play_icon(self):
        eng = self.engine
        running = eng is not None and not eng.paused and not eng.pausing
        want = "pause" if running else "play"
        if getattr(self, "_play_icon", None) != want:
            self._play_icon = want
            self.btn_play.setIcon(make_icon(want, 22, "#001014"))
            self.btn_play.setText("" if getattr(self, "_compact", False) else
                                  ("  Pause" if running else "  Lecture"))

    # ---------------------------------------------------------------- lecture

    def on_double_click(self):
        if self.engine is None:
            self.play_from_selection()
        else:
            self.queue_selected(front=True)

    def play_from_selection(self):
        sel = self._selected_row()
        if self.mode == "mood":
            if self._current_source() == "mood:" + self.current_mood and sel is None:
                self.show_moods()                      # « Changer d'ambiance »
                return
            start = next((i for i, r in enumerate(self.shown_rows) if sel and r["id"] == sel["id"]), 0)
            self.play_mood(self.current_mood, start)
            return
        if self.mode == "playlist" and self.current_folder:
            rows = self._visible_rows(self.current_folder)
            start = next((i for i, r in enumerate(rows) if sel and r["id"] == sel["id"]), 0)
        elif sel:
            # depuis une recherche : on lance la playlist (dossier) du morceau choisi
            rows = self._visible_rows(sel["folder"])
            start = next((i for i, r in enumerate(rows) if r["id"] == sel["id"]), 0)
        else:
            return
        if not rows:
            return
        src = self.current_folder if self.mode == "playlist" else sel["folder"]
        for r in rows:
            r["_src"] = src
        self._start_rows(rows, start, f"la playlist « {self._display_name(src)} »")

    def _start_rows(self, rows, start, what):
        """Lance ces morceaux, ou y passe en fondu si la musique joue déjà."""
        if self._is_playing():
            secs = self._mix_seconds() or 6.0
            self.engine.switch_playlist(rows, start, secs)
            self.status.setText(f"Fondu vers {what} · {secs:.0f} s")
            self._queue_sig = None
            self.refresh_queue()
            return
        self._launch(rows, start)

    def _launch(self, rows, start, setup=None, fade=False):
        """Démarre un nouveau moteur sur ces morceaux. `setup(moteur)` : réglages
        juste avant que le son parte (reprise de soirée)."""
        self.stop()
        self.now_title.setText(rows[start].get("title") or rows[start]["filename"])
        self.now_info.setText("Préparation…")
        self._fade_wanted = fade

        def on_analyzed(row):
            c = db.connect(self.db_path)
            c.execute("UPDATE tracks SET bpm=?, first_beat=?, key_name=?, camelot=?, mix_in=?, "
                      "intro_end=?, outro_start=?, energy=?, analyzed_mtime=mtime WHERE id=?",
                      (row["bpm"], row["first_beat"], row["key_name"], row["camelot"],
                       row["mix_in"], row["intro_end"], row["outro_start"], row["energy"],
                       row["id"]))
            c.commit()
            c.close()
            self.bus.library_changed.emit()

        def work():
            try:
                eng = Engine(log=self.bus.log.emit, on_analyzed=on_analyzed)
                eng.volume = self.volume.value() / 100
                eng.hl_mode = self._hl_mode()
                eng.dj_order = self.btn_dj.isChecked()
                eng.mix_seconds = self._mix_seconds()
                if self.vocals_ok:
                    eng.vocal_provider = self.vocal_map
                eng.continue_fn = self._continue_playlist
                eng.load_playlist(rows, start)
                if setup is not None:
                    setup(eng)
                self.bus.playback_ready.emit(eng)
            except Exception as e:
                self.bus.playback_ready.emit(e)
        threading.Thread(target=work, daemon=True).start()

    def _on_playback_ready(self, eng):
        if isinstance(eng, Exception):
            QMessageBox.warning(self, APP_NAME, f"Lecture impossible :\n{eng}")
            self.now_info.setText("")
            return
        self.engine = eng
        try:
            self.output = AudioOutput(eng)
            self.output.start()
        except Exception as e:
            self.engine = None
            QMessageBox.warning(self, APP_NAME, f"Sortie audio impossible :\n{e}")
            return
        eng.start_worker()
        if getattr(self, "_fade_wanted", False):
            self._fade_wanted = False
            self._fade_in()
        self.deck.set_engine(eng)
        self._update_buttons()
        self.refresh_player()
        self._refill_dots()

    # ------------------------------------------------------------ vue Platines et pads

    def _deck_cover(self, track):
        full = self.cover_full.get(track.id)
        if full is not None:
            return full
        if track.id not in self.cover_full and track.id not in self._full_wanted:
            self._full_wanted.add(track.id)
            with self._cover_lock:
                self._cover_urgent.append(track.row)
            self._cover_event.set()
        cache = self.__dict__.setdefault("_gen_big", {})
        pm = cache.get(track.id)
        if len(cache) > 12:
            cache.clear()
            pm = None
        if pm is None:                            # pochette créée, en grand et carrée (la vue arrondit)
            pm = cache[track.id] = artwork.generate(track.row.get("title") or track.row.get("filename") or "",
                                                    track.row.get("artist") or "", 600, radius=0.0)
        return pm

    def _on_view(self, on):
        self.btn_view.setText("☰  Playlists" if on else "◎  Platines")
        self.btn_view.setToolTip("Revenir aux playlists et aux morceaux (V)" if on else
                                 "Vue Platines : pochettes, formes d'onde, platines, table de mixage\n"
                                 "et pads pour choisir la prochaine transition (V)")
        # « Le saviez-vous ? » suit la vue : sous la liste, ou dans le panneau de droite
        shown = bool(self.fact_label.text())
        if on:
            self.side_layout.insertWidget(self.side_layout.count() - 2, self.fact_label)
        else:
            self.mid_layout.addWidget(self.fact_label)
        self.fact_label.setVisible(shown)
        self.deck.drawer_btn.setChecked(self.settings.get("drawer", True))
        self.deck.drawer_btn.setVisible(on)
        self.side.setVisible(not on or self.settings.get("drawer", True))
        self._arrange()
        self.stack.setCurrentIndex(1 if on else 0)
        self.settings["view"] = "platines" if on else "liste"
        save_settings(self.settings)

    def _on_drawer(self, on):
        self.side.setVisible(on or not self.btn_view.isChecked())
        self.settings["drawer"] = on
        save_settings(self.settings)

    def _on_anim_mode(self, mode):
        self.settings["animations"] = mode
        save_settings(self.settings)

    def _on_pad_style(self, style):
        names = {"auto": "Auto", "cale": "Mix calé", "echo": "Écho", "filtre": "Filtre",
                 "pullup": "Pull-up", "fondu": "Fondu"}
        if self.engine is None:
            self.deck.set_style_state(None)
            self.status.setText("Lance d'abord une playlist")
            return
        self.engine.set_next_style(style)
        self.status.setText("L'appli choisit les transitions" if style == "auto" else
                            f"Prochain enchaînement : {names[style]} (une fois, puis retour en Auto)")

    def _on_pad_action(self, k):
        if k == "stop33":
            self.btn_stop33.click()
        elif k == "pullup":
            self.btn_pullup.click()
        elif k == "pause":
            self.play_pause()
        elif k == "next":
            self.skip()
        elif k == "hl":
            self.btn_hl.click()
        elif k == "dj":
            self.btn_dj.click()

    def play_pause(self):
        eng = self.engine
        if eng is None:
            self.play_from_selection()
        elif eng.paused or eng.pausing:
            eng.resume()
        else:
            eng.pause()
        self._update_play_icon()

    @staticmethod
    def _hl_key(r):
        return f"{r['path']}|{r.get('mtime')}"

    def hl_known(self, r, mode):
        """Passage retenu (dict) / False si pas de passage / None si pas encore calculé."""
        e = self._hl_store.get(self._hl_key(r))
        if e is None:
            return None
        return e.get(mode) or False

    def want_hl(self, rows, urgent=False):
        """Demande le calcul (en fond) des passages « temps forts ». Les morceaux
        « À suivre » passent devant ; une même demande n'est jamais dupliquée."""
        if not self._hl_mode():
            return
        added = False
        with self._hl_lock:
            for r in rows[:3] if urgent else rows:
                k = self._hl_key(r)
                if not r.get("bpm") or k in self._hl_store:
                    continue
                if k in self._hl_queued:
                    if urgent:                         # remonter en tête de file
                        self._hl_urgent.add(k)
                        self._hl_queue = [x for x in self._hl_queue if self._hl_key(x) != k]
                        self._hl_queue.insert(0, r)
                    continue
                self._hl_queued.add(k)
                if urgent:
                    self._hl_urgent.add(k)
                (self._hl_queue.insert(0, r) if urgent else self._hl_queue.append(r))
                added = True
        if added or urgent:
            self._hl_event.set()
        if urgent:
            self._hl_wake.set()

    def _hl_worker(self):
        from . import highlights as HL
        from . import qos
        from .transitions import load_track
        qos.background()
        dirty = 0
        while True:
            self._hl_event.wait()
            with self._hl_lock:
                if not self._hl_queue:
                    self._hl_event.clear()
                    if dirty:
                        try:
                            self._hl_file.write_text(json.dumps(self._hl_store))
                        except Exception:
                            pass
                        dirty = 0
                    continue
                r = self._hl_queue.pop(0)
                urgent = bool(self._hl_urgent & {self._hl_key(r)})
            k = self._hl_key(r)
            if k in self._hl_store:
                continue
            time.sleep(0.3)                          # laisser respirer l'interface entre deux morceaux
            qos.set_level("presse" if urgent else "fond")
            t_work = time.perf_counter()
            self._compute_hl(r)
            dirty += 1
            with self._hl_lock:
                self._hl_queued.discard(k)
                self._hl_urgent.discard(k)
            self.bus.hl_ready.emit()
            if not urgent:
                # morceaux d'une playlist affichée (pas « À suivre ») : au plus
                # ~40 % d'un cœur, pour que le Mac reste parfaitement fluide
                # (attente interrompue dès qu'un morceau « À suivre » est demandé)
                self._hl_wake.clear()
                self._hl_wake.wait(min(20.0, 1.5 * (time.perf_counter() - t_work)))

    def _compute_hl(self, r):
        """Passage « temps forts » d'un morceau (avec la carte du chant), gardé."""
        from . import analysis
        from . import highlights as HL
        from .transitions import load_track
        k = self._hl_key(r)
        if (r.get("duration") or 0) > analysis.MAX_ANALYSIS_S:
            self._hl_store[k] = {}               # plus de 10 minutes : joué tel quel
            return
        try:
            tr = load_track(r)
            info = HL.find(tr)
            vocal = None
            if self.vocals_ok:
                vocal = HL.vocal_bars(self.vocal_map(tr), tr)
            self._hl_store[k] = {"on": HL.window(tr, "on", info, vocal), "vocal": vocal is not None}
        except Exception:
            self._hl_store[k] = {}

    # ------------------------------------------------------------ préparation (une fois pour toutes)

    def _row_ready(self, r):
        if r["analyzed_mtime"] is None or r["analyzed_mtime"] != r["mtime"]:
            return False
        return r["bpm"] is None or self._hl_key(dict(r)) in self._hl_store

    def _folder_ready(self, folder):
        rows = library.playlist_tracks(self.conn, folder) if folder.startswith((library.SAVED, library.ALL)) else \
            self.conn.execute("SELECT path, mtime, bpm, analyzed_mtime FROM tracks WHERE folder=?",
                              (folder,)).fetchall()
        return bool(rows) and all(self._row_ready(r) for r in rows)

    def _is_playing(self):
        e = self.engine
        try:
            return e is not None and not e.paused and e.cur is not None
        except Exception:
            return False

    def prepare(self, folders=None):
        """Analyse complète (tempo, tonalité, chant, temps forts) d'une ou de
        plusieurs playlists, ou de toute la bibliothèque : à pleine vitesse, mais
        en pause dès que la musique joue. Ce qui est fait est gardé pour toujours."""
        if self._prep.get("running"):
            if folders:
                self._prep["folders"] = None if self._prep["folders"] is None else \
                    sorted(set(self._prep["folders"]) | set(folders))
            self._prep_banner.show()
            return
        if folders is None:
            rows = self.conn.execute("SELECT * FROM tracks").fetchall()
        else:
            rows = [r for f in folders for r in library.playlist_tracks(self.conn, f)]
        from . import analysis, vibe
        missing = {r["id"] for r in vibe.todo(self.conn, analysis.MAX_ANALYSIS_S)}
        rows = {r["id"]: dict(r, _vibe_todo=r["id"] in missing) for r in rows}.values()
        todo = [r for r in rows if r["_vibe_todo"] or not self._row_ready(r)]
        if not todo:
            self.status.setText("Déjà prêt : tout est analysé")
            self.refresh_playlists(keep=True)
            return
        self._prep = {"running": True, "paused": False, "folders": folders, "t0": time.time(),
                      "done": 0, "total": len(todo), "busy_s": 0.0}
        self._prep_banner.show()
        self._place_prep()
        self._on_prep(0, len(todo), "")
        threading.Thread(target=self._prep_run, args=(todo,), daemon=True, name="preparation").start()

    def _prep_run(self, todo):
        from concurrent.futures import ThreadPoolExecutor
        from . import analysis, qos, vibe
        workers = qos.prep_workers()
        conn = db.connect(self.db_path, shared=True)
        lock = threading.Lock()
        st = self._prep

        saved = [time.time()]

        def save_hl():
            # au fil de l'eau : une coupure ne fait perdre que la dernière minute
            try:
                tmp = self._hl_file.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(self._hl_store)))
                os.replace(tmp, self._hl_file)
            except Exception:
                pass

        def wait_turn():
            while st["running"] and (st["paused"] or self._is_playing()):
                self.bus.prep.emit(st["done"], st["total"],
                                   "pause" if st["paused"] else "musique")
                time.sleep(1.0)
            return st["running"]

        def one(r):
            try:
                one_track(r)
            except Exception as e:
                self.bus.log.emit(f"⚠ préparation de {Path(r['path']).name} : {e}")
                with lock:
                    st["done"] += 1
                self.bus.prep.emit(st["done"], st["total"], "")

        def one_track(r):
            qos.set_level("presse")
            if not wait_turn():
                return
            t0 = time.perf_counter()
            if (r.get("duration") or 0) > analysis.MAX_ANALYSIS_S:
                with lock:                       # plus de 10 minutes : pas d'analyse
                    conn.execute("UPDATE tracks SET analyzed_mtime=? WHERE id=?", (r["mtime"], r["id"]))
                    conn.commit()
                    st["done"] += 1
                self.bus.prep.emit(st["done"], st["total"], "")
                return
            if r["analyzed_mtime"] is None or r["analyzed_mtime"] != r["mtime"]:
                try:
                    res = analysis.analyze_file(r["path"])
                    r.update(res)
                    with lock:
                        conn.execute(
                            "UPDATE tracks SET bpm=?, first_beat=?, key_name=?, camelot=?, mix_in=?, "
                            "intro_end=?, outro_start=?, energy=?, analyzed_mtime=? WHERE id=?",
                            (res["bpm"], res["first_beat"], res["key_name"], res["camelot"],
                             res["mix_in"], res["intro_end"], res["outro_start"], res["energy"],
                             r["mtime"], r["id"]))
                        conn.commit()
                except Exception:
                    with lock:
                        conn.execute("UPDATE tracks SET analyzed_mtime=? WHERE id=?", (r["mtime"], r["id"]))
                        conn.commit()
                    r["bpm"] = None
            if r.get("_vibe_todo"):
                m = vibe.measure_file(r["path"])
                with lock:
                    vibe.store(conn, r, m)
            if r.get("bpm") and self._hl_key(r) not in self._hl_store and wait_turn():
                self._compute_hl(r)
            with lock:
                st["done"] += 1
                st["busy_s"] += time.perf_counter() - t0
                if time.time() - saved[0] > 60:
                    save_hl()
                    saved[0] = time.time()
            self.bus.prep.emit(st["done"], st["total"], "")

        with qos.Awake(), ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(one, todo))
        save_hl()
        conn.close()
        st["running"] = False
        self.bus.prep.emit(st["done"], st["total"], "fini")

    def _build_prep_banner(self):
        ban = QFrame(self)
        ban.setObjectName("prep")
        h = QHBoxLayout(ban)
        h.setContentsMargins(16, 10, 12, 10)
        h.setSpacing(14)
        v = QVBoxLayout()
        v.setSpacing(5)
        self._prep_text = QLabel("")
        self._prep_bar = QProgressBar()
        self._prep_bar.setTextVisible(False)
        self._prep_bar.setFixedHeight(6)
        self._prep_note = QLabel("Tempo, tonalité, chant et temps forts : calculés une seule fois, puis gardés.")
        self._prep_note.setObjectName("pnote")
        v.addWidget(self._prep_text)
        v.addWidget(self._prep_bar)
        v.addWidget(self._prep_note)
        h.addLayout(v, 1)
        self._prep_pause = QPushButton("Pause")
        hide = QPushButton("Masquer")
        for b in (self._prep_pause, hide):
            b.setAutoDefault(False)
            h.addWidget(b)
        self._prep_pause.clicked.connect(self._toggle_prep_pause)
        hide.clicked.connect(ban.hide)
        self._ss(ban, """QFrame#prep { background: #171722; border: 1px solid #00e4fe; border-radius: 12px; }
            QFrame#prep QLabel { background: transparent; }
            QLabel#pnote { color: #8a8a9c; font-size: 12px; }
            QProgressBar { background: #2b2b3a; border: none; border-radius: 3px; }
            QProgressBar::chunk { background: #00e4fe; border-radius: 3px; }""")
        ban.hide()
        self._prep_banner = ban
        self._prep = {}
        self.bus.prep.connect(self._on_prep)

    def _place_prep(self):
        b = getattr(self, "_prep_banner", None)
        if b is None:
            return
        wdt = min(760, self.width() - 80)
        b.resize(wdt, b.sizeHint().height())
        b.move((self.width() - wdt) // 2 + 60, 62)
        b.raise_()

    def _toggle_prep_pause(self):
        st = self._prep
        if st.get("running"):
            st["paused"] = not st["paused"]
            self._prep_pause.setText("Reprendre" if st["paused"] else "Pause")
            self._on_prep(st["done"], st["total"], "pause" if st["paused"] else "")

    def _on_prep(self, done, total, state):
        st = self._prep
        self._prep_bar.setRange(0, max(1, total))
        self._prep_bar.setValue(done)
        nb = lambda n: f"{n:,}".replace(",", "\u202f")
        if state == "fini":
            self._prep_text.setText(f"<b>Préparation terminée</b> · {nb(done)} "
                                    + ("morceaux prêts" if done > 1 else "morceau prêt") + " pour la soirée")
            self._prep_pause.hide()
            self.refresh_playlists(keep=True)
            self.status.setText("Préparation terminée : plus aucun calcul lourd pendant la soirée")
            QTimer.singleShot(8000, self._prep_banner.hide)
            self.start_library_tasks()
            return
        self._prep_pause.show()
        if state == "musique":
            extra = "en pause pendant la musique, reprend à l'arrêt"
        elif state == "pause":
            extra = "en pause"
        else:
            el = time.time() - st.get("t0", time.time())
            left = (total - done) * el / done if done >= 3 else None
            extra = (f"reste ≈ {max(1, round(left / 60))} min" if left is not None
                     else "premiers morceaux en cours, estimation du temps…")
        what = "de la bibliothèque" if st.get("folders") is None else (
            f"de « {self._display_name(st['folders'][0])} »" if len(st["folders"]) == 1
            else f"des {len(st['folders'])} playlists")
        self._prep_text.setText(f"<b>Préparation {what}</b> · {nb(done)} / {nb(total)} morceaux · {extra}")
        self.status.setText(f"Préparation : {nb(done)} / {nb(total)} morceaux · {extra}")
        if done % 10 == 0:
            self.refresh_playlists(keep=True)

    def mix_duration(self, rows, mode, first_index_plays_from_start=True):
        """Durée estimée d'une suite de morceaux dans le mix (s)."""
        total = 0.0
        for i, r in enumerate(rows):
            last = i == len(rows) - 1
            w = self.hl_known(r, mode) if mode else False
            if w:
                start = (float(r.get("first_beat") or 0) if (i == 0 and first_index_plays_from_start)
                         else w["entry"])
                end = float(r.get("duration") or 0) if last else w["exit"]
                total += max(0.0, end - start)
            elif w is None:                        # pas encore calculé : estimation
                total += min(effective_duration(r, last), 170.0)
            else:
                total += effective_duration(r, last)
        return total

    def _hl_mode(self):
        return "on" if self.btn_hl.isChecked() else None

    def vocal_map(self, track, compute=True):
        """Carte du chant d'un morceau (calculée une fois, puis gardée sur disque)."""
        from . import vocals as V
        r = track.row.get("_base") or track.row
        if (r.get("duration") or 0) > 600:        # plus de 10 minutes : pas de détection du chant
            return None
        key = self._hl_key(r)
        a = self.vocal_cache.get(key)
        if a is None and not compute:
            return None
        if a is None:
            with self._vocal_lock:
                lk = self._vocal_locks.setdefault(key, threading.Lock())
            with lk:
                a = self.vocal_cache.get(key)
                if a is None:
                    a = V.activity(track.audio)
                    self.vocal_cache.put(key, a)
        return a

    def _on_dj(self):
        on = self.btn_dj.isChecked()
        self.settings["dj_order"] = on
        save_settings(self.settings)
        if self.engine is not None:
            threading.Thread(target=self.engine.set_dj_order, args=(on,), daemon=True).start()
        if self.mode == "playlist" and self.current_folder:
            self.show_playlist(self.current_folder, keep_selection=True)
        self._queue_sig = None
        self.status.setText("Flow DJ : enchaînements au tempo et à la tonalité" if on
                            else "Ordre du dossier")

    def _on_highlights(self):
        mode = self._hl_mode()
        self.settings["highlights"] = mode
        save_settings(self.settings)
        if self.engine is not None:
            threading.Thread(target=self.engine.set_highlights, args=(mode,), daemon=True).start()
        self._update_playlist_header()
        self.status.setText("Temps forts : dès le prochain enchaînement, sans couper les paroles"
                            if mode else "Temps forts désactivés : morceaux en entier")
        if mode and self.engine is not None:
            self.want_hl(self._upcoming_rows(), urgent=True)

    def _on_seek(self, frac):
        eng = self.engine
        if eng is None:
            return
        t, _ = eng.now_playing()
        if t is None:
            return
        if not eng.seek(frac * t.length):
            self.status.setText("Impossible de se déplacer pendant un enchaînement")
        self.refresh_player()

    def styled_stop(self, style):
        if self.engine is None:
            return
        self.engine.stop_soft(style)
        self._update_play_icon()

    def soft_stop(self):
        """Bouton Stop : sortie en écho ; 2e appui pendant l'écho = arrêt immédiat."""
        if self.engine is None:
            return
        self.engine.stop_soft()
        self.transition_label.setText("〰 arrêt en écho")

    def stop(self):
        if self.output:
            self.output.stop()
            self.output = None
        if self.engine:
            self.engine.stop()
            self.engine = None
            self._clear_session()                     # arrêt voulu : rien à reprendre
        self.deck.set_engine(None)
        self.deck.set_style_state(None)
        self._shown_track_id = None
        self.chips.set_items(())
        self.fact_label.setText("")
        self.fact_label.hide()
        self.now_title.setText("Rien en cours")
        self.now_info.setText("")
        self.transition_label.setText("")
        self.progress.setValue(0)
        self.pos_label.setText("0:00")
        self.remain_label.setText("-0:00")
        self.mix_badge.set_state(None)
        self.counter.setText("")
        self.cover.setPixmap(self._placeholder(400))
        self.queue_list.clear()
        self._queue_sig = None
        self._update_buttons()
        self._refill_dots()

    def skip(self):
        if self.engine:
            self.engine.skip()

    # ------------------------------------------------------------ glisser-déposer vers « À suivre »

    # ------------------------------------------------------------ fin de playlist : la suite

    def _following_folder(self, folder):
        """Playlist qui suivra `folder` selon le choix « Ensuite » (ou None)."""
        mode = self.settings.get("after_playlist", "next")
        order = list(getattr(self, "_playlist_order", []))
        if str(folder).startswith("mood:"):
            if self._mood_after == "choose":
                return self.settings.get("after_playlist_folder")
            return folder if self._mood_after == "stay" else None
        if mode == "stop" or not folder:
            return None
        if mode == "repeat":
            return folder
        if mode == "choose":
            f = self.settings.get("after_playlist_folder")
            if f in order or str(f).startswith("mood:"):
                return f
        if folder in order and len(order) > 1:
            i = order.index(folder)
            for f in order[i + 1:] + order[:i]:
                # après « Disco & Funk » en entier, on ne rejoue pas ses sous-dossiers
                if not (str(folder).startswith(library.ALL) and library.under(f, folder[len(library.ALL):])):
                    return f
            return None
        return order[0] if order and order[0] != folder else None

    def _continue_playlist(self, folder):
        """Appelé par le moteur (autre fil) quand la playlist en cours se termine."""
        nxt = self._following_folder(folder)
        if not nxt:
            return None
        conn = db.connect(self.db_path)
        try:
            if nxt.startswith("mood:"):
                rows = self._next_mood_rows(nxt[5:], conn)
            else:
                rows = [dict(r, _src=nxt) for r in library.visible_tracks(conn, nxt, self.settings.get("hidden", {}))]
        finally:
            conn.close()
        mood = str(folder).startswith("mood:")
        if (self._mood_after if mood else self.settings.get("after_playlist")) == "choose":
            self.bus.after_used.emit()          # « Choisir » vaut pour une fois
        return (nxt, rows, not mood and self.settings.get("after_playlist") == "repeat") if rows else None

    def _on_after_used(self):
        self._mood_after = "stay"
        if self.settings.get("after_playlist") == "choose":
            self.settings["after_playlist"] = "next"
        save_settings(self.settings)
        self._sync_next_mode()

    def _sync_next_mode(self):
        """Choix proposés dans « Ensuite » : ceux d'une playlist ou ceux d'un mood."""
        mood = str(self._current_source() or "").startswith("mood:")
        items = [("stay", "Rester dans ce mood"), ("stop", "S'arrêter à la fin"), ("choose", "Choisir la suite…")] \
            if mood else [("next", "Playlist suivante"), ("repeat", "Recommencer cette playlist"),
                          ("stop", "S'arrêter à la fin"), ("choose", "Choisir la suite…")]
        box = self.next_pl_mode
        if [box.itemData(i) for i in range(box.count())] != [k for k, _ in items]:
            box.clear()
            for k, t in items:
                box.addItem(t, k)
        want = self._mood_after if mood else self.settings.get("after_playlist", "next")
        box.setCurrentIndex(max(0, box.findData(want)))

    def _on_next_mode(self, i):
        mode = self.next_pl_mode.itemData(i)
        if mode == "choose":
            menu = QMenu(self)
            sub = menu.addMenu("Un mood")
            for m in moods.MOODS:
                sub.addAction(m.name).setData("mood:" + m.id)
            menu.addSeparator()
            for f in getattr(self, "_playlist_order", []):
                a = menu.addAction(self._display_name(f))
                a.setData(f)
            act = menu.exec(self.next_pl_mode.mapToGlobal(self.next_pl_mode.rect().bottomLeft()))
            if act is None or not act.data():
                self._sync_next_mode()
                return
            self.settings["after_playlist_folder"] = act.data()
            if act.data().startswith("mood:"):
                self._prefetch_mood(act.data()[5:])
        if str(self._current_source() or "").startswith("mood:"):
            self._mood_after = mode
        else:
            self.settings["after_playlist"] = mode
        save_settings(self.settings)
        if self.engine is not None:
            self.engine.reset_continue()
        self._update_next_label()

    def _current_playing_folder(self):
        cur = self._current_track_row()
        if cur:
            return (cur.get("_base") or cur).get("_src") or (cur.get("_base") or cur).get("folder")
        return None

    _current_source = _current_playing_folder

    def _update_next_label(self):
        folder = self._current_playing_folder() or self.current_folder
        nxt = self._following_folder(folder)
        self._sync_next_mode()
        if not nxt:
            txt = "fin de la musique"
        elif nxt == folder and nxt.startswith("mood:"):
            txt = f"<b>{self._display_name(nxt)}</b>, sans fin"
        else:
            txt = f"<b>{self._display_name(nxt)}</b>"
        self.next_pl_label.setText(f"<span style='color:{tc('#8a8a9c')};font-size:11px;"
                                   f"letter-spacing:1px'>ENSUITE</span>&nbsp;&nbsp;{txt}")

    def _drop_rows(self, ids, at):
        if self.engine is None:
            self.status.setText("Lance d'abord une playlist, puis glisse des morceaux dans « À suivre »")
            return
        by_id = {r["id"]: r for r in self.shown_rows}
        rows = [by_id[i] if i in by_id else dict(self.conn.execute("SELECT * FROM tracks WHERE id=?", (i,)).fetchone() or {})
                for i in ids]
        rows = [r for r in rows if r]
        n = self.engine.insert_upcoming(at, rows)
        self.status.setText(f"{_plural(n)} ajouté{'s' if n > 1 else ''} à « À suivre »" if n
                            else "Déjà dans « À suivre »")
        self._queue_sig = None
        self.refresh_queue(select_pos=list(range(at, at + n)) if n else None)

    def _drop_move(self, positions, at):
        if self.engine is None:
            return
        new = self.engine.move_block(positions, at)
        self._queue_sig = None
        self.refresh_queue(select_pos=new)

    def _drop_files(self, paths, at):
        """Fichiers venus du Finder / de l'Explorateur : ajoutés dans l'ordre de
        leurs noms ; analysés au passage (le premier d'abord), sans les mettre
        dans une playlist ni toucher aux fichiers."""
        if self.engine is None:
            self.status.setText("Lance d'abord une playlist, puis glisse des morceaux dans « À suivre »")
            return
        files = []
        for p in paths:
            pp = Path(p)
            if pp.is_dir():
                files += [f for f in pp.rglob("*") if f.suffix.lower() in AUDIO_EXT and not f.name.startswith(".")]
            elif pp.suffix.lower() in AUDIO_EXT:
                files.append(pp)
        files = sorted(dict.fromkeys(files), key=lambda f: library._natural_key(f.name))
        if not files:
            self.status.setText("Aucun fichier audio dans ce que tu as glissé")
            return
        self.status.setText(f"Ajout de {_plural(len(files))} à « À suivre »…")
        threading.Thread(target=self._drop_files_run, args=(files, at), daemon=True,
                         name="ajout-fichiers").start()

    def _drop_files_run(self, files, at):
        from . import analysis
        conn = db.connect(self.db_path)
        k = 0
        for f in files:
            try:
                st = f.stat()
                row = conn.execute("SELECT * FROM tracks WHERE path=?", (str(f),)).fetchone()
                if row is None or abs(row["mtime"] - st.st_mtime) > 1e-6:
                    tags = library.read_tags(f)
                    vals = dict(path=str(f), folder=str(f.parent), filename=f.name, mtime=st.st_mtime, **tags)
                    if row is None:
                        if not any(library.under(f.parent, r) for r in self.settings.get("roots", [])):
                            ext = self.settings.setdefault("external", [])
                            if str(f.parent) not in ext:
                                ext.append(str(f.parent))
                                save_settings(self.settings)
                        cur = conn.execute(
                            "INSERT INTO tracks(path, folder, filename, title, artist, album, genre, "
                            "year, track_no, duration, mtime) VALUES (:path, :folder, :filename, :title, "
                            ":artist, :album, :genre, :year, :track_no, :duration, :mtime)", vals)
                        vals["id"] = cur.lastrowid
                    else:
                        conn.execute("UPDATE tracks SET title=:title, artist=:artist, duration=:duration, "
                                     "mtime=:mtime WHERE path=:path", vals)
                        vals["id"] = row["id"]
                    db.fts_upsert(conn, vals)
                    conn.commit()
                    row = conn.execute("SELECT * FROM tracks WHERE path=?", (str(f),)).fetchone()
                if row["analyzed_mtime"] != row["mtime"] and (row["duration"] or 0) > analysis.MAX_ANALYSIS_S:
                    conn.execute("UPDATE tracks SET analyzed_mtime=? WHERE id=?", (row["mtime"], row["id"]))
                    conn.commit()
                    row = conn.execute("SELECT * FROM tracks WHERE path=?", (str(f),)).fetchone()
                if row["analyzed_mtime"] != row["mtime"]:
                    try:
                        res = analysis.analyze_file(str(f))
                        conn.execute(
                            "UPDATE tracks SET bpm=?, first_beat=?, key_name=?, camelot=?, mix_in=?, "
                            "intro_end=?, outro_start=?, energy=?, analyzed_mtime=? WHERE id=?",
                            (res["bpm"], res["first_beat"], res["key_name"], res["camelot"], res["mix_in"],
                             res["intro_end"], res["outro_start"], res["energy"], row["mtime"], row["id"]))
                    except Exception:
                        conn.execute("UPDATE tracks SET analyzed_mtime=? WHERE id=?", (row["mtime"], row["id"]))
                    conn.commit()
                    row = conn.execute("SELECT * FROM tracks WHERE path=?", (str(f),)).fetchone()
                self.bus.drop_ready.emit(at + k, dict(row), len(files))
                k += 1
            except Exception as e:
                self.bus.log.emit(f"⚠ {f.name} : {e}")
        conn.close()

    def _on_drop_ready(self, pos, row, total):
        if self.engine is None:
            return
        n = self.engine.insert_upcoming(pos, [row])
        self._queue_sig = None
        self.refresh_queue()
        self._drop_count = getattr(self, "_drop_count", 0) + n
        self.status.setText(f"« {row.get('title') or row['filename']} » ajouté à « À suivre »"
                            + (f" ({_plural(total)} en tout)" if total > 1 else ""))

    def queue_selected(self, front: bool):
        rows = self._selected_rows()
        if not (rows and self.engine):
            return
        (self.engine.play_next_many if front else self.engine.enqueue_many)(rows)
        if len(rows) == 1:
            self.status.setText(f"« {rows[0].get('title') or rows[0]['filename']} » " +
                                ("jouera ensuite" if front else "ajouté à la file"))
        else:
            self.status.setText(f"{len(rows)} morceaux " +
                                ("joueront ensuite" if front else "ajoutés à la file"))
        self.refresh_queue()

    def _queue_pos(self):
        it = self.queue_list.currentItem()
        if it is None:
            return None
        data = it.data(Qt.UserRole)
        return data[1] if data else None

    def _priority_index(self):          # compatibilité
        return self._queue_pos()

    def remove_from_queue(self):
        pos = self._queue_positions()
        if not pos or self.engine is None:
            self.status.setText("Choisis d'abord un ou plusieurs morceaux dans « À suivre »")
            return
        n = self.engine.remove_upcoming_many(pos)
        if n < len(pos):
            self.status.setText("Un morceau est déjà en train de s'enchaîner : il reste")
        elif n > 1:
            self.status.setText(f"{n} morceaux retirés de « À suivre »")
        self._queue_sig = None
        self.refresh_queue(select_pos=[max(0, min(min(pos), self.queue_list.count() - 1 - n))])

    def move_in_queue(self, delta):
        pos = self._queue_positions()
        if not pos or self.engine is None:
            self.status.setText("Choisis d'abord un ou plusieurs morceaux dans « À suivre »")
            return
        new = self.engine.move_upcoming_many(pos, delta)
        if new == sorted(pos) and 0 <= (min(pos) if delta < 0 else max(pos)) + delta < self.queue_list.count():
            self.status.setText("Ce morceau est déjà en train de s'enchaîner")
        self._queue_sig = None
        self.refresh_queue(select_pos=new)

    def _queue_positions(self):
        out = []
        for it in self.queue_list.selectedItems():
            data = it.data(Qt.UserRole)
            if data:
                out.append(data[1])
        if not out and self._queue_pos() is not None:
            out = [self._queue_pos()]
        return sorted(out)

    # ------------------------------------------------------- durée des transitions

    def _mix_seconds(self):
        v = self.mix_len.value()
        return None if v <= 1 else float(v)

    def _show_mix_len(self, v):
        self.mix_len_label.setText("Auto" if v <= 1 else f"{v} s")

    def _on_mix_len(self, v):
        self._show_mix_len(v)
        self._mix_len_timer.start()

    def _apply_mix_len(self):
        secs = self._mix_seconds()
        self.settings["mix_seconds"] = secs
        save_settings(self.settings)
        if self.engine:
            self.engine.set_mix_seconds(secs)
        self.status.setText("Transitions : durée choisie par l'appli" if secs is None
                            else f"Transitions d'environ {secs:.0f} s (dès le prochain enchaînement)")

    # ------------------------------------------------------------------ thème

    def _ss(self, w, sheet: str):
        """Feuille de style d'un élément, adaptée au thème (et réappliquée s'il change)."""
        w.setProperty("css0", sheet)
        w.setStyleSheet(theme.css(sheet))

    def _on_theme(self, light: bool):
        self.settings["theme"] = "clair" if light else "sombre"
        save_settings(self.settings)
        self.apply_theme()

    def apply_theme(self):
        theme.set_light(self.theme_switch.light)
        QApplication.instance().setStyleSheet(theme.app_css(STYLE))
        for w in self.findChildren(QWidget):
            sheet = w.property("css0")
            if sheet:
                w.setStyleSheet(theme.css(sheet))
        self.btn_full.setIcon(make_icon("fullscreen", 18, tc("#c9c9d6")))
        self._sync_update_button()
        if hasattr(self, "_small_ph"):
            del self._small_ph
        self._update_logo()
        self._update_next_label()
        self._update_playlist_header()
        self._update_buttons()
        self.deck.restyle()
        if self.shown_rows:
            self._fill_table(self.shown_rows, keep_selection=True)
        self._show_current_cover()
        self._queue_sig = None
        self.refresh_queue()
        self.live.update()
        t = self.engine.now_playing()[0] if self.engine else None
        if t is not None:
            self._show_info(t.row.get("_base") or t.row)

    def _on_volume(self, v):
        if self.engine:
            self.engine.volume = v / 100
        self.volume_label.setText(str(v))
        self.settings["volume"] = v / 100
        save_settings(self.settings)

    # ---------------------------------------------------------------- rafraîchissement

    def _update_play_here(self):
        playing = self._is_playing()
        short = getattr(self, "_compact", False)
        what, here = ("ce mood", "ce mood") if self.mode == "mood" else ("cette playlist", "la playlist ici")
        txt = (("⇄  Enchaîner" if short else f"⇄  Enchaîner {what}") if playing
               else "▶  Lancer" if short else f"▶  Lancer {here}")
        if self.mode == "mood" and self._current_source() == "mood:" + self.current_mood \
                and self._selected_row() is None:
            txt = "⇄  Changer d'ambiance"
        if self.btn_play_here.text() != txt:
            self.btn_play_here.setText(txt)
            self.btn_play_here.setToolTip(
                "Passe à cette playlist en fondu, sans couper la musique (durée : réglette ⇄)"
                if playing else "Lance la playlist à partir du morceau sélectionné (Entrée ou double-clic)")
        key = (self._current_playing_folder(), self.settings.get("after_playlist"), self._mood_after,
               self.settings.get("after_playlist_folder"))
        if key != getattr(self, "_next_key", None):
            self._next_key = key
            self._update_next_label()
            if self.mode == "moods":
                self._refresh_cards()

    def refresh_player(self):
        eng = self.engine
        self._update_play_here()
        if eng is None:
            return
        if eng.finished:
            stopped = eng.stopping
            self.stop()
            self.now_info.setText("Arrêté" if stopped else "Fin de la playlist")
            return
        self._update_play_icon()
        if eng.style_events:
            eng.style_events.clear()
            self.status.setText("Pad utilisé : retour en Auto pour les enchaînements suivants")
        self.deck.set_style_state(eng.next_style)
        self.deck.set_toggles(self.btn_hl.isChecked(), self.btn_dj.isChecked())
        st = eng.transition_state()
        if eng.paused:
            self.mix_badge.set_state(None)
            self.transition_label.setText("❚❚ en pause — Lecture pour reprendre")
            return
        if eng.stopping:
            self.mix_badge.set_state("pause" if eng.pausing else "stop", 0,
                                     {"pause": "Pause en écho…", "turntable": "Le disque ralentit…",
                                      "pullup": "Pull-up !"}.get(eng.stop_style, "Arrêt en écho…"))
        elif st:
            kind, frac, why = st
            tgt = eng.transition_target()
            name = (tgt.row.get("title") or "") if tgt is not None else ""
            self.mix_badge.set_state(kind, frac, f"→ {name}" + (f"   ·   {why}" if why else ""))
        else:
            self.mix_badge.set_state(None)
        t, pos = eng.now_playing()
        if t is None:
            return
        with eng.lock:
            hist = [r["id"] for r in eng.history]
        new_played = set(hist) - {t.id}
        title = t.row.get("title") or Path(t.row["path"]).stem
        if (self.now_title.text() != title or not new_played <= self.played_ids
                or getattr(self, "_shown_track_id", None) != t.id):
            self._shown_track_id = t.id
            self.played_ids |= new_played
            self.now_title.setText(title)
            self._refill_dots()
            self._show_current_cover()
            self._show_info(t.row.get("_base") or t.row)
        self._update_counter(eng, t, pos)
        self.now_info.setText(t.row.get("artist") or "")
        self.pos_label.setText(_fmt(pos))
        self.remain_label.setText("-" + _fmt(max(0.0, t.length - pos)))
        self.progress.seekable = not (eng.in_transition() or eng.stopping)
        win = self._hl_cache.get((t.id, eng.hl_mode)) if eng.hl_mode else None
        if eng.hl_mode and (t.id, eng.hl_mode) not in self._hl_cache:
            self._hl_cache[(t.id, eng.hl_mode)] = None
            def calc(tr=t, mode=eng.hl_mode, e=eng):
                try:
                    self._hl_cache[(tr.id, mode)] = e.hl_window(tr)
                except Exception:
                    pass
            threading.Thread(target=calc, daemon=True).start()
        chips = []
        if t.analyzed:
            chips = [(f"{t.bpm:.0f} BPM", neon.CYAN), (f"{t.row.get('camelot')} · {t.row.get('key_name')}", neon.LIME)]
            if win:
                chips.append((f"★ {_fmt(win['entry'])}", neon.MAGENTA))
        self.chips.set_items(chips)
        self.progress.zone = ((win["entry"] / t.length, win["exit"] / t.length) if win else None)
        if self.progress.dragging:
            pos = self.progress.value() / 1000 * t.length      # aperçu pendant le glisser
            self.pos_label.setText(_fmt(pos))
            self.remain_label.setText("-" + _fmt(max(0.0, t.length - pos)))
        else:
            self.progress.setValue(int(1000 * pos / max(t.length, 1)))
        kind = eng.in_transition()
        target = eng.transition_target()
        if eng.stopping:
            self.transition_label.setText({"pause": "❚❚ pause en écho", "turntable": "◉ arrêt 33 tours",
                                           "pullup": "↺ pull-up"}.get(eng.stop_style, "〰 arrêt en écho"))
        elif kind and target is not None and target.id != t.id:
            name = target.row.get("title") or ""
            name = name if len(name) < 40 else name[:38] + "…"
            self.transition_label.setText({"beatmatch": "⇄ mix calé vers ", "echo": "〰 écho vers ", "filtre": "〰 filtre + écho vers ", "pullup": "↺ pull-up vers ",
                                           "fade": "fondu vers "}.get(kind, "") + name)
        elif kind:
            self.transition_label.setText({"beatmatch": "⇄ mix calé", "echo": "〰 sortie en écho", "filtre": "〰 filtre + écho", "pullup": "↺ pull-up",
                                           "fade": "fondu"}.get(kind, ""))
        else:
            nt = eng.next_transition()
            if nt is not None:
                secs, k, _why, fb = nt
                m, sec = divmod(int(max(0, secs)), 60)
                self.transition_label.setText(
                    f"Enchaînement dans {m}:{sec:02d} · " +
                    {"beatmatch": "mix calé", "echo": "écho", "filtre": "filtre + écho",
                     "pullup": "pull-up", "fade": "fondu"}.get(k, k) + (" ⚠" if fb else ""))
                self.transition_label.setToolTip(fb or _why)
            else:
                self.transition_label.setText("")
        self.refresh_queue()

    def _update_counter(self, eng, t, pos):
        """Durée totale, temps restant et heure de fin estimée."""
        upcoming = [r for _, r in eng.upcoming(1000)]
        mode = eng.hl_mode
        if not upcoming:
            cur_end = t.length
        elif mode and t.analyzed:
            w = self.hl_known(t.row.get("_base") or t.row, mode)
            cur_end = w["exit"] if w else t.outro_start
            if w and cur_end < pos + 12:            # activé après le passage : sortie à la phrase suivante
                cur_end = pos + 12 + 4 * t.bar
        else:
            cur_end = t.outro_start if t.analyzed else t.length
        cur_left = max(0.0, cur_end - pos)
        if mode:
            self.want_hl(upcoming, urgent=True)
        if mode:
            left = cur_left + self.mix_duration(upcoming, mode, first_index_plays_from_start=False)
        else:
            left = cur_left + sum(effective_duration(r, i == len(upcoming) - 1)
                                  for i, r in enumerate(upcoming))
        end = time.localtime(time.time() + left)
        self.counter.setText(f"Reste ≈ {_fmt_long(left)} · {len(upcoming)} morceau{'x' if len(upcoming) > 1 else ''} · "
                             f"fin vers {end.tm_hour}:{end.tm_min:02d}")

    def _refill_dots(self):
        if self.mode == "search":
            self.run_search()
        elif self.mode == "mood":
            self._fill_table(self.shown_rows, keep_selection=True)
        elif self.mode == "moods":
            self._refresh_cards()
        elif self.current_folder:
            self.show_playlist(self.current_folder, keep_selection=True)

    def refresh_queue(self, select_pos=None):
        if self.engine is None:
            return
        items = self.engine.upcoming(40)
        sig = [(k, r["id"]) for k, r in items]
        if getattr(self, "_queue_sig", None) == sig and select_pos is None:
            return
        self._queue_sig = sig
        if select_pos is None:
            cur_sel = set(self._queue_positions())
        else:
            cur_sel = set(select_pos) if isinstance(select_pos, (list, tuple, set)) else {select_pos}
        self.queue_list.blockSignals(True)
        self.queue_list.clear()
        for pos, (kind, r) in enumerate(items):
            it = QListWidgetItem(f"{r.get('title') or r['filename']}\n{r.get('artist') or ''}")
            it.setData(neon.ROW, {"kind": kind, "title": r.get("title") or r["filename"],
                                  "artist": r.get("artist") or "",
                                  "bpm": f"{r['bpm']:.0f}" if r.get("bpm") else ""})
            pm = self.cover_pix.get(r["id"])
            if pm is None:
                self.want_cover(r)
                pm = self._generated(r, 76)
            it.setIcon(QIcon(pm))
            it.setData(Qt.UserRole, (kind, pos))
            self.queue_list.addItem(it)
        first = True
        for pos in sorted(cur_sel):
            it = self.queue_list.item(pos)
            if it is None:
                continue
            if first:
                self.queue_list.setCurrentItem(it)
                first = False
            it.setSelected(True)
        self.queue_list.blockSignals(False)

    def _confirm_quit(self) -> str:
        """Fenêtre de confirmation quand la musique joue : « continue » (par défaut,
        aussi pour Entrée / Espace / Échap), « echo » ou « now »."""
        from PySide6.QtWidgets import QDialog
        eng = self.engine
        dlg = QDialog(self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setModal(True)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(6)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(make_icon("turntable", 30, tc("#00e4fe")).pixmap(30, 30))
        head.addWidget(icon, alignment=Qt.AlignTop)
        col = QVBoxLayout()
        title = QLabel("La musique joue encore")
        title.setObjectName("nowTitle")
        col.addWidget(title)
        t = eng.now_playing()[0] if eng else None
        n = len(eng.upcoming(1000)) if eng else 0
        info = []
        if t is not None:
            info.append("En cours : " + (t.row.get("title") or t.label))
        if n:
            rest = self.counter.text().split("·")[0].replace("Reste", "").strip()
            info.append(f"Encore {n} morceau{'x' if n > 1 else ''}" + (f", {rest}" if rest else ""))
        sub = QLabel("\n".join(info))
        sub.setObjectName("nowInfo")
        col.addWidget(sub)
        q = QLabel("Veux-tu vraiment quitter MixApp ?")
        q.setContentsMargins(0, 8, 0, 4)
        col.addWidget(q)
        head.addSpacing(10)
        head.addLayout(col, 1)
        v.addLayout(head)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        choice = {"v": "continue"}
        now = QPushButton("Quitter tout de suite")
        echo = QPushButton("Finir en écho et quitter")
        keep = QPushButton("Continuer la soirée")
        keep.setObjectName("primary")
        for b, k in ((now, "now"), (echo, "echo"), (keep, "continue")):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, k=k: (choice.__setitem__("v", k), dlg.accept()))
            row.addWidget(b)
        keep.setDefault(True)
        keep.setAutoDefault(True)
        v.addSpacing(8)
        v.addLayout(row)
        dlg.setStyleSheet(theme.css("QDialog { background: #0f0f16; }"))
        keep.setFocus()
        self._quit_dialog = dlg
        dlg.exec()                     # Échap ferme la fenêtre = on continue
        self._quit_dialog = None
        return choice["v"]

    def closeEvent(self, e):
        eng = self.engine
        if eng is not None and not eng.finished and not getattr(self, "_quitting", False):
            choice = self._confirm_quit()
            if choice == "continue":
                self._install = None
                e.ignore()
                return
            if choice == "echo" and not eng.paused:
                self._quitting = True
                e.ignore()
                eng.stop_soft("echo")
                t0 = time.time()

                def wait():
                    if (self.engine is None or self.engine.finished or self.engine.cur is None
                            or time.time() - t0 > 8):
                        self.close()
                    else:
                        QTimer.singleShot(100, wait)
                QTimer.singleShot(100, wait)
                return
        self.stop()
        self.deck.shutdown()
        if self.observer:
            self.observer.stop()
        self._open_installer()
        super().closeEvent(e)


class _TooltipDelay(QProxyStyle):
    """Infobulles après 3 s de survol (pour ne pas gêner pendant la soirée)."""

    def styleHint(self, hint, option=None, widget=None, data=None):
        if hint == QStyle.SH_ToolTip_WakeUpDelay:
            return 3000
        if hint == QStyle.SH_ToolTip_FallAsleepDelay:
            return 3000
        return super().styleHint(hint, option, widget, data)


def _install_error_log():
    """Toute erreur inattendue est notée (dossier de l'appli + Téléchargements),
    pour pouvoir la corriger sans deviner."""
    import traceback

    def write(text):
        stamp = time.strftime("%d/%m/%Y %H:%M:%S")
        try:
            from . import __version__
        except Exception:
            __version__ = "?"
        block = f"\n=== {stamp} · MixApp {__version__} ===\n{text}"
        for d in (db.data_dir(), Path.home() / "Downloads"):
            try:
                f = d / ("erreurs.log" if d == db.data_dir() else "MixApp-erreurs.txt")
                old = f.read_text("utf-8")[-200_000:] if f.exists() else ""
                f.write_text(old + block, encoding="utf-8")
            except Exception:
                pass

    def hook(t, v, tb):
        write("".join(traceback.format_exception(t, v, tb)))
        sys.__excepthook__(t, v, tb)

    sys.excepthook = hook
    threading.excepthook = lambda a: write(f"[fil {a.thread.name if a.thread else '?'}]\n"
                                           + "".join(traceback.format_exception(a.exc_type, a.exc_value,
                                                                                a.exc_traceback)))


def main(argv=None):
    _install_error_log()
    # le fil audio récupère la main plus vite quand l'analyse tourne en fond (anti-craquements)
    sys.setswitchinterval(0.001)
    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName(APP_NAME)
    app.setStyle(_TooltipDelay(app.style().name()))
    neon.load_fonts()
    app.setStyleSheet(STYLE)
    w = MainWindow(os.environ.get("MIXAPP_DB"))
    w.show()
    if os.environ.get("MIXAPP_TOUR"):              # captures pour les tutoriels
        from . import tour
        tour.run(w, os.environ["MIXAPP_TOUR"])
    code = app.exec()
    # tout est sauvegardé et la fenêtre fermée : on sort tout de suite, sans laisser
    # Python démonter Qt pendant qu'un fil de fond (pochette, analyse…) travaille
    # encore — ce qui peut faire « quitter inopinément » l'appli sur Mac
    try:
        w.conn.commit()
    except Exception:
        pass
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    sys.exit(main())
