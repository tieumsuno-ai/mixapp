"""Habillage « néon » : police, grands titres, pochette, étiquettes et dessin
des lignes des listes. Tout est plat (aplats, pas d'ombre ni de flou) et rien
n'est animé ici : une ligne n'est redessinée que si son contenu change."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QPainterPath,
                           QPixmap)
from PySide6.QtWidgets import QSizePolicy, QStyle, QStyledItemDelegate, QWidget

from .theme import c as tc, is_light

# Accents « texte » : assombris en mode clair (voir theme.LIGHT). Les aplats des
# boutons utilisent les valeurs voisines (…ff, …1a, …d6), identiques partout.
CYAN, LIME, MAGENTA, ORANGE = "#00e4fe", "#c6ff1b", "#ff2bd7", "#ffae1b"
TEXT, MUTED, FAINT, SURF = "#f5f5fa", "#8a8a9c", "#5c5c6e", "#171722"

ROW = Qt.UserRole + 20          # données d'une ligne (dict)
_loaded = False


def load_fonts():
    """Police Inter livrée avec l'appli : même rendu sur Mac, Catalina et Windows."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    for f in sorted((Path(__file__).parent / "fonts").glob("*.otf")):
        QFontDatabase.addApplicationFont(str(f))


def font(px: int, weight=QFont.Normal, spacing: float = 0.0) -> QFont:
    f = QFont("Inter")
    f.setPixelSize(int(px))
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def title_font(px: int) -> QFont:
    f = QFont("Inter Display")
    f.setPixelSize(int(px))
    f.setWeight(QFont.Black)
    f.setLetterSpacing(QFont.AbsoluteSpacing, -px * 0.035)
    return f


def rounded_pixmap(src: QPixmap, size: int, dpr: float, radius: float) -> QPixmap:
    """Image recadrée en carré, nette sur les écrans Retina, coins arrondis."""
    n = max(1, int(size * dpr))
    out = QPixmap(n, n)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, n, n), radius * dpr, radius * dpr)
    p.setClipPath(path)
    s = src.scaled(n, n, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    p.drawPixmap((n - s.width()) // 2, (n - s.height()) // 2, s)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class CoverView(QWidget):
    """Grande pochette du morceau en cours (fixe, préparée une seule fois)."""

    def __init__(self):
        super().__init__()
        self._src = None
        self._pm = None
        self._key = None

    def setPixmap(self, pm):
        self._src, self._pm = pm, None
        self.update()

    def paintEvent(self, _e):
        if self._src is None or self._src.isNull():
            return
        d, dpr = min(self.width(), self.height()), self.devicePixelRatioF()
        key = (d, dpr, self._src.cacheKey())
        if self._pm is None or self._key != key:
            self._pm, self._key = rounded_pixmap(self._src, d, dpr, 20), key
        p = QPainter(self)
        p.drawPixmap((self.width() - d) // 2, (self.height() - d) // 2, self._pm)
        p.end()


class BigTitle(QWidget):
    """Titre très gras qui choisit la plus grande taille tenant dans la place
    disponible (deux lignes au plus), puis coupe avec « … »."""

    def __init__(self, text="", sizes=(40, 34, 28, 24), lines=2):
        super().__init__()
        self._t, self._sizes, self._lines = text, sizes, lines
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._fit()

    def text(self):
        return self._t

    def setText(self, t):
        if t != self._t:
            self._t = t or ""
            self._fit()
            self.update()

    def set_sizes(self, sizes):
        if sizes != self._sizes:
            self._sizes = sizes
            self._fit()
            self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _wrap(self, fm, w):
        out, cur = [], ""
        for word in self._t.split():
            t = f"{cur} {word}".strip()
            if cur and fm.horizontalAdvance(t) > w:
                out.append(cur)
                cur = word
            else:
                cur = t
        return out + [cur]

    def _fit(self):
        w = max(40, self.width() - 4)
        for i, px in enumerate(self._sizes):
            f = title_font(px)
            fm = QFontMetrics(f)
            rows = self._wrap(fm, w)
            ok = len(rows) <= self._lines and all(fm.horizontalAdvance(r) <= w for r in rows)
            if ok or i == len(self._sizes) - 1:
                break
        if len(rows) > self._lines:
            rows = rows[:self._lines - 1] + [" ".join(rows[self._lines - 1:])]
        self._font, self._rows = f, [fm.elidedText(r, Qt.ElideRight, w) for r in rows]
        self._lh = int(f.pixelSize() * 1.08)
        h = self._lh * len(self._rows) + int(f.pixelSize() * 0.22)
        if self.minimumHeight() != h or self.maximumHeight() != h:
            self.setFixedHeight(h)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setFont(self._font)
        p.setPen(QColor(tc(TEXT)))
        a = QFontMetrics(self._font).capHeight()
        y = int(self._font.pixelSize() * 0.12) + a + (self._lh - a) // 3
        for r in self._rows:
            p.drawText(0, y, r)
            y += self._lh
        p.end()


class Chips(QWidget):
    """Petites étiquettes : BPM, tonalité, moment fort."""

    def __init__(self):
        super().__init__()
        self._items = ()
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def set_items(self, items):
        items = tuple(items)
        if items != self._items:
            self._items = items
            self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        draw_chips(p, 0, 0, self._items, self.width())
        p.end()


def draw_chips(p, x, y, items, max_w=9999):
    p.setFont(font(13, QFont.Bold))
    fm = p.fontMetrics()
    x0 = x
    for text, color in items:
        w = fm.horizontalAdvance(text) + 22
        if x + w - x0 > max_w:
            break
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tc(SURF)))
        p.drawRoundedRect(QRectF(x, y, w, 30), 8, 8)
        p.setPen(QColor(tc(color)))
        p.drawText(QRectF(x, y, w, 30), Qt.AlignCenter, text)
        x += w + 8
    return x


def _text(p, rect, txt, px, weight, color, align=Qt.AlignLeft):
    p.setFont(font(px, weight))
    p.setPen(QColor(tc(color)))
    p.drawText(rect, int(align | Qt.AlignVCenter),
               p.fontMetrics().elidedText(txt, Qt.ElideRight, int(rect.width())))


class RowDelegate(QStyledItemDelegate):
    """Lignes de la playlist : numéro, pochette, titre et artiste, BPM, tonalité, durée."""

    KEYS = {"vert": LIME, "orange": ORANGE, "rouge": MUTED, "inconnu": MUTED}

    def sizeHint(self, opt, idx):
        return QSize(40, 60)

    def paint(self, p, opt, idx):
        d = idx.data(ROW)
        if not d:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r, col = opt.rect, idx.column()
        sel, cur = bool(opt.state & QStyle.State_Selected), d["cur"]
        if sel or cur:
            path = QPainterPath()
            first, last = col == 0, col == (6 if d.get("why") else 5)
            box = QRectF(r).adjusted(0 if first else -14, 1, 0 if last else 14, -1)
            path.addRoundedRect(box, 12, 12)
            p.setClipRect(r)
            p.fillPath(path, QColor(tc("#26263a" if sel else SURF)))
        if d["played"]:
            p.setOpacity(0.45 if is_light() else 0.30)
        main = CYAN if cur else TEXT
        R = QRectF(r)
        if col == 0:
            if cur:                                       # trois barres fixes : « ça joue »
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(tc(CYAN)))
                for i, h in enumerate((11, 18, 7)):
                    p.drawRoundedRect(QRectF(R.center().x() - 9 + i * 7, R.center().y() + 9 - h, 4, h), 2, 2)
            else:
                _text(p, R, str(idx.row() + 1), 14, QFont.DemiBold, FAINT, Qt.AlignHCenter)
        elif col == 1:
            s = min(46, int(R.height()) - 12)
            icon = idx.data(Qt.DecorationRole)
            if icon is not None:
                icon.paint(p, QRect(int(R.left()) + 4, int(R.center().y() - s / 2), s, s))
            x = R.left() + s + 22
            _text(p, QRectF(x, R.center().y() - 22, R.right() - x - 6, 24), d["title"], 17,
                  QFont.DemiBold if d["played"] else QFont.Bold, main)
            _text(p, QRectF(x, R.center().y() + 1, R.right() - x - 6, 20), d["artist"], 14,
                  QFont.Normal, MUTED)
        elif col == 2 and d.get("why"):                   # mood : pourquoi ce morceau
            head, txt = d["why"]
            p.setFont(font(13, QFont.Bold))
            adv = p.fontMetrics().horizontalAdvance
            while ", " in txt and adv(head + " · " + txt) > R.width() - 20:     # trop long : l'essentiel
                txt = txt.rsplit(", ", 1)[0]
            _text(p, R.adjusted(0, 0, -12, 0), txt, 13, QFont.DemiBold, MUTED, Qt.AlignRight)
            if head:
                w = min(p.fontMetrics().horizontalAdvance(txt), int(R.width()) - 12)
                p.setFont(font(13, QFont.Bold))
                sep = " · " if txt else ""
                room = R.width() - 14 - w
                if room > 40:
                    _text(p, QRectF(R.left(), R.top(), room, R.height()), head + sep, 13, QFont.Bold, LIME,
                          Qt.AlignRight)
        elif col == 6 and d.get("why"):
            box = QRectF(R.left() + 6, R.center().y() - 15, R.width() - 16, 30)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tc("#20202e" if cur or sel else SURF)))
            p.drawRoundedRect(box, 8, 8)
            p.setFont(font(12, QFont.Bold))
            p.setPen(QColor(tc(MUTED)))
            p.drawText(box, Qt.AlignCenter, "Pas ce mood")
        elif col == 3:
            _text(p, R.adjusted(0, 0, -10, 0), d["bpm"], 16, QFont.Bold, main, Qt.AlignRight)
        elif col == 4 and d["key"]:
            color = CYAN if cur else self.KEYS[d["comp"]]
            box = QRectF(R.center().x() - 24, R.center().y() - 13, 48, 26)
            bg = QColor(tc(color))
            bg.setAlpha(38 if color != MUTED else 24)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(box, 7, 7)
            p.setFont(font(14, QFont.Bold))
            p.setPen(QColor(tc(color)))
            p.drawText(box, Qt.AlignCenter, d["key"])
        elif col == 5:
            _text(p, R.adjusted(0, 0, -14, 0), d["dur"], 15, QFont.Normal, MUTED, Qt.AlignRight)
        p.restore()


class QueueDelegate(QStyledItemDelegate):
    """« À suivre » : pochette, titre, artiste, BPM ; ★ demande prioritaire, ● déjà prêt."""

    def sizeHint(self, opt, idx):
        return QSize(40, 52)

    def paint(self, p, opt, idx):
        d = idx.data(ROW)
        if not d:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        R = QRectF(opt.rect)
        if opt.state & QStyle.State_Selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tc("#26263a")))
            p.drawRoundedRect(R.adjusted(0, 1, 0, -1), 10, 10)
        icon = idx.data(Qt.DecorationRole)
        if icon is not None:
            icon.paint(p, QRect(int(R.left()) + 5, int(R.center().y()) - 20, 40, 40))
        right = R.right() - 8
        if d["bpm"]:
            _text(p, QRectF(right - 40, R.top(), 40, R.height()), d["bpm"], 15, QFont.Bold, TEXT, Qt.AlignRight)
            right -= 46
        mark = {"prioritaire": ("★", ORANGE), "figé": ("●", LIME)}.get(d["kind"])
        if mark:
            _text(p, QRectF(right - 18, R.top(), 18, R.height()), mark[0], 14 if mark[0] == "★" else 11,
                  QFont.Bold, mark[1], Qt.AlignHCenter)
            right -= 24
        x = R.left() + 57
        _text(p, QRectF(x, R.center().y() - 20, right - x, 21), d["title"], 15, QFont.Bold, TEXT)
        _text(p, QRectF(x, R.center().y() + 1, right - x, 18), d["artist"], 13, QFont.Normal, MUTED)
        p.restore()


class PlaylistDelegate(QStyledItemDelegate):
    """Noms des playlists : celle qui est choisie en cyan gras, nombre de morceaux à droite."""

    def sizeHint(self, opt, idx):
        return QSize(40, 42)

    def paint(self, p, opt, idx):
        d = idx.data(ROW)
        if not d:
            return
        p.save()
        sel = bool(opt.state & QStyle.State_Selected)
        R = QRectF(opt.rect).adjusted(2, 0, -4, 0)
        num = str(d["count"])
        p.setFont(font(13, QFont.DemiBold))
        w = p.fontMetrics().horizontalAdvance(num) + 4
        _text(p, QRectF(R.right() - w, R.top(), w, R.height()), num, 13, QFont.DemiBold,
              CYAN if sel else FAINT, Qt.AlignRight)
        right = R.right() - w - 8
        if d["ready"]:
            _text(p, QRectF(right - 14, R.top(), 14, R.height()), "✓", 13, QFont.Bold, LIME, Qt.AlignRight)
            right -= 18
        _text(p, QRectF(R.left(), R.top(), right - R.left(), R.height()), d["name"], 16,
              QFont.ExtraBold if sel else QFont.DemiBold, CYAN if sel else "#a4a4b4")
        p.restore()


