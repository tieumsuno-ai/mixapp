"""Petits éléments visuels du lecteur : icônes dessinées, égaliseur animé,
badge « mix en cours »."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QComboBox, QLineEdit, QProgressBar, QSplitter, QSplitterHandle, QWidget

from .theme import c as tc


# ------------------------------------------------------------------ icônes

def _vinyl(p: QPainter, cx, cy, r, color: QColor, angle=0.0):
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(cx, cy), r, r)
    groove = QColor(0, 0, 0, 90)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(groove, max(1.0, r * 0.06)))
    for k in (0.82, 0.66):
        p.drawEllipse(QPointF(cx, cy), r * k, r * k)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 150))
    p.drawEllipse(QPointF(cx, cy), r * 0.36, r * 0.36)
    p.setBrush(color)
    p.drawEllipse(QPointF(cx, cy), r * 0.1, r * 0.1)
    # reflet qui tourne
    p.setPen(QPen(QColor(255, 255, 255, 110), max(1.0, r * 0.08), Qt.SolidLine, Qt.RoundCap))
    rect = QRectF(cx - r * 0.74, cy - r * 0.74, r * 1.48, r * 1.48)
    p.drawArc(rect, int((angle + 30) * 16), int(40 * 16))


def make_icon(kind: str, size: int = 28, color: str = "#ffffff") -> QIcon:
    pm = QPixmap(size * 2, size * 2)          # 2x pour les écrans Retina
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size * 2
    c = QColor(color)
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    if kind == "play":
        path = QPainterPath()
        path.moveTo(s * 0.32, s * 0.2)
        path.lineTo(s * 0.32, s * 0.8)
        path.lineTo(s * 0.82, s * 0.5)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "download":
        p.setPen(QPen(c, s * 0.09, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(s * 0.5, s * 0.14), QPointF(s * 0.5, s * 0.62))
        p.drawPolyline([QPointF(s * 0.3, s * 0.44), QPointF(s * 0.5, s * 0.64), QPointF(s * 0.7, s * 0.44)])
        p.drawPolyline([QPointF(s * 0.16, s * 0.66), QPointF(s * 0.16, s * 0.86),
                        QPointF(s * 0.84, s * 0.86), QPointF(s * 0.84, s * 0.66)])
    elif kind == "check":
        p.setPen(QPen(c, s * 0.12, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline([QPointF(s * 0.2, s * 0.54), QPointF(s * 0.42, s * 0.74), QPointF(s * 0.8, s * 0.28)])
    elif kind == "pause":
        p.drawRoundedRect(QRectF(s * 0.26, s * 0.2, s * 0.17, s * 0.6), s * 0.04, s * 0.04)
        p.drawRoundedRect(QRectF(s * 0.57, s * 0.2, s * 0.17, s * 0.6), s * 0.04, s * 0.04)
    elif kind == "next":
        for x0 in (0.14, 0.42):
            path = QPainterPath()
            path.moveTo(s * x0, s * 0.24)
            path.lineTo(s * x0, s * 0.76)
            path.lineTo(s * (x0 + 0.3), s * 0.5)
            path.closeSubpath()
            p.drawPath(path)
        p.drawRect(QRectF(s * 0.74, s * 0.24, s * 0.09, s * 0.52))
    elif kind == "turntable":
        _vinyl(p, s * 0.42, s * 0.5, s * 0.36, c)
        # flèche qui descend : le disque ralentit
        pen = QPen(c, s * 0.07, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(s * 0.84, s * 0.16), QPointF(s * 0.84, s * 0.8))
        p.drawLine(QPointF(s * 0.84, s * 0.8), QPointF(s * 0.74, s * 0.68))
        p.drawLine(QPointF(s * 0.84, s * 0.8), QPointF(s * 0.94, s * 0.68))
    elif kind == "pullup":
        _vinyl(p, s * 0.5, s * 0.5, s * 0.3, c)
        pen = QPen(c, s * 0.07, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        rect = QRectF(s * 0.08, s * 0.08, s * 0.84, s * 0.84)
        p.drawArc(rect, 30 * 16, 250 * 16)            # flèche qui tourne à l'envers
        tip = QPointF(s * 0.5 + s * 0.42 * math.cos(math.radians(30)),
                      s * 0.5 - s * 0.42 * math.sin(math.radians(30)))
        p.drawLine(tip, tip + QPointF(-s * 0.02, -s * 0.16))
        p.drawLine(tip, tip + QPointF(-s * 0.15, s * 0.03))
    elif kind == "fullscreen":
        pen = QPen(c, s * 0.08, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        a, b = s * 0.18, s * 0.82
        k = s * 0.22
        for (x, y, dx, dy) in ((a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1), (b, b, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + dx * k, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * k))
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


# ------------------------------------------------------------------ égaliseur

class Equalizer(QWidget):
    """Barres qui dansent avec la musique. Se redessine seulement si une barre bouge."""

    BANDS = 16

    def __init__(self, engine_getter, parent=None):
        super().__init__(parent)
        self._get = engine_getter
        self.setMinimumSize(80, 38)
        self.setMaximumWidth(260)
        self.levels = np.zeros(self.BANDS)
        self._drawn = None
        edges = np.geomspace(40, 14000, self.BANDS + 1)
        freqs = np.fft.rfftfreq(2048, 1 / 44100)
        self._bins = [(np.searchsorted(freqs, lo), max(np.searchsorted(freqs, hi),
                                                       np.searchsorted(freqs, lo) + 1))
                      for lo, hi in zip(edges[:-1], edges[1:])]
        self._win = np.hanning(2048)
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def _tick(self):
        if not self.isVisible():
            return
        eng = self._get()
        target = np.zeros(self.BANDS)
        if eng is not None and not eng.paused:
            blk = eng.last_block
            if len(blk) >= 256:
                x = blk.mean(1)
                x = np.pad(x, (0, max(0, 2048 - len(x))))[:2048] * self._win
                mag = np.abs(np.fft.rfft(x))
                for i, (a, b) in enumerate(self._bins):
                    db = 20 * np.log10(mag[a:b].mean() + 1e-9)
                    target[i] = np.clip((db + 10) / 50, 0, 1)
        # monte vite, redescend doucement
        self.levels = np.where(target > self.levels, target, self.levels * 0.80)
        h = (np.maximum(self.levels, 0.08) * self.height()).astype(int)
        if self._drawn is None or not np.array_equal(h, self._drawn):
            self._drawn = h
            self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        bw = min(13.0, w / self.BANDS)
        x0 = (w - bw * self.BANDS) / 2
        g = QLinearGradient(0, h, 0, 0)
        g.setColorAt(0, QColor(tc("#00e3fd")))
        g.setColorAt(1, QColor(tc("#c6ff1c")))
        for i, lv in enumerate(self.levels):
            bh = max(3, int(max(lv, 0.08) * h))
            p.fillRect(QRectF(x0 + i * bw, h - bh, bw * 0.62, bh), g)
        p.end()


# ------------------------------------------------------------------ mix en cours

class MixBadge(QWidget):
    """Prend la place de l'égaliseur pendant une transition : ce que fait l'appli
    et un curseur qui va du morceau A au morceau B. Rien ne clignote."""

    KINDS = {"beatmatch": "MIX EN COURS", "echo": "SORTIE EN ÉCHO", "fade": "FONDU ENCHAÎNÉ",
             "filtre": "FILTRE + ÉCHO", "pullup": "PULL-UP",
             "stop": "ARRÊT", "pause": "PAUSE"}
    active_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(80, 38)
        self.setMaximumWidth(260)
        self.kind = None
        self.progress = 0.0
        self.text = ""

    def set_state(self, kind, progress=0.0, text=""):
        was = self.kind is not None
        if (kind, round(float(progress), 3), text) == (self.kind, round(self.progress, 3), self.text):
            return
        self.kind, self.progress, self.text = kind, float(progress), text
        if was != (kind is not None):
            self.active_changed.emit(kind is not None)
        self.setToolTip(text)
        self.update()

    def paintEvent(self, _e):
        if self.kind is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        f = QFont("Inter")
        f.setPixelSize(12)
        f.setWeight(QFont.ExtraBold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.2)
        p.setFont(f)
        p.setPen(QColor(tc("#ff2bd7")))
        p.drawText(QRectF(0, 0, w, 18), Qt.AlignCenter,
                   p.fontMetrics().elidedText(self.KINDS.get(self.kind, ""), Qt.ElideRight, w))
        p.setPen(QColor(tc("#00e4fe")))
        p.drawText(QRectF(0, 20, 14, 18), Qt.AlignCenter, "A")
        p.setPen(QColor(tc("#c6ff1b")))
        p.drawText(QRectF(w - 14, 20, 14, 18), Qt.AlignCenter, "B")
        x0, x1, y = 22.0, w - 22.0, 29.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tc("#3a3a48")))
        p.drawRoundedRect(QRectF(x0, y - 3, x1 - x0, 6), 3, 3)
        k = self.progress if self.kind in ("beatmatch", "echo", "fade", "filtre", "pullup") else 0.0
        p.setBrush(QColor(tc("#f5f5fa")))
        p.drawRoundedRect(QRectF(x0 + (x1 - x0) * min(max(k, 0.0), 1.0) - 4, y - 9, 8, 18), 3, 3)
        p.end()


# ------------------------------------------------------------------ barre de lecture

class SeekBar(QProgressBar):
    """Barre de progression cliquable / glissable pour avancer ou reculer."""

    seek = Signal(float)          # fraction 0..1, émise au relâchement
    dragging_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTextVisible(False)
        self.setRange(0, 1000)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.dragging = False
        self.seekable = True
        self.zone = None            # (début, fin) en fraction : passage « temps forts »

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self.zone:
            a, b = self.zone
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            col = QColor(tc("#ff2bd7"))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            w, h = self.width(), self.height()
            p.drawRoundedRect(QRectF(a * w, h - 3, max(2.0, (b - a) * w), 3), 1.5, 1.5)
            p.end()

    def _frac(self, ev):
        return min(max(ev.position().x() / max(1, self.width()), 0.0), 1.0)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.seekable:
            self.dragging = True
            self.dragging_changed.emit(True)
            self.setValue(int(1000 * self._frac(ev)))

    def mouseMoveEvent(self, ev):
        if self.dragging:
            self.setValue(int(1000 * self._frac(ev)))

    def mouseReleaseEvent(self, ev):
        if self.dragging:
            self.dragging = False
            self.dragging_changed.emit(False)
            self.seek.emit(self._frac(ev))


# ------------------------------------------------------------------ thème

class ThemeSwitch(QWidget):
    """Petit interrupteur discret : lune (sombre) / soleil (clair)."""

    toggled = Signal(bool)          # True = clair

    def __init__(self, light=False, parent=None):
        super().__init__(parent)
        self.setFixedSize(46, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.light = bool(light)
        self._pos = 1.0 if self.light else 0.0
        self._anim = QTimer(self, interval=16)
        self._anim.timeout.connect(self._step)

    def setLight(self, on: bool):
        on = bool(on)
        if on == self.light:
            return
        self.light = on
        self._anim.start()
        self.toggled.emit(on)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.setLight(not self.light)

    def _step(self):
        target = 1.0 if self.light else 0.0
        self._pos += (target - self._pos) * 0.35
        if abs(target - self._pos) < 0.02:
            self._pos = target
            self._anim.stop()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        k = self._pos
        track = QColor("#171722") if k < 0.5 else QColor("#ffffff")
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), h / 2, h / 2)
        r = h / 2 - 3
        cx = 3 + r + k * (w - 6 - 2 * r)
        cy = h / 2
        if k >= 0.5:                                    # soleil
            sun = QColor("#f0a43a")
            p.setBrush(sun)
            p.drawEllipse(QPointF(cx, cy), r * 0.5, r * 0.5)
            p.setPen(QPen(sun, 1.4, Qt.SolidLine, Qt.RoundCap))
            for i in range(8):
                a = i * math.pi / 4
                p.drawLine(QPointF(cx + math.cos(a) * r * 0.72, cy + math.sin(a) * r * 0.72),
                           QPointF(cx + math.cos(a) * r * 0.98, cy + math.sin(a) * r * 0.98))
        else:                                           # lune
            path = QPainterPath()
            path.addEllipse(QPointF(cx, cy), r * 0.8, r * 0.8)
            cut = QPainterPath()
            cut.addEllipse(QPointF(cx + r * 0.42, cy - r * 0.3), r * 0.7, r * 0.7)
            p.setBrush(QColor("#c9c9d6"))
            p.drawPath(path.subtracted(cut))
        p.end()


class FindEdit(QLineEdit):
    """Champ de recherche qui garde pour lui Entrée et Échap (ailleurs dans la
    fenêtre, ces touches sont des raccourcis)."""

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and (
                e.key() in (Qt.Key_Return, Qt.Key_Enter) or (e.key() == Qt.Key_Escape and self.text())):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.text():
            self.clear()
            return
        super().keyPressEvent(e)


class LineSplitter(QSplitter):
    """Séparateur entre deux colonnes : un trait fin, au milieu de la zone à glisser."""

    def createHandle(self):
        return _LineHandle(self.orientation(), self)


class _LineHandle(QSplitterHandle):
    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.width() // 2, 6, 1, self.height() - 10, QColor(tc("#2b2b3a")))
        p.end()


class Choice(QComboBox):
    """Liste déroulante plate avec une flèche dessinée (celle du système
    disparaît dès qu'on change les couleurs)."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(tc("#8a8a9c")), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 14.0, self.height() / 2 - 2
        p.drawPolyline([QPointF(x - 4, y), QPointF(x, y + 4), QPointF(x + 4, y)])
        p.end()
