"""Fenêtre de MixRanger."""
from __future__ import annotations
import csv
import json
import os
import re
import subprocess
import sys
import threading
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPointF, QSortFilterProxyModel, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton, QRadioButton, QScrollArea, QSplitter,
                               QStackedWidget, QTableView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import VERSION, audio, classify, dupes, ideas, names, plan, scan
from .pages import ControlPage, ListPage

CSS = """
* { font-family: Inter; font-size: 14px; color: #f5f5fa; }
QMainWindow, QDialog, QStackedWidget, QWidget#page, QWidget#body { background: #0f0f16; }
QWidget#side { background: #07070b; }
QLabel { background: transparent; }
QLabel#brand { font-size: 21px; font-weight: 700; }
QLabel#h1 { font-size: 26px; font-weight: 700; }
QLabel#h2 { font-size: 16px; font-weight: 600; }
QLabel#dim { color: #a4a4b4; }
QLabel#num { font-size: 28px; font-weight: 700; color: #00e4fe; }
QLabel#warn { color: #ffae1b; }
QPushButton { background: #20202e; border: none; border-radius: 8px; padding: 9px 16px; font-weight: 600; }
QPushButton:hover { background: #2b2b3a; }
QPushButton:disabled { color: #5c5c6e; background: #171722; }
QPushButton:focus { border: 2px solid #00e4fe; padding: 7px 14px; }
QPushButton#primary { background: #00e4fe; color: #07070b; }
QPushButton#primary:hover { background: #6cf0ff; }
QPushButton#primary:disabled { background: #20202e; color: #8a8a9c; }
QPushButton#nav { background: transparent; text-align: left; padding: 11px 14px; color: #c9c9d6; }
QPushButton#nav:focus { border: 2px solid #3a3a48; padding: 9px 12px; }
QPushButton#nav:hover { background: #171722; }
QPushButton#nav:checked { background: #20202e; color: #00e4fe; }
QPushButton#nav:disabled { color: #5c5c6e; }
QFrame#card { background: #171722; border-radius: 12px; }
QLineEdit, QComboBox { background: #171722; border: 1px solid #3a3a48; border-radius: 8px; padding: 8px 10px; }
QLineEdit:focus, QComboBox:focus { border-color: #00e4fe; }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox::down-arrow { image: url("@/bas.png"); width: 12px; height: 12px; }
QCheckBox::indicator, QTreeWidget::indicator, QTableView::indicator { width: 18px; height: 18px; border-radius: 5px; border: 2px solid #8a8a9c; background: #0f0f16; }
QCheckBox::indicator:checked, QTreeWidget::indicator:checked, QTableView::indicator:checked { border-color: #00e4fe; background: #00e4fe; image: url("@/coche.png"); }
QRadioButton::indicator { width: 18px; height: 18px; border-radius: 11px; border: 2px solid #8a8a9c; background: #0f0f16; }
QRadioButton::indicator:checked { border-color: #00e4fe; image: url("@/point.png"); }
QCheckBox:disabled { color: #5c5c6e; }
QComboBox QAbstractItemView { background: #171722; selection-background-color: #26263a; }
QTableView, QTreeWidget, QListWidget { background: #171722; alternate-background-color: #1b1b28; border: none;
  border-radius: 10px; gridline-color: transparent; selection-background-color: #26263a; selection-color: #f5f5fa; outline: 0; }
QTableView::item, QTreeWidget::item, QListWidget::item { padding: 6px 4px; }
QHeaderView::section { background: #171722; color: #a4a4b4; border: none; border-bottom: 1px solid #2b2b3a; padding: 8px 6px; font-weight: 600; }
QTableCornerButton::section { background: #171722; border: none; }
QProgressBar { background: #20202e; border: none; border-radius: 5px; max-height: 10px; min-height: 10px; }
QProgressBar::chunk { background: #00e4fe; border-radius: 5px; }
QCheckBox, QRadioButton { background: transparent; spacing: 9px; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; } QScrollBar::handle:vertical { background: #3a3a48; border-radius: 5px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 10px; } QScrollBar::handle:horizontal { background: #3a3a48; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; border: none; width: 0; height: 0; }
QSplitter::handle { background: transparent; width: 12px; }
QToolTip { background: #20202e; color: #f5f5fa; border: 1px solid #3a3a48; }
"""
PRESETS = ["Accueil & apéro", "Ouverture de bal", "Dancefloor", "Slows", "Fin de soirée", "Joker"]


def css():
    """Feuille de style, avec ses trois petits dessins (coche, point, flèche) tracés au démarrage."""
    d = scan.data_dir()
    for name, col, pts in (("coche", "#07070b", ((7, 19), (14, 26), (29, 10))), ("bas", "#c9c9d6", ((7, 13), (18, 24), (29, 13))),
                           ("point", "#00e4fe", None)):
        px = QPixmap(36, 36)
        px.fill(Qt.transparent)
        q = QPainter(px)
        q.setRenderHint(QPainter.Antialiasing)
        if pts:
            q.setPen(QPen(QColor(col), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            q.drawPolyline([QPointF(*p) for p in pts])
        else:
            q.setPen(Qt.NoPen)
            q.setBrush(QColor(col))
            q.drawEllipse(QPointF(18, 18), 11, 11)
        q.end()
        px.save(str(d / f"{name}.png"))
    return CSS.replace("@", d.as_posix())


def lab(text="", name="", wrap=True):
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def btn(text, f, name="", tip=""):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda *_: f())
    return b


def row(*ws, stretch=None):
    h = QHBoxLayout()
    h.setSpacing(10)
    for w in ws:
        h.addStretch(1) if w is None else h.addWidget(w, 1 if w is stretch else 0)
    return h


def pl(n, one, many=None):
    return f"{n:,} {one if n < 2 else many or one + 's'}".replace(",", " ")


class Job(QThread):
    tick = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn, self.stop = fn, False

    def run(self):
        try:
            self.done.emit(self.fn(self))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(str(e) or type(e).__name__)


def analyse_job(root, cache, sound):
    def go(job):
        job.tick.emit(0, 0, "Recherche des fichiers…")
        files = scan.find(root)
        T, n = [], len(files)
        with ThreadPoolExecutor(4) as ex:
            def rd(p):
                try:
                    return None if job.stop else scan.read(p, root)
                except OSError:
                    return None
            for i, t in enumerate(ex.map(rd, files), 1):
                if t:
                    T.append(t)
                if i % 10 == 0 or i == n:
                    job.tick.emit(i, n, f"Lecture des tags : {i} sur {n}")
        if sound and not job.stop:
            todo = []
            for t in T:
                r = cache.get(t)
                if r:
                    t.update(r, analyzed=True)
                elif not t["error"] and t["ext"].lower() in scan.SOUND and t["duration"] <= 5400:
                    todo.append(t)

            def one(t):
                if job.stop:
                    return t, None, None
                try:
                    return t, audio.analyze(t["path"], t["duration"]), None
                except Exception as e:
                    return t, None, str(e)
            m = len(todo)
            with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as ex:
                for i, f in enumerate(as_completed([ex.submit(one, t) for t in todo]), 1):
                    t, r, err = f.result()
                    if r:
                        t.update(r, analyzed=True)
                        cache.put(t, r)
                    elif err:
                        t["error"] = "son illisible"
                    if not job.stop:
                        job.tick.emit(i, m, f"Analyse du son : {i} sur {m}")
        names.harmonize(T)
        for t in T:
            f = cache.read("fix", t["audio_id"])
            if f:
                scan.apply_fix(t, f)
        job.tick.emit(0, 0, "Recherche des doublons…")
        for t in T:
            t["auto"] = (t["new_artist"], t["new_title"])
        return T, dupes.find(T)
    return go


class Model(QAbstractTableModel):
    """Tableau de morceaux. cols : (titre, fonction, champ modifiable ou None)."""
    edited = Signal(object, str)

    def __init__(self, cols, rows=()):
        super().__init__()
        self.cols, self.rows = cols, list(rows)

    def set(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def rowCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.rows)

    def columnCount(self, p=QModelIndex()):
        return len(self.cols)

    def headerData(self, s, o, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and o == Qt.Horizontal:
            return self.cols[s][0]

    def data(self, ix, role=Qt.DisplayRole):
        t = self.rows[ix.row()]
        c = self.cols[ix.column()]
        if c[2] == "on":
            return (Qt.Checked if t["on"] else Qt.Unchecked) if role == Qt.CheckStateRole else ((0, int(t["on"])) if role == Qt.UserRole else None)
        if role in (Qt.DisplayRole, Qt.EditRole, Qt.ToolTipRole):
            v = c[1](t)
            return v if role != Qt.ToolTipRole else str(v or "")
        if role == Qt.UserRole:
            v = c[1](t)
            return (0, v) if isinstance(v, (int, float)) else (1, names.plain(str(v or "")))
        if role == Qt.ForegroundRole and c[2]:
            return QColor("#00e4fe")

    def flags(self, ix):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if self.cols[ix.column()][2] == "on":
            return f | Qt.ItemIsUserCheckable
        return f | Qt.ItemIsEditable if self.cols[ix.column()][2] else f

    def setData(self, ix, v, role=Qt.EditRole):
        k = self.cols[ix.column()][2]
        if k == "on" and role == Qt.CheckStateRole:
            self.rows[ix.row()]["on"] = Qt.CheckState(v) == Qt.Checked
            self.dataChanged.emit(ix, ix)
            self.edited.emit(self.rows[ix.row()], k)
            return True
        if role != Qt.EditRole or not k:
            return False
        v = names.nfc(str(v)).strip()
        if not v and k in ("new_title", "new", "year", "style"):
            return False
        if k == "year" and not re.fullmatch(r"(19[2-9]|20[0-4])\d", v):
            return False
        self.rows[ix.row()][k] = v
        self.dataChanged.emit(self.index(ix.row(), 0), self.index(ix.row(), len(self.cols) - 1))
        self.edited.emit(self.rows[ix.row()], k)
        return True


class Proxy(QSortFilterProxyModel):
    text, only = "", None

    def lessThan(self, a, b):
        return a.data(Qt.UserRole) < b.data(Qt.UserRole)

    def filterAcceptsRow(self, r, p):
        m = self.sourceModel()
        t = m.rows[r]
        if self.only and not self.only(t):
            return False
        return all(w in names.plain(" ".join(str(c[1](t) or "") for c in m.cols)) for w in self.text.split())

    def refresh(self):
        self.beginResetModel()
        self.endResetModel()


class Table(QTableView):
    def __init__(self, cols, widths, play):
        super().__init__()
        self.m = Model(cols)
        self.p = Proxy()
        self.p.setSourceModel(self.m)
        self.setModel(self.p)
        self.setSortingEnabled(True)
        self.sortByColumn(-1, Qt.AscendingOrder)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(34)
        h = self.horizontalHeader()
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i, w in enumerate(widths):
            if w:
                self.setColumnWidth(i, w)
            else:
                h.setSectionResizeMode(i, QHeaderView.Stretch)
        QShortcut(QKeySequence(Qt.Key_Space), self, lambda: play((self.selected() or [None])[0]), context=Qt.WidgetShortcut)

    def selected(self):
        return [self.m.rows[self.p.mapToSource(i).row()] for i in self.selectionModel().selectedRows()]

    def search(self, s):
        self.p.text = names.plain(s)
        self.p.refresh()


fname = lambda t: names.nfc(os.path.basename(t["path"]))
qual = lambda t: "illisible" if t["error"] else ("sans perte" if t["ext"].lower() in dupes.LOSSLESS and not dupes.fake(t)
                                                 else f"faux {t['kbps']} (≈ {dupes.quality(t)})" if dupes.fake(t) else f"{t['kbps']} kb/s")


class Win(QMainWindow, ControlPage, ListPage):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MixRanger")
        self.resize(1240, 800)
        self.setMinimumSize(980, 640)
        self.T, self.groups, self.job, self.player, self.playing = [], [], None, None, None
        self.cache = scan.Cache()
        self.cfg_path = scan.data_dir() / "reglages.json"
        try:
            self.cfg = json.loads(self.cfg_path.read_text(encoding="utf-8"))
        except Exception:
            self.cfg = {}
        side = QWidget(objectName="side")
        side.setFixedWidth(224)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 24, 14, 16)
        sl.setSpacing(4)
        sl.addWidget(lab("MixRanger", "brand"))
        sl.addWidget(lab("Ta musique, bien rangée", "dim"))
        sl.addSpacing(18)
        self.stack = QStackedWidget()
        self.nav = []
        for i, (n, f) in enumerate((("Ma musique", self.p_home), ("Doublons", self.p_dupes), ("Contrôle", self.p_control), ("Noms", self.p_names),
                                    ("Dossiers Serato", self.p_folders), ("Idées", self.p_ideas), ("Appliquer", self.p_apply),
                                    ("Listes clients", self.p_lists))):
            if i == 7:
                sl.addSpacing(16)
            b = btn(n, lambda i=i: self.go(i), "nav")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            self.nav.append(b)
            sl.addWidget(b)
            self.stack.addWidget(f())
        sl.addStretch(1)
        self.now = lab("", "dim")
        self.stop_b = btn("■  Arrêter l'écoute", self.stop_play)
        self.stop_b.hide()
        sl.addWidget(self.now)
        sl.addWidget(self.stop_b)
        sl.addWidget(lab(f"Version {VERSION}", "dim"))
        body = QWidget(objectName="body")
        h = QHBoxLayout(body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(side)
        h.addWidget(self.stack, 1)
        self.setCentralWidget(body)
        self.timer = QTimer(self, interval=500, timeout=self.poll_play)
        self.enable(False)
        self.go(0)
        self.refresh_undo()

    # ---- cadre
    def page(self, title, sub):
        w = QWidget(objectName="page")
        v = QVBoxLayout(w)
        v.setContentsMargins(30, 26, 30, 24)
        v.setSpacing(12)
        v.addWidget(lab(title, "h1"))
        s = lab(sub, "dim")
        v.addWidget(s)
        return w, v, s

    def card(self, *ws):
        c = QFrame(objectName="card")
        v = QVBoxLayout(c)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(8)
        for w in ws:
            v.addWidget(w) if isinstance(w, QWidget) else v.addLayout(w)
        return c

    def go(self, i):
        self.stack.setCurrentIndex(i)
        self.nav[i].setChecked(True)
        if self.T:
            [lambda: None, lambda: None, self.fill_control, self.fill_names, self.fill_folders, self.fill_ideas, self.fill_apply, self.fill_lists][i]()

    def enable(self, on):
        for b in self.nav[1:6] + self.nav[7:]:
            b.setEnabled(on)

    def save_cfg(self):
        try:
            self.cfg_path.write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def say(self, title, text, details=None):
        m = QMessageBox(QMessageBox.NoIcon, title, f"<b>{title}</b><br><br>{text}", parent=self)
        if details:
            m.setDetailedText("\n".join(details))
        m.exec()

    def ask(self, title, text, yes):
        m = QMessageBox(QMessageBox.NoIcon, title, f"<b>{title}</b><br><br>{text}", parent=self)
        y = m.addButton(yes, QMessageBox.AcceptRole)
        n = m.addButton("Annuler", QMessageBox.RejectRole)
        m.setDefaultButton(n)
        m.setEscapeButton(n)
        m.exec()
        return m.clickedButton() is y

    # ---- écoute (lecteur fourni avec macOS)
    def play(self, t):
        same = t and self.playing == t["path"]
        self.stop_play()
        if not t or same:
            return
        cmd = ["afplay", t["path"]] if sys.platform == "darwin" else ["ffplay", "-nodisp", "-loglevel", "quiet", t["path"]]
        try:
            self.player = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return
        self.playing = t["path"]
        self.now.setText("♪ " + (t.get("name") or fname(t)))
        self.stop_b.show()
        self.timer.start()

    def stop_play(self):
        if self.player and self.player.poll() is None:
            self.player.terminate()
            self.player.wait(2)
        self.player = self.playing = None
        self.timer.stop()
        self.now.setText("")
        self.stop_b.hide()

    def poll_play(self):
        if self.player and self.player.poll() is not None:
            self.stop_play()

    # ---- 1. Ma musique
    def p_home(self):
        w, v, _ = self.page("Ma musique", "Choisis le dossier qui contient tes MP3. L'analyse lit seulement : rien n'est modifié "
                            "avant l'étape « Appliquer ».")
        self.path = QLineEdit(self.cfg.get("root") or self.guess(), placeholderText="Dossier de musique")
        self.path.returnPressed.connect(self.start)
        self.sound = QCheckBox("Analyser aussi le son : BPM, tonalité, vraie qualité, doublons cachés (conseillé)")
        self.sound.setChecked(True)
        self.go_b = btn("Analyser", self.start, "primary")
        self.stop_job = btn("Arrêter", self.cancel)
        self.bar, self.status = QProgressBar(textVisible=False), lab("", "dim")
        for x in (self.stop_job, self.bar):
            x.hide()
        v.addWidget(self.card(row(self.path, btn("Choisir…", self.pick), stretch=self.path), self.sound,
                              row(self.go_b, self.stop_job, None), self.bar, self.status))
        g = QGridLayout()
        g.setSpacing(12)
        self.nums = {}
        for i, (k, t) in enumerate((("n", "morceaux"), ("dup", "doublons à enlever"), ("ren", "noms à nettoyer"),
                                    ("fake", "faux « 320 kb/s »"), ("err", "fichiers illisibles"), ("gain", "Go à récupérer"))):
            self.nums[k] = lab("–", "num")
            g.addWidget(self.card(self.nums[k], lab(t, "dim")), i // 3, i % 3)
        v.addLayout(g)
        self.next_b = btn("Voir les doublons  →", lambda: self.go(1), "primary")
        self.next_b.hide()
        v.addLayout(row(None, self.next_b))
        v.addStretch(1)
        return w

    def guess(self):
        m = Path.home() / "Music"
        for p in (m / "MP3 Macbook", m):
            if p.is_dir():
                return str(p)
        return str(Path.home())

    def pick(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de musique", self.path.text())
        if d:
            self.path.setText(d)

    def run(self, fn, done):
        """Lance un travail long, avec progression."""
        self.job = j = Job(fn, self)

        def tick(i, n, s):
            self.bar.setRange(0, n)
            self.bar.setValue(i)
            self.status.setText(s)
            for b, l in ((self.a_bar, self.a_status), (self.c_bar, self.c_status), (self.l_bar, self.l_status)):
                b.setRange(0, n)
                b.setValue(i)
                l.setText(s)

        def end():
            self.busy(False)
            self.job = None
        j.tick.connect(tick)
        j.done.connect(lambda r: (end(), done(r)))
        j.failed.connect(lambda e: (end(), self.say("Ça n'a pas marché", e)))
        self.busy(True)
        j.start()

    def busy(self, on):
        for x in (self.bar, self.stop_job, self.a_bar, self.a_stop, self.c_bar, self.c_stop, self.l_bar):
            x.setVisible(on)
        for x in (self.go_b, self.c_go, self.c_apply, self.apply_b, self.undo_b, self.next_b, self.path, self.sound):
            x.setEnabled(not on)
        self.enable(not on and bool(self.T))
        if not on:
            self.status.setText("")
            self.a_status.setText("")
            self.c_status.setText("")
            self.l_status.setText("")

    def cancel(self):
        if self.job:
            self.job.stop = True
            self.status.setText("Arrêt…")
            self.a_status.setText("Arrêt…")
            self.c_status.setText("Arrêt…")

    def start(self):
        root = self.path.text().strip()
        if self.job:
            return
        if not os.path.isdir(root):
            return self.say("Dossier introuvable", "Vérifie le chemin, ou utilise « Choisir… ».")
        root = os.path.abspath(root)
        self.stop_play()
        self.cfg["root"] = root
        self.save_cfg()
        self.T, self.groups = [], []
        self.run(analyse_job(root, self.cache, self.sound.isChecked()), lambda r: self.analysed(root, *r))

    def analysed(self, root, T, groups):
        self.root, self.T = root, T
        if not T:
            self.enable(False)
            return self.say("Aucun morceau trouvé", "Ce dossier ne contient pas de MP3, M4A, WAV, AIFF ou FLAC.")
        self.enable(True)
        self.c_set([])
        self.set_groups(groups)
        self.next_b.show()

    # ---- 2. Doublons
    def p_dupes(self):
        w, v, self.d_sub = self.page("Doublons", "")
        self.scope = QComboBox()
        self.scope.addItems(["Dans toute la musique", "Seulement à l'intérieur d'un même dossier"])
        self.scope.activated.connect(self.rescope)
        v.addLayout(row(self.scope, btn("Écouter  ▶", lambda: self.play(self.d_cur()), tip="Barre d'espace"),
                        btn("Garder celui-ci", self.keep_this, tip="Garde le fichier sélectionné à la place du meilleur"), None,
                        btn("Tout cocher", lambda: self.check_all(True)), btn("Tout décocher", lambda: self.check_all(False))))
        self.tree = t = QTreeWidget()
        t.setHeaderLabels(["Morceau", "Décision", "Qualité", "Durée", "Cues", "Dossier"])
        for i, x in enumerate((380, 160, 130, 60, 55, 180)):
            t.setColumnWidth(i, x)
        t.setAlternatingRowColors(True)
        t.itemChanged.connect(self.d_changed)
        t.itemDoubleClicked.connect(lambda it, _: self.play(self.d_cur()))
        QShortcut(QKeySequence(Qt.Key_Space), t, lambda: self.play(self.d_cur()), context=Qt.WidgetShortcut)
        v.addWidget(t, 1)
        self.d_foot = lab("", "dim")
        v.addLayout(row(self.d_foot, btn("Continuer  →", lambda: self.go(2), "primary"), stretch=self.d_foot))
        return w

    def set_groups(self, groups):
        self.groups = groups
        for g in groups:
            g["on"] = g["sure"]
        self.fill_dupes()

    def rescope(self):
        same = self.scope.currentIndex() == 1
        self.run(lambda j: dupes.find(self.T, same), self.set_groups)

    def fill_dupes(self):
        t = self.tree
        t.blockSignals(True)
        t.clear()
        for i, g in enumerate(self.groups):
            b = g["rows"][0]
            top = QTreeWidgetItem([f"{b['new_artist'] or '?'} - {b['new_title']}", g["label"]])
            top.setData(0, Qt.UserRole, (i, None))
            top.setCheckState(0, Qt.Checked if g["on"] else Qt.Unchecked)
            f = top.font(0)
            f.setWeight(QFont.DemiBold)
            top.setFont(0, f)
            top.setForeground(1, QColor("#a4a4b4" if g["sure"] else "#ffae1b"))
            t.addTopLevelItem(top)
            top.setToolTip(0, g["reason"])
            for k, r in enumerate(g["rows"]):
                it = QTreeWidgetItem([fname(r), "", qual(r), ideas.mmss(r["duration"]), str(r["cues"] or ""), r["folder"] or "(racine)"])
                it.setData(0, Qt.UserRole, (i, k))
                it.setToolTip(0, r["path"])
                top.addChild(it)
            self.d_paint(top)
            top.setExpanded(len(self.groups) < 400)
        for i in range(t.topLevelItemCount()):
            t.setFirstColumnSpanned(i, QModelIndex(), False)
        t.blockSignals(False)
        self.update_counts()

    def d_paint(self, top):
        g = self.groups[top.data(0, Qt.UserRole)[0]]
        for k in range(top.childCount()):
            it = top.child(k)
            keep = k == 0 or not g["on"]
            it.setText(1, "Gardé" if keep else "Enlevé")
            it.setForeground(1, QColor("#00e4fe" if keep else "#8a8a9c"))
            it.setForeground(0, QColor("#f5f5fa" if keep else "#8a8a9c"))

    def d_changed(self, it, col):
        i, k = it.data(0, Qt.UserRole)
        if k is None and col == 0:
            self.groups[i]["on"] = it.checkState(0) == Qt.Checked
            self.tree.blockSignals(True)
            self.d_paint(it)
            self.tree.blockSignals(False)
            self.update_counts()

    def d_cur(self):
        it = self.tree.currentItem()
        if not it:
            return None
        i, k = it.data(0, Qt.UserRole)
        return self.groups[i]["rows"][k or 0]

    def keep_this(self):
        it = self.tree.currentItem()
        if not it or it.data(0, Qt.UserRole)[1] is None:
            return self.say("Choisis un fichier", "Clique d'abord sur le fichier que tu veux garder.")
        i, k = it.data(0, Qt.UserRole)
        g = self.groups[i]
        g["rows"].insert(0, g["rows"].pop(k))
        g["on"], g["reason"] = True, "ton choix"
        pos = self.tree.verticalScrollBar().value()
        self.fill_dupes()
        self.tree.verticalScrollBar().setValue(pos)
        self.tree.setCurrentItem(self.tree.topLevelItem(i).child(0))

    def check_all(self, on):
        for g in self.groups:
            g["on"] = on
        self.fill_dupes()

    def winners(self):
        return {r["path"]: g["rows"][0]["path"] for g in self.groups if g["on"] for r in g["rows"][1:]}

    def update_counts(self):
        rem = self.winners()
        size = sum(t["size"] for t in self.T if t["path"] in rem)
        self.d_sub.setText("Aucun doublon ici, ta musique est déjà propre." if not self.groups else
                           "Coche les titres à dédoublonner. Le meilleur son est gardé ; à son égal, celui qui a tes points cue. "
                           "En orange : à écouter avant de cocher.")
        self.d_foot.setText(f"{pl(len(rem), 'fichier')} à enlever, {size / 1e9:.2f} Go récupérés".replace(".", ","))
        ren = sum(1 for t in self.T if names.filename(t) != fname(t))
        for k, x in (("n", len(self.T)), ("dup", len(rem)), ("ren", ren), ("fake", sum(map(dupes.fake, self.T))),
                     ("err", sum(bool(t["error"]) for t in self.T))):
            self.nums[k].setText(f"{x:,}".replace(",", " "))
        self.nums["gain"].setText(f"{size / 1e9:.1f}".replace(".", ","))

    # ---- 3. Noms
    def new_name(self, t):
        return names.filename(t, names.FORMATS[self.fmt.currentText()], self.num.isChecked())

    def p_names(self):
        w, v, _ = self.page("Noms", "Les colonnes bleues se corrigent d'un double-clic. Artiste et titre sont aussi écrits dans les tags, "
                            "parce que c'est eux que Serato affiche.")
        self.fmt = QComboBox()
        self.fmt.addItems(list(names.FORMATS))
        self.num = QCheckBox("Garder le numéro d'ordre (01 - …)")
        self.chg = QCheckBox("Seulement ce qui change")
        self.chg.setChecked(True)
        s = QLineEdit(placeholderText="Rechercher")
        self.nt = Table([("Nom actuel", fname, None), ("Artiste", lambda t: t["new_artist"], "new_artist"),
                         ("Titre", lambda t: t["new_title"], "new_title"), ("Année", lambda t: str(t["year"] or ""), "year"),
                         ("Style", lambda t: classify.style(t) or "", "style"), ("Nouveau nom", self.new_name, None)],
                        [210, 140, 190, 60, 130, 0], self.play)
        self.nt.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.nt.m.edited.connect(self.n_edited)
        s.textChanged.connect(self.nt.search)
        for x in (self.num, self.chg):
            x.toggled.connect(self.fill_names)
        self.fmt.activated.connect(self.fill_names)
        v.addLayout(row(self.fmt, self.num, self.chg, None))
        v.addWidget(s)
        v.addWidget(self.nt, 1)
        self.n_foot = lab("", "dim")
        v.addLayout(row(self.n_foot, btn("Écouter  ▶", lambda: self.play((self.nt.selected() or [None])[0]), tip="Barre d'espace"),
                        btn("Continuer  →", lambda: self.go(4), "primary"), stretch=self.n_foot))
        return w

    def n_edited(self, t, k):
        """Une correction à la main est retenue, elle aussi."""
        f, v = {"new_artist": "artist", "new_title": "title"}.get(k, k), t[k]
        if f == "year":
            t["year"] = v = int(v)
        if f == "style":
            t.pop("style", None)
            v = classify.family(v) or classify.clean_folder(v).replace("/", "-")
        self.set_fix(t, {f: v})
        self.update_counts()

    def redupe(self):
        """Recherche à nouveau les doublons en gardant tes choix."""
        old = {frozenset(r["path"] for r in g["rows"]): g for g in self.groups}

        def done(gs):
            self.set_groups(gs)
            for g in gs:
                o = old.get(frozenset(r["path"] for r in g["rows"]))
                if o:
                    g["on"], g["rows"] = o["on"], o["rows"]
            self.fill_dupes()
        same = self.scope.currentIndex() == 1
        self.run(lambda j: dupes.find(self.T, same), done)

    def kept(self):
        rem = self.winners()
        return [t for t in self.T if t["path"] not in rem]

    def fill_names(self, *_):
        K = self.kept()
        ch = {t["path"] for t in K if self.new_name(t) != fname(t)}
        self.nt.m.set([t for t in K if t["path"] in ch] if self.chg.isChecked() else K)
        self.n_foot.setText(f"{pl(len(ch), 'nom')} à nettoyer sur {pl(len(K), 'morceau', 'morceaux')}")

    # ---- 4. Dossiers
    def p_folders(self):
        w, v, _ = self.page("Dossiers Serato", "Chaque dossier deviendra une crate, chaque sous-dossier une sous-crate.")
        self.scheme = QComboBox()
        for k, n in classify.SCHEMES.items():
            self.scheme.addItem(n, k)
        self.scheme.activated.connect(self.scheme_changed)
        v.addLayout(row(lab("Classer :", "h2", False), self.scheme, None))
        self.ft = QTreeWidget()
        self.ft.setHeaderLabels(["Dossier", "Titres"])
        self.ft.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.ft.header().setStretchLastSection(False)
        self.ft.setColumnWidth(1, 70)
        self.ft.currentItemChanged.connect(lambda *_: self.fill_ftab())
        self.fs = Table([("Artiste", lambda t: t["new_artist"], None), ("Titre", lambda t: t["new_title"], None),
                         ("BPM", lambda t: round(t["bpm"]) if t["bpm"] else "", None), ("Ton.", lambda t: t["camelot"] or "", None),
                         ("Année", lambda t: t["year"] or "", None), ("Style du tag", lambda t: t["genre"], None)],
                        [150, 0, 54, 54, 62, 130], self.play)
        sp = QSplitter()
        sp.addWidget(self.ft)
        sp.addWidget(self.fs)
        sp.setSizes([310, 640])
        v.addWidget(sp, 1)
        self.dest = QComboBox(editable=True)
        self.dest.setMinimumWidth(150)
        self.dest.lineEdit().setPlaceholderText("Nom du dossier, ou Dossier/Sous-dossier")
        v.addLayout(row(lab("Mettre la sélection dans", "", False), self.dest, btn("Déplacer", self.move_sel),
                        btn("Remettre en automatique", self.unmove), stretch=self.dest))
        v.addLayout(row(None, btn("Continuer  →", lambda: self.go(5), "primary")))
        return w

    def scheme_changed(self):
        mine = self.scheme.currentData() == "mine"
        self.num.setChecked(mine)                         # l'ordre de tes playlists est dans les numéros
        if self.scope.currentIndex() != int(mine):
            # un titre présent dans deux de tes playlists doit y rester
            self.scope.setCurrentIndex(int(mine))
            on = {frozenset(r["path"] for r in g["rows"]): g["on"] for g in self.groups}

            def done(gs):
                self.set_groups(gs)
                for g in gs:
                    g["on"] = on.get(frozenset(r["path"] for r in g["rows"]), g["on"])
                self.fill_dupes()
                self.fill_folders()
            return self.run(lambda j: dupes.find(self.T, mine), done)
        self.fill_folders()

    def folder_of(self, t):
        return classify.clean_folder(classify.folder(t, self.scheme.currentData()))

    def fill_folders(self):
        classify.inherit([g for g in self.groups if g["on"]])
        cur = self.ft.currentItem().data(0, Qt.UserRole) if self.ft.currentItem() else None
        self.byf = {}
        for t in self.kept():
            self.byf.setdefault(self.folder_of(t), []).append(t)
        self.ft.blockSignals(True)
        self.ft.clear()
        items, count = {}, Counter()
        for f, ts in self.byf.items():
            ps = f.split("/")
            for i in range(len(ps)):
                count["/".join(ps[:i + 1])] += len(ts)
        for f in sorted(self.byf, key=lambda x: names.plain(x)):
            ps = f.split("/")
            for i in range(len(ps)):
                k = "/".join(ps[:i + 1])
                if k not in items:
                    it = items[k] = QTreeWidgetItem([ps[i] or "(racine)", str(count[k])])
                    it.setData(0, Qt.UserRole, k)
                    up = items.get("/".join(ps[:i])) if i else None
                    up.addChild(it) if up else self.ft.addTopLevelItem(it)
        self.ft.expandAll()
        self.ft.blockSignals(False)
        self.ft.setCurrentItem(items.get(cur) or self.ft.topLevelItem(0))
        t = self.dest.currentText()
        self.dest.clear()
        self.dest.addItems(PRESETS + [f for f in sorted(items) if f and f not in PRESETS])
        self.dest.setCurrentText(t)
        self.fill_ftab()

    def fill_ftab(self):
        it = self.ft.currentItem()
        k = it.data(0, Qt.UserRole) if it else None
        self.fs.m.set([t for f, ts in self.byf.items() if f == k or (k and f.startswith(k + "/")) for t in ts])

    def move_sel(self):
        d, sel = classify.clean_folder(self.dest.currentText()), self.fs.selected()
        if not sel or not d:
            return self.say("Il manque quelque chose", "Sélectionne des morceaux dans la liste, puis choisis ou écris un dossier.")
        for t in sel:
            t["folder_user"] = d
        self.fill_folders()

    def unmove(self):
        for t in self.fs.selected():
            t.pop("folder_user", None)
        self.fill_folders()

    # ---- 5. Idées
    def p_ideas(self):
        w, v, _ = self.page("Idées", "Ce que l'analyse suggère pour améliorer ta bibliothèque, du plus urgent au plus facultatif.")
        self.i_area = QScrollArea(widgetResizable=True)
        v.addWidget(self.i_area, 1)
        v.addLayout(row(None, btn("Continuer  →", lambda: self.go(6), "primary")))
        return w

    def fill_ideas(self):
        inner = QWidget(objectName="page")
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(10)
        L = ideas.build(self.T, set(self.winners()))
        for d in L:
            h = lab(d["title"], "h2")
            c = self.card(row(h, *([lab("À faire en premier", "warn", False)] if d["level"] == "urgent" else []), stretch=h),
                          lab(d["text"], "dim"))
            if d["rows"]:
                c.layout().addLayout(row(btn("Voir les morceaux", lambda d=d: self.show_rows(d)), None))
            v.addWidget(c)
        if not L:
            v.addWidget(lab("Rien à signaler : bibliothèque impeccable.", "h2"))
        v.addStretch(1)
        self.i_area.setWidget(inner)

    def show_rows(self, d):
        q = QDialog(self)
        q.setWindowTitle(d["title"])
        q.resize(940, 560)
        v = QVBoxLayout(q)
        v.setContentsMargins(20, 18, 20, 18)
        v.addWidget(lab(d["title"], "h2"))
        cols = [("Artiste", lambda t: t["new_artist"], None), ("Titre", lambda t: t["new_title"], None), ("Qualité", qual, None),
                ("BPM", lambda t: round(t["bpm"]) if t["bpm"] else "", None), ("Volume", lambda t: t["loud"] if t["loud"] is not None else "", None),
                ("Dossier", lambda t: t["folder"], None), ("Fichier", fname, None)]
        t = Table(cols, [150, 0, 130, 50, 70, 150, 200], self.play)
        t.m.set(d["rows"])
        v.addWidget(t, 1)

        def export():
            p, _ = QFileDialog.getSaveFileName(q, "Enregistrer la liste", str(Path.home() / "Desktop" / (names.safe(d["title"], 60) + ".csv")), "CSV (*.csv)")
            if p:
                try:
                    with open(p, "w", newline="", encoding="utf-8-sig") as f:
                        o = csv.writer(f, delimiter=";")
                        o.writerow([c[0] for c in cols])
                        o.writerows([c[1](x) for c in cols] for x in d["rows"])
                except OSError as e:
                    self.say("Enregistrement impossible", str(e))
        v.addLayout(row(btn("Écouter  ▶", lambda: self.play((t.selected() or [None])[0])), btn("Exporter la liste (Excel, Numbers)", export), None,
                        btn("Fermer", q.accept, "primary")))
        q.exec()

    # ---- 6. Appliquer
    def p_apply(self):
        w, v, _ = self.page("Appliquer", "Dernière vérification avant de ranger.")
        self.sum = lab("", "h2")
        self.m_copy = QRadioButton("Créer une bibliothèque neuve à côté (conseillé)")
        self.m_copy.setChecked(True)
        self.m_in = QRadioButton("Ranger directement mon dossier, doublons à la corbeille")
        self.m_dup = QRadioButton("Mettre seulement les doublons à la corbeille, ne rien ranger")
        self.tagc = QCheckBox("Mettre à jour les tags (artiste, titre, corrections du contrôle ; BPM et tonalité s'ils manquent)")
        self.tagc.setChecked(True)
        self.m3u = QCheckBox("Créer des playlists .m3u8 avec le contenu de mes anciens dossiers")
        self.m3u.setChecked(True)
        self.a_bar, self.a_status = QProgressBar(textVisible=False), lab("", "dim")
        self.a_stop = btn("Arrêter", self.cancel)
        self.apply_b = btn("Ranger ma musique", self.apply, "primary")
        self.undo_b = btn("Annuler le dernier rangement", self.undo)
        for x in (self.a_bar, self.a_stop):
            x.hide()
        for x in (self.m_copy, self.m_in, self.m_dup):
            x.toggled.connect(lambda *_: self.fill_apply())
        v.addWidget(self.card(
            self.sum, self.m_copy,
            lab("Tes fichiers d'origine et Serato ne bougent pas. Tu vérifies, puis tu supprimes l'ancien dossier quand tu veux.", "dim"),
            self.m_in,
            lab("Ferme Serato avant. Les morceaux déjà dans Serato apparaîtront comme manquants, et les crates existantes "
                "seront à refaire. Tes points cue restent dans les fichiers.", "dim"), self.m_dup))
        v.addWidget(self.card(self.tagc, self.m3u))
        v.addLayout(row(self.apply_b, self.a_stop, self.undo_b, None))
        v.addWidget(self.a_bar)
        v.addWidget(self.a_status)
        v.addWidget(self.card(lab("Ensuite, dans Serato", "h2"), lab(
            "1. Ouvre le dossier rangé dans le Finder, à côté de la fenêtre de Serato.<br>"
            "2. Sélectionne les dossiers de style et glisse-les dans une zone vide de la colonne des crates.<br>"
            "3. Lance « Analyze Files » sans platine branchée, pour les formes d'onde.", "dim")))
        v.addStretch(1)
        return w

    def ops(self):
        classify.inherit([g for g in self.groups if g["on"]])
        return plan.build(self.T, set(self.winners()), self.scheme.currentData(), names.FORMATS[self.fmt.currentText()], self.num.isChecked())

    def fill_apply(self):
        self.apply_b.setEnabled(bool(self.T) and not self.job)
        self.apply_b.setText("Mettre les doublons à la corbeille" if self.m_dup.isChecked() else "Ranger ma musique")
        for x in (self.tagc, self.m3u):
            x.setEnabled(not self.m_dup.isChecked())
        if not self.T:
            return self.sum.setText("Commence par analyser un dossier dans « Ma musique ».")
        rem, ops = self.winners(), self.ops()
        self.sum.setText(f"{pl(len(ops), 'morceau', 'morceaux')} dans {pl(len({o['dir'] for o in ops}), 'dossier')}, "
                         f"{pl(len(rem), 'doublon enlevé', 'doublons enlevés')}")

    def apply(self):
        if not self.T or self.job:
            return
        self.stop_play()
        rem, ops = self.winners(), self.ops()
        T = self.T if self.m3u.isChecked() else None
        tags, root = self.tagc.isChecked(), self.root
        prog = lambda j: (lambda i, n: j.tick.emit(i, n, f"Rangement : {i} sur {n}") if i % 5 == 0 or i == n else None)
        if self.m_copy.isChecked():
            up = os.path.dirname(root.rstrip("/")) or root
            if not os.access(up, os.W_OK) or Path(root) == Path.home() / "Music":
                up = root
            dest = plan.free_dest(up)
            if not self.ask("Créer la bibliothèque neuve ?", f"{pl(len(ops), 'morceau', 'morceaux')} copiés dans :<br>{dest}<br><br>"
                            "Les originaux ne sont pas modifiés.", "Créer"):
                return
            return self.run(lambda j: plan.apply_copy(ops, dest, tags, prog(j), lambda: j.stop, T, rem),
                            lambda r: self.applied(r, dest, "Ta bibliothèque est prête", len(ops)))
        if plan.serato_running():
            return self.say("Serato est ouvert", "Ferme Serato, puis relance le rangement.")
        only = self.m_dup.isChecked()
        if only and not rem:
            return self.say("Aucun doublon coché", "Coche des titres dans l'onglet Doublons.")
        txt = f"{pl(len(rem), 'doublon')} à la corbeille." + ("" if only else
              f"<br>{pl(len(ops), 'morceau', 'morceaux')} renommés et rangés dans :<br>{root}<br><br>"
              "Les morceaux déjà dans Serato y seront marqués manquants.")
        if not self.ask("Mettre les doublons à la corbeille ?" if only else "Ranger directement ce dossier ?",
                        txt + "<br><br>Tu pourras tout annuler ici, tant que la corbeille n'est pas vidée.", "Continuer"):
            return
        self.run(lambda j: plan.apply_inplace([] if only else ops, sorted(rem), root, tags, prog(j), lambda: j.stop, None if only else T, rem),
                 lambda r: self.applied(r, root, "Doublons à la corbeille" if only else "Ton dossier est rangé", 0 if only else len(ops), True))

    def applied(self, r, where, title, total, inplace=False):
        n, err = r
        self.refresh_undo()
        txt = f"{pl(n, 'morceau rangé', 'morceaux rangés')}." if total else "C'est fait."
        if total and n < total:
            txt += f" {pl(total - n, 'morceau', 'morceaux')} non traités."
        if err:
            txt += f"<br>{pl(len(err), 'point')} à regarder dans les détails."
        if inplace:                                       # les chemins ont changé : on repart d'une lecture neuve
            self.T, self.groups = [], []
            self.enable(False)
            self.fill_apply()
        self.say(title, txt, err)
        QDesktopServices.openUrl(QUrl.fromLocalFile(where))

    def refresh_undo(self):
        self.undo_b.setVisible(bool(plan.last_journal()))

    def undo(self):
        j0 = plan.last_journal()
        if not j0 or self.job:
            return
        if plan.serato_running():
            return self.say("Serato est ouvert", "Ferme Serato avant d'annuler.")
        if not self.ask("Annuler le dernier rangement ?", "Les fichiers retrouvent leur place, leur nom et leurs tags d'avant. "
                        "Les doublons sortent de la corbeille.", "Tout remettre"):
            return

        def done(r):
            self.refresh_undo()
            self.T, self.groups = [], []
            self.enable(False)
            self.fill_apply()
            self.say("Rangement annulé", f"{pl(r[0], 'fichier remis', 'fichiers remis')} en place."
                     + (f"<br>{pl(len(r[1]), 'fichier')} à regarder dans les détails." if r[1] else ""), r[1])
        self.run(lambda j: plan.undo(j0, lambda i, n: j.tick.emit(i, n, f"Remise en place : {i} sur {n}")), done)

    def closeEvent(self, e):
        self.stop_play()
        if self.job:
            self.job.stop = True
            self.job.wait(60000)
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MixRanger")
    app.setStyle("Fusion")
    for f in (Path(__file__).parent / "fonts").glob("*.otf"):
        QFontDatabase.addApplicationFont(str(f))
    app.setStyleSheet(css())
    w = Win()
    w.show()
    return app.exec()
