"""Vue « Platines » : deux grandes pochettes d'où sort un vinyle qui tourne, les
formes d'onde qui défilent, le crossfader et les pads de transition. Une couleur
par platine (A cyan, B vert citron). Rien ne clignote.

Pensée pour rester légère :
- tout ce qui est lourd est calculé une seule fois par morceau, hors du fil de
  l'interface (forme d'onde → image, couleur dominante de la pochette) ;
- à chaque image on ne fait que recopier des morceaux d'images déjà prêtes et
  tracer quelques traits (repère des platines, curseurs, vumètre) ;
- une seule horloge, 30 images/s au plus, qui ralentit d'elle-même si le
  dessin devient lent, et s'arrête quand la vue est cachée ou en pause.
"""

from __future__ import annotations

import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QConicalGradient, QFont, QImage, QPainter, QPainterPath, QPen,
                           QPixmap, QRegion)
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from . import neon
from .theme import c as tc
from .theme import css as theme_css
from .widgets import Choice

SR = 44100
STRIP_W = 50              # largeur d'une forme d'onde (px)
PX_PER_S = 60.0           # vitesse de défilement
RPM = 100.0 / 3.0         # 33 tours ⅓

MODES = {"fluides": 33, "légères": 66, "aucune": 500}   # intervalle de l'horloge (ms)


# ------------------------------------------------------------------ calculs (hors interface)

def build_strip(audio: np.ndarray, vocal=None) -> tuple[QImage, float]:
    """Forme d'onde verticale en fines barres (blanc transparent, teintée ensuite
    à la couleur de la platine) ; le temps monte vers le haut. Calculée une fois
    par morceau, hors du fil de l'interface."""
    dur = len(audio) / SR
    pxs = min(PX_PER_S, 30000.0 / max(dur, 1.0))
    mono = np.asarray(audio.mean(1) if audio.ndim == 2 else audio, np.float32)
    step = 4                                                # une barre tous les 4 px
    hop = max(1, int(SR / pxs))
    n = len(mono) // hop // step
    if n < 1:
        return QImage(STRIP_W, step, QImage.Format_RGBA8888), pxs
    e = np.sqrt(np.mean(np.square(mono[:n * step * hop].reshape(n, step * hop)), 1))
    ref = max(1e-6, float(np.percentile(e, 99)))
    # contraste local : les coups de grosse caisse ressortent même si le morceau est très compressé
    win = 25
    pad = np.pad(e, win // 2, mode="edge")
    low = np.lib.stride_tricks.sliding_window_view(pad, win).min(1)[:n]
    shape = np.clip(0.35 * e / ref + 0.75 * (e - low) / ref * 1.6, 0.04, 1.0)
    half = shape * (STRIP_W / 2 - 1)
    col = np.abs(np.arange(STRIP_W) - (STRIP_W - 1) / 2)
    a = np.clip(half[:, None] + 0.5 - col[None, :], 0, 1)
    rows = np.repeat(a, step, 0)
    rows[3::step] = 0                                       # l'espace entre deux barres
    img = np.full((n * step, STRIP_W, 4), 255, np.uint8)
    img[..., 3] = (rows * 255).astype(np.uint8)
    img = np.ascontiguousarray(img[::-1])                   # le temps monte
    return QImage(img.data, STRIP_W, n * step, STRIP_W * 4, QImage.Format_RGBA8888).copy(), pxs


# ------------------------------------------------------------------ éléments dessinés

BG, PANEL = "#07070b", "#0f0f16"
DECK = (neon.CYAN, neon.LIME)          # une couleur par platine


class _Opaque:
    """Ces éléments peignent eux-mêmes tout leur fond : on le dit à Qt (la feuille
    de style « transparente » de la vue retire ce réglage) pour qu'il ne
    redessine pas le décor derrière à chaque image."""

    def event(self, ev):
        r = QWidget.event(self, ev)
        if ev.type() in (QEvent.Polish, QEvent.StyleChange, QEvent.Show):
            self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        return r


class WaveStrip(_Opaque, QWidget):
    """Les deux formes d'onde côte à côte, calées sur le même trait de lecture ;
    la partie déjà jouée est assombrie."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(2 * STRIP_W + 10)
        self.decks = [None, None]     # (pixmap, pxs, track, pos, assombrie) par côté
        self.label = ""
        self.cost = 0.0

    def paintEvent(self, _e):
        t0 = time.perf_counter()
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(tc(BG)))
        y0 = int(h * 0.62)                                    # trait de lecture
        for side, d in enumerate(self.decks):
            if d is None:
                continue
            pm, pxs, tr, pos, dim = d
            x = side * (STRIP_W + 10)
            if pm is not None:
                row = pm.height() - 1 - (pos * pxs + y0)
                src = QRectF(0, row, STRIP_W, h)
                tgt = QRectF(x, 0, STRIP_W, h)
                if row < 0:
                    tgt.setTop(-row)
                    src.setTop(0)
                p.setOpacity(0.45 if dim else 1.0)
                p.drawPixmap(tgt, pm, src)
                p.setOpacity(1.0)
        done = QColor(tc(BG))
        done.setAlpha(185)
        p.fillRect(QRectF(0, y0, w, h - y0), done)           # déjà joué
        p.fillRect(QRectF(0, y0 - 1, w, 3), QColor(tc(neon.TEXT)))
        p.end()
        self.cost = time.perf_counter() - t0


class XFader(_Opaque, QWidget):
    """Crossfader : un rail, un curseur ; au-dessus, deux fines jauges de niveau."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.x = 0.0
        self.levels = (-60.0, -60.0)
        self.cost = 0.0

    def paintEvent(self, _e):
        t0 = time.perf_counter()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(tc(PANEL)))
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        x0, x1, y = 36.0, w - 36.0, h - 20.0
        p.setFont(neon.font(21, QFont.ExtraBold))
        for i, (letter, x) in enumerate((("A", 0), ("B", w - 24))):
            p.setPen(QColor(tc(DECK[i])))
            p.drawText(QRectF(x, y - 16, 24, 32), Qt.AlignCenter, letter)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tc("#3a3a48")))
        p.drawRoundedRect(QRectF(x0, y - 4, x1 - x0, 8), 4, 4)
        kx = x0 + 9 + self.x * (x1 - x0 - 18)
        p.setBrush(QColor(tc(neon.TEXT)))
        p.drawRoundedRect(QRectF(kx - 9, y - 17, 18, 34), 6, 6)
        for i, lv in enumerate(self.levels):                   # niveaux gauche / droite
            v = float(np.clip((lv + 40) / 40, 0, 1))
            yy = y - 38 + i * 7
            p.fillRect(QRectF(x0, yy, x1 - x0, 3), QColor(tc("#26263a")))
            p.fillRect(QRectF(x0, yy, (x1 - x0) * v, 3), QColor(tc(neon.MUTED)))
        p.end()
        self.cost = time.perf_counter() - t0


class Jog(_Opaque, QWidget):
    """Vinyle à moitié sorti de sa pochette : le disque est une image fixe
    préparée une fois, seuls le rond central et le repère blanc tournent."""

    def __init__(self, parent=None, side=0):
        super().__init__(parent)
        self.side = side                    # 0 : sort à gauche de la pochette, 1 : à droite
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.angle = 0.0
        self.lit = 0.0                      # 0 = en attente (sombre), 1 = c'est lui qu'on entend
        self._cover = None
        self._cover_key = None
        self._base = None
        self._base_key = None
        self._frames = None
        self._frames_key = None
        self.spin = True
        self.cost = 0.0

    def set_cover(self, key, pm: QPixmap | None):
        if key != self._cover_key:
            self._cover_key, self._cover = key, pm
            self._frames_key = None
            self.update()

    def restyle(self):
        self._base = None
        self.update()

    def _center(self):
        return QPointF(self.width() if self.side == 0 else 0, self.height() / 2), self.height() / 2 - 2

    def _make_base(self):
        dpr = self.devicePixelRatioF()
        img = QPixmap(int(self.width() * dpr), int(self.height() * dpr))
        img.setDevicePixelRatio(dpr)
        img.fill(QColor(tc(BG)))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        o, c = self._center()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#101018"))
        p.drawEllipse(o, c, c)
        p.setBrush(Qt.NoBrush)
        k = 0.40
        while k < 0.96:                                     # sillons
            p.setPen(QPen(QColor("#1d1d29"), 1))
            p.drawEllipse(o, c * k, c * k)
            k += 0.022
        for a0 in (20, 200):                                # reflets (fixes, comme sur un vrai disque)
            g = QConicalGradient(o, a0)
            for pos, al in ((0.0, 0), (0.05, 34), (0.10, 0), (1.0, 0)):
                g.setColorAt(pos, QColor(255, 255, 255, al))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(o, c * 0.97, c * 0.97)
        ring = QColor(tc(DECK[self.side]))
        ring.setAlphaF(0.35 + 0.65 * self.lit)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ring, 3))
        p.drawEllipse(o, c - 1, c - 1)
        p.end()
        return img

    def _make_frames(self):
        """Rond central (la pochette) : 72 positions tournées, préparées une fois."""
        dpr = self.devicePixelRatioF()
        _o, c = self._center()
        dl = int(2 * c * 0.35 * dpr) + 2
        lab = QPixmap(dl, dl)
        lab.fill(Qt.transparent)
        q = QPainter(lab)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addEllipse(QPointF(dl / 2, dl / 2), dl / 2 - 1, dl / 2 - 1)
        q.setClipPath(path)
        if self._cover is not None and not self._cover.isNull():
            q.drawPixmap(QRectF(0, 0, dl, dl), self._cover, QRectF(self._cover.rect()))
        else:
            q.fillRect(0, 0, dl, dl, QColor("#26263a"))
        q.setClipping(False)
        q.setPen(Qt.NoPen)
        q.setBrush(QColor("#07070b"))
        q.drawEllipse(QPointF(dl / 2, dl / 2), dl * 0.06, dl * 0.06)
        q.end()
        frames = []
        for k in range(72):
            fr = QPixmap(dl, dl)
            fr.fill(Qt.transparent)
            q = QPainter(fr)
            q.setRenderHint(QPainter.SmoothPixmapTransform)
            q.translate(dl / 2, dl / 2)
            q.rotate(k * 5)
            q.translate(-dl / 2, -dl / 2)
            q.drawPixmap(0, 0, lab)
            q.end()
            fr.setDevicePixelRatio(dpr)
            frames.append(fr)
        return frames

    def _marker(self, angle):
        o, c = self._center()
        a = math.radians(angle - 90)
        u = QPointF(math.cos(a), math.sin(a))
        return o + u * (c * 0.80), o + u * (c * 0.92)

    def _marker_rect(self, angle):
        a, b = self._marker(angle)
        return QRectF(QPointF(min(a.x(), b.x()) - 3, min(a.y(), b.y()) - 3),
                      QPointF(max(a.x(), b.x()) + 3, max(a.y(), b.y()) + 3)).toAlignedRect()

    def refresh(self, angle, lit):
        """Ne redessine que ce qui bouge : le rond central et le repère blanc
        (le disque autour est fixe). Rien du tout si l'image n'a pas changé."""
        lit = round(lit * 8) / 8
        old, self.angle = self.angle, angle
        if lit != self.lit or self._base is None:
            self.lit = lit
            self._base = None
            self.update()
            return
        same_frame = int(old / 5) % 72 == int(angle / 5) % 72 or not self.spin
        if same_frame and abs(old - angle) < 0.5:
            return
        o, c = self._center()
        r = c * 0.35 + 3
        reg = QRegion(QRectF(o.x() - r, o.y() - r, 2 * r, 2 * r).toAlignedRect())
        self.update(reg.united(self._marker_rect(old)).united(self._marker_rect(angle)))

    def paintEvent(self, _e):
        t0 = time.perf_counter()
        key = (self.width(), self.height(), self.devicePixelRatioF())
        if self._base is None or self._base_key != key:
            self._base, self._base_key = self._make_base(), key
        if self._frames_key != (key, self._cover_key):
            self._frames, self._frames_key = self._make_frames(), (key, self._cover_key)
        p = QPainter(self)
        p.drawPixmap(0, 0, self._base)
        o, _c = self._center()
        fr = self._frames[int(self.angle / 5) % 72 if self.spin else 0]
        fw = fr.width() / fr.devicePixelRatio()
        p.setOpacity(0.45 + 0.55 * self.lit)
        p.drawPixmap(QPointF(o.x() - fw / 2, o.y() - fw / 2), fr)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 190), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(*self._marker(self.angle))
        p.end()
        self.cost = time.perf_counter() - t0


# ------------------------------------------------------------------ la vue

_PAD_CSS = """
QWidget#deckview QPushButton { background: #171722; border: none; border-radius: 14px; padding: 0 16px;
              font-size: 15px; font-weight: 700; color: #f5f5fa; }
QWidget#deckview QPushButton:hover { background: #20202e; }
QWidget#deckview QPushButton:checked { background: #00e5ff; color: #001014; font-weight: 800; }
"""


def _split_title(title: str):
    """« Danza Kuduro (Edit Mix) » → (« Danza Kuduro », « Edit Mix »)."""
    t = re.sub(r"\s*\[[^\]]*\]", "", title or "").strip()
    vers = re.findall(r"\(([^)]*)\)", t)
    base = re.sub(r"\s*\([^)]*\)", "", t).strip() or t
    v = vers[-1] if vers else ""
    v = re.sub(r"\s*by fuvi clan", "", v, flags=re.I).strip()
    return base, v


class DeckView(QWidget):
    style_chosen = Signal(str)        # pad de transition (auto, cale, echo…)
    action = Signal(str)
    mode_changed = Signal(str)

    def __init__(self, cover_for, vocal_for, mode="fluides", parent=None):
        super().__init__(parent)
        self.cover_for = cover_for        # fonction(track) → QPixmap haute définition | None
        self.vocal_for = vocal_for
        self.engine = None
        self.mode = mode if mode in MODES else "fluides"
        self.auto_light = False
        self._strips: dict[int, tuple] = {}
        self._pool = ThreadPoolExecutor(1)
        self._asked: set[int] = set()
        self._sides: dict[int, int] = {}
        self._bg = None
        self._bg_key = None
        self._show = [None, None]
        self._wts = [1.0, 0.0]
        self._costs: list[float] = []
        self._frame = 0
        self._prog = None
        self.setObjectName("deckview")
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self._css = "QWidget#deckview, QWidget#deckview QWidget { background: transparent; }" + _PAD_CSS
        self.setStyleSheet(theme_css(self._css))
        self._build()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

    # ------------------------------------------------------------ construction

    def _build(self):
        self.wave = WaveStrip(self)
        self.xf = XFader(self)
        self.jogs = [Jog(self, 0), Jog(self, 1)]
        if os.environ.get("MIXAPP_NATIVE_ANIM") == "1":           # essai : vues natives séparées
            for wd in (self.wave, self.xf, *self.jogs):
                wd.setAttribute(Qt.WA_NativeWindow)
        self.pad_label = QLabel("PROCHAINE TRANSITION", self)
        self.pad_label.setFont(neon.font(11, QFont.Bold, 2.0))
        self.style_pads = {}
        tips = {"auto": "L'appli choisit la meilleure transition (réglage normal)",
                "cale": "Tempo et clé calés : la transition longue de DJ",
                "echo": "Le morceau part dans un écho sur le temps",
                "filtre": "Filtre qui balaie + écho",
                "pullup": "Le disque est tiré en arrière, l'autre démarre",
                "fondu": "Fondu enchaîné sur le temps"}
        for k, label in [("auto", "Auto"), ("cale", "Mix calé"), ("echo", "Écho"),
                         ("filtre", "Filtre"), ("pullup", "Pull-up"), ("fondu", "Fondu")]:
            b = QPushButton(label, self)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tips[k] + ("" if k == "auto" else
                                    "\nVaut pour le prochain enchaînement seulement, puis retour en Auto"))
            b.clicked.connect(lambda _=False, k=k: self._on_style(k))
            self.style_pads[k] = b
        self.style_pads["auto"].setChecked(True)
        self.action_pads = {}
        self.next_label = QLabel("", self)
        self.drawer_btn = QPushButton("À suivre", self)
        self.drawer_btn.setCheckable(True)
        self.drawer_btn.setChecked(True)
        self.drawer_btn.setCursor(Qt.PointingHandCursor)
        self.drawer_btn.setToolTip("Afficher / cacher le volet « À suivre » à droite")
        self.mode_box = Choice(self)
        self.mode_box.addItems(["Défilement fluide", "Défilement léger", "Sans animation"])
        self.mode_box.setCurrentIndex(list(MODES).index(self.mode))
        self.mode_box.setToolTip("Fluide : 30 images/s · Léger : 15 images/s (vieux ordinateurs)\n"
                                 "Sans animation : affichage mis à jour 2 fois par seconde.")
        self.mode_box.currentIndexChanged.connect(self._on_mode)

    # ------------------------------------------------------------ mise en page (s'adapte à la taille)

    def _geom(self):
        """Pochettes, textes, console : tout se déduit de la taille de la vue."""
        W, H = self.width(), self.height()
        ch = int(np.clip(H * 0.19, 112, 150))                 # console du bas (pads, crossfader)
        ww = self.wave.width()
        gap = 18
        colw = (W - ww - 2 * gap) // 2
        ts = int(np.clip(min(H * 0.062, colw * 0.10), 26, 46))  # taille des titres
        text = int(ts * 1.25) + 26 + 40                        # titre, artiste, étiquettes
        top = 34
        cs = int(max(90, min((colw - 8) / 1.47, H - ch - 16 - top - 12 - text)))
        free = max(0, H - ch - 16 - top - cs - 12 - text)      # espace en trop : réparti
        top += min(40, free // 3)
        return {"ch": ch, "ts": ts, "cs": cs, "top": top, "colw": colw, "gap": gap,
                "cols": (0, W - colw), "console": QRect(0, H - ch, W, ch)}

    def _cover_rect(self, i, g=None):
        """Pochettes contre les formes d'onde, vinyles vers l'extérieur."""
        g = g or self._geom()
        cs = g["cs"]
        x = g["colw"] - cs if i == 0 else g["cols"][1]
        return QRect(x, g["top"], cs, cs)

    def _text_x(self, i, g):
        return max(0, self._cover_rect(0, g).left() - int(g["cs"] * 0.45) - 4) if i == 0 else g["cols"][1]

    def resizeEvent(self, e):
        g = self._geom()
        cs = g["cs"]
        d = int(cs * 0.92)
        for i, j in enumerate(self.jogs):
            r = self._cover_rect(i, g)
            y = r.top() + (cs - d) // 2
            j.setGeometry(r.left() - d // 2 if i == 0 else r.right() + 1, y, d // 2, d)
        c = g["console"]
        self.wave.setGeometry(g["colw"] + g["gap"], max(0, g["top"] - 26), self.wave.width(),
                              c.top() - 14 - max(0, g["top"] - 26))
        # console : pads à gauche, crossfader à droite
        ph = int(np.clip(g["ch"] * 0.40, 44, 58))
        x0, W = 22, c.width() - 44
        widths = [b.sizeHint().width() for b in self.style_pads.values()]
        room = W - (30 + 190 if W > 640 else 0)
        total = sum(widths) + 8 * (len(widths) - 1)
        if total > room:                                       # fenêtre étroite : pads resserrés
            k = (room - 8 * (len(widths) - 1)) / max(1, sum(widths))
            widths = [int(wd * k) for wd in widths]
            total = sum(widths) + 8 * (len(widths) - 1)
        block = 16 + 12 + ph
        y = c.top() + (c.height() - block) // 2
        self.pad_label.adjustSize()
        self.pad_label.move(x0, y)
        self.next_label.setGeometry(x0 + self.pad_label.width() + 12, y - 3,
                                    max(40, c.width() - 44 - self.pad_label.width() - 12), 20)
        x = x0
        for b, wd in zip(self.style_pads.values(), widths):
            b.setGeometry(x, y + 28, wd, ph)
            x += wd + 8
        self.xf.setVisible(W > 640)
        self.xf.setGeometry(x0 + total + 30, y + 28 + ph - 48, W - total - 30, 48)
        self._bg = None
        super().resizeEvent(e)

    # ------------------------------------------------------------ réglages

    def _on_mode(self, i):
        self.mode = list(MODES)[i]
        self.auto_light = False
        self._costs.clear()
        self.mode_changed.emit(self.mode)
        self._start_timer()

    def _on_style(self, k):
        for kk, b in self.style_pads.items():
            b.setChecked(kk == k)
        self.style_chosen.emit(k)

    def set_style_state(self, style: str | None):
        k = style or "auto"
        for kk, b in self.style_pads.items():
            if b.isChecked() != (kk == k):
                b.setChecked(kk == k)

    def restyle(self):
        """Thème clair / sombre changé."""
        self.setStyleSheet(theme_css(self._css))
        self._label_css = None
        self._bg_key = self._bg = None
        for j in self.jogs:
            j.restyle()
        for k, st in list(self._strips.items()):
            self._strips[k] = (st[0], st[1], st[2], None)       # à reteinter
        for wd in (self, self.wave, self.xf):
            wd.update()
        self.tick()

    def set_toggles(self, hl: bool, dj: bool):
        pass

    # ------------------------------------------------------------ horloge

    def _interval(self):
        if self.mode == "fluides" and self.auto_light:
            return MODES["légères"]
        return MODES[self.mode]

    def _start_timer(self):
        if self.isVisible() and self.engine is not None:
            self.timer.start(self._interval())

    def showEvent(self, e):
        super().showEvent(e)
        self._start_timer()
        self.tick()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def shutdown(self):
        """Fermeture de l'appli : on attend la fin des calculs en cours (forme
        d'onde) avant que Qt ne s'arrête, sinon l'appli peut planter en quittant."""
        self.timer.stop()
        try:
            self._pool.shutdown(wait=True, cancel_futures=True)
        except TypeError:                                   # Python < 3.9
            self._pool.shutdown(wait=True)

    def set_engine(self, eng):
        self.engine = eng
        self._sides.clear()
        if eng is None:
            self.timer.stop()
            self._show = [None, None]
            self.wave.decks = [None, None]
            self._bg = self._bg_key = self._prog = None
            for wd in (*self.jogs, self.wave):
                wd.hide()
            self.update()
        else:
            self._start_timer()

    # ------------------------------------------------------------ données lourdes (une fois)

    def _strip(self, tr, side):
        """Forme d'onde du morceau, teintée à la couleur de sa platine."""
        if tr is None:
            return None
        s = self._strips.get(tr.id)
        if s is not None:
            pm, pxs, img, col = s
            want = tc(DECK[side])
            if col != want:
                if pm is None:
                    pm = QPixmap.fromImage(img)
                p = QPainter(pm)
                p.setCompositionMode(QPainter.CompositionMode_SourceIn)
                p.fillRect(pm.rect(), QColor(want))
                p.end()
                s = self._strips[tr.id] = (pm, pxs, None, want)
            return s
        if tr.id not in self._asked:
            self._asked.add(tr.id)

            def work(t=tr):
                try:
                    img, pxs = build_strip(t.audio)
                except Exception:
                    return
                self._strips[t.id] = (None, pxs, img, None)
                while len(self._strips) > 6:                    # mémoire : les derniers morceaux seulement
                    old = next(iter(self._strips))
                    self._strips.pop(old, None)
                    self._asked.discard(old)
            self._pool.submit(work)
        return None

    def _ck(self, tr):
        pm = self.cover_for(tr) if tr is not None else None
        return (tr.id, pm.cacheKey()) if pm is not None else (tr.id if tr is not None else None, 0)

    # ------------------------------------------------------------ une image

    def tick(self):
        eng = self.engine
        if eng is None:
            return
        t0 = time.perf_counter()
        st = eng.deck_state()
        paused = eng.paused or st is None
        if st is None:
            st = {"a": None, "a_pos": 0.0, "b": None, "b_pos": 0.0, "x": 0.0, "kind": None}
        a, b = st["a"], st["b"]
        if a is not None:
            if a.id not in self._sides:
                if b is not None and b.id in self._sides:
                    self._sides = {a.id: 1 - self._sides[b.id], b.id: self._sides[b.id]}
                else:
                    self._sides = {a.id: 0}
            if b is not None and b.id not in self._sides:
                self._sides = {a.id: self._sides[a.id], b.id: 1 - self._sides[a.id]}
        side_a = self._sides.get(a.id, 0) if a is not None else 0
        show = [None, None]
        show[side_a] = (a, st["a_pos"])
        if b is not None:
            show[1 - side_a] = (b, st["b_pos"])
        x0 = st["x"] if st["kind"] else 0.0
        wts = [0.0, 0.0]
        wts[side_a] = 1.0 - x0
        wts[1 - side_a] = x0 if b is not None else 0.0
        self._wts = wts
        # décor (pochettes, titres) : refait seulement quand il change (et 4 fois pendant un mix)
        key = (tuple(self._ck(s[0]) if s and s[0] is not None else None for s in show),
               side_a, self.width(), self.height(), round(wts[0] * 8))
        if key != self._bg_key:
            self._bg_key = key
            self._bg = None
            self._show = show
            self.update()
        for i, s in enumerate(show):                          # platines : seul le disque tourne
            j = self.jogs[i]
            j.setVisible(s is not None)
            tr = s[0] if s else None
            j.set_cover(self._ck(tr) if tr is not None else None,
                        self.cover_for(tr) if tr is not None else None)
            ang = j.angle
            if s is not None and not paused and self.mode != "aucune":
                ang = (s[1] * RPM / 60.0 * 360.0) % 360.0
            j.refresh(ang, wts[i])
        decks = [None, None]
        for i, s in enumerate(show):
            if s is None or s[0] is None:
                continue
            strip = self._strip(s[0], i)
            decks[i] = (strip[0] if strip else None, strip[1] if strip else PX_PER_S, s[0], s[1], wts[i] < 0.01)
        self.wave.decks = decks
        self.wave.setVisible(a is not None)
        self._frame += 1
        slow = self._frame % 2 == 0 or self.mode != "fluides" or self.auto_light
        if slow:
            xs = x0 if side_a == 0 else 1 - x0
            blk = eng.last_block
            if paused or blk is None or len(blk) == 0:
                lv = (-60.0, -60.0)
            else:
                r = np.sqrt(np.mean(np.square(blk[-2048:]), axis=0) + 1e-12)
                lv = tuple(float(v) for v in 20 * np.log10(r * 2.2 + 1e-9))
            if (round(xs, 3), tuple(round(v) for v in lv)) != (round(self.xf.x, 3), tuple(round(v) for v in self.xf.levels)):
                self.xf.x, self.xf.levels = xs, lv
                self.xf.update()
            txt = self._announce(eng, st)
            if txt != self.next_label.text():
                self.next_label.setText(txt)
            css = f"color:{tc(neon.MAGENTA if st['kind'] else neon.MUTED)}; font-size:13px; font-weight:600;"
            if css != getattr(self, "_label_css", None):
                self._label_css = css
                self.next_label.setStyleSheet(css)
        # temps écoulé / restant : redessinés quand la seconde change
        self._times = [(int(s[1]), int(max(0, s[0].length - s[1]))) if s and s[0] is not None else None
                       for s in show]
        if self._times != self._prog:
            for i in range(2):
                if self._prog is None or self._times[i] != self._prog[i]:
                    self.update(self._time_rect(i))
            self._prog = self._times
        self.wave.update()
        cost = time.perf_counter() - t0 + self.wave.cost + self.xf.cost + sum(j.cost for j in self.jogs)
        self._costs.append(cost)
        if len(self._costs) >= 30:
            avg = sum(self._costs) / len(self._costs)
            self._costs.clear()
            if self.mode == "fluides":
                if avg > 0.012:
                    self.auto_light = True
                elif avg < 0.004:
                    self.auto_light = False
        want = 500 if paused else self._interval()
        if self.timer.isActive() and self.timer.interval() != want:
            self.timer.setInterval(want)

    def _announce(self, eng, st):
        if eng.paused:
            return "En pause"
        if eng.stopping:
            return "Arrêt en cours…"
        kinds = {"beatmatch": "mix calé", "echo": "écho sur le temps", "filtre": "filtre + écho",
                 "pullup": "pull-up", "fade": "fondu"}
        if st["kind"]:
            return f"En cours · {kinds.get(st['kind'], st['kind'])}"
        nt = eng.next_transition()
        if nt is None:
            ns = eng.next_style
            return f"{ns_label(ns)} (en préparation…)" if ns else ""
        secs, kind, why, fallback = nt
        m, s = divmod(int(max(0, secs)), 60)
        txt = f"dans {m}:{s:02d} · {kinds.get(kind, kind)}"
        if fallback:
            txt += f"  ·  ⚠ {fallback}"
        return txt

    # ------------------------------------------------------------ décor (redessiné rarement)

    def _time_rect(self, i):
        g = self._geom()
        y = self._cover_rect(i, g).bottom() + 12 + int(g["ts"] * 1.25) + 28
        return QRect(g["cols"][i], y, g["colw"], 32)

    def _make_bg(self):
        w, h = self.width(), self.height()
        dpr = self.devicePixelRatioF()
        pm = QPixmap(int(w * dpr), int(h * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QColor(tc(BG)))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.TextAntialiasing)
        g = self._geom()
        lead = max(range(2), key=lambda k: self._wts[k])
        self._chip_x = [0, 0]
        for i in range(2):
            s = self._show[i]
            if s is None or s[0] is None:
                continue
            tr = s[0]
            r = self._cover_rect(i, g)
            wgt = self._wts[i]
            p.setOpacity(0.5 + 0.5 * wgt)
            x, right = self._text_x(i, g), g["cols"][i] + g["colw"]
            state = "EN MIX" if 0.01 < wgt < 0.99 else ("EN COURS" if i == lead else "PRÊT · À SUIVRE")
            p.setFont(neon.font(12, QFont.ExtraBold, 2.2))
            p.setPen(QColor(tc(DECK[i])))
            p.drawText(QRect(x if i == 0 else r.left(), r.top() - 28, g["colw"], 18),
                       Qt.AlignLeft | Qt.AlignVCenter, f"{'AB'[i]} · {state}")
            cov = self.cover_for(tr)
            if cov is not None and not cov.isNull():
                p.drawPixmap(r.topLeft(), neon.rounded_pixmap(cov, r.width(), dpr, 20))
            # titre, version, artiste
            base, vers = _split_title(tr.row.get("title") or tr.label)
            y, tw = r.bottom() + 12, right - x
            px = g["ts"]
            while True:
                f = neon.title_font(px)
                p.setFont(f)
                if px <= 22 or p.fontMetrics().horizontalAdvance(base) <= tw:
                    break
                px -= 2
            p.setPen(QColor(tc(neon.TEXT)))
            th = int(g["ts"] * 1.25)
            p.drawText(QRect(x, y, tw, th), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(base, Qt.ElideRight, tw))
            sub = (tr.row.get("artist") or "") + (f"  ·  {vers}" if vers else "")
            p.setFont(neon.font(18))
            p.setPen(QColor(tc(neon.MUTED)))
            p.drawText(QRect(x, y + th, tw, 24), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(sub, Qt.ElideRight, tw))
            tags = []
            if tr.analyzed:
                tags = [(f"{tr.bpm:.0f} BPM", DECK[i])]
                if tr.row.get("camelot"):
                    tags.append((tr.row["camelot"], DECK[i]))
            self._chip_x[i] = neon.draw_chips(p, x, y + th + 28, tags, tw)
        p.setOpacity(1.0)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tc(PANEL)))
        p.drawRoundedRect(QRectF(g["console"]), 18, 18)
        p.end()
        return pm

    def _draw_times(self, p, i):
        t = self._times[i] if getattr(self, "_times", None) else None
        if t is None or not self._show[i]:
            return
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(0.5 + 0.5 * self._wts[i])
        r = self._time_rect(i)
        x = self._chip_x[i]
        neon.draw_chips(p, x, r.top(), [(f"{t[0] // 60}:{t[0] % 60:02d}", neon.TEXT),
                                        (f"−{t[1] // 60}:{t[1] % 60:02d}", neon.TEXT)], r.right() - x)
        p.setOpacity(1.0)

    def paintEvent(self, e):
        p = QPainter(self)
        if not any(self._show):
            p.fillRect(self.rect(), QColor(tc(BG)))
            c = self._geom()["console"]
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tc(PANEL)))
            p.setRenderHint(QPainter.Antialiasing)
            p.drawRoundedRect(QRectF(c), 18, 18)
            p.setPen(QColor(tc(neon.MUTED)))
            p.setFont(neon.font(17, QFont.DemiBold))
            p.drawText(QRect(0, 0, self.width(), c.top()), Qt.AlignCenter,
                       "Lance une playlist : les platines s'afficheront ici")
            p.end()
            return
        k = self.devicePixelRatioF()
        if self._bg is None or self._bg.size() != self.size() * k:
            self._bg = self._make_bg()
        r = QRectF(e.rect())
        p.drawPixmap(r, self._bg, QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k))
        for i in range(2):
            if e.rect().intersects(self._time_rect(i)):
                self._draw_times(p, i)
        p.end()


def ns_label(style):
    return {"cale": "mix calé", "echo": "écho", "filtre": "filtre", "pullup": "pull-up",
            "fondu": "fondu"}.get(style, "auto")
