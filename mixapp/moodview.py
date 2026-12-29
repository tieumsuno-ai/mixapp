"""Moods, côté interface : les grandes cartes d'ambiance et tout ce qui se passe
quand on en choisit une (voir moods.py pour le choix des morceaux)."""

from __future__ import annotations

import math
import sys
import threading
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QPushButton, QSizePolicy, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

from . import db, library, moods, neon
from .theme import c as tc

INK = "#07070b"


def draw_icon(p: QPainter, name: str, r: QRectF, color: QColor, hole: QColor):
    """Pictogrammes très simples, dessinés sur une grille de 24 × 24."""
    p.save()
    p.translate(r.topLeft())
    p.scale(r.width() / 24, r.height() / 24)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    path = QPainterPath()
    if name == "verre":
        for poly in ([(2, 3), (22, 3), (12, 14)], [(11, 12), (13, 12), (13, 20), (11, 20)],
                     [(6, 20), (18, 20), (18, 22), (6, 22)]):
            path.addPolygon([QPointF(*q) for q in poly])
            path.closeSubpath()
        path.setFillRule(Qt.WindingFill)
        p.drawPath(path)
    elif name == "soleil":
        p.drawEllipse(QPointF(12, 12), 5.6, 5.6)
        p.setPen(QPen(color, 2.4, Qt.SolidLine, Qt.FlatCap))
        for k in range(8):
            a = k * math.pi / 4
            p.drawLine(QPointF(12 + 8 * math.cos(a), 12 + 8 * math.sin(a)),
                       QPointF(12 + 11.5 * math.cos(a), 12 + 11.5 * math.sin(a)))
    elif name == "barres":
        for i, h in enumerate((5, 9, 14, 20)):
            p.drawRect(QRectF(1.5 + i * 5.6, 22 - h, 4.2, h))
    elif name == "eclair":
        path.addPolygon([QPointF(*q) for q in ((14, 1), (3, 14), (10.5, 14), (8.5, 23), (20.5, 9.5), (13, 9.5))])
        path.closeSubpath()
        p.drawPath(path)
    elif name == "cassette":
        p.drawRoundedRect(QRectF(1, 4.5, 22, 15), 2.4, 2.4)
        p.setBrush(hole)
        for x in (8, 16):
            p.drawEllipse(QPointF(x, 12), 2.7, 2.7)
    elif name == "coeur":
        path.moveTo(12, 21.5)
        path.cubicTo(1, 14, 0.5, 8, 3.5, 5)
        path.cubicTo(6.5, 2, 10.5, 3.5, 12, 7)
        path.cubicTo(13.5, 3.5, 17.5, 2, 20.5, 5)
        path.cubicTo(23.5, 8, 23, 14, 12, 21.5)
        p.drawPath(path)
    elif name == "lune":
        a, b = QPainterPath(), QPainterPath()
        a.addEllipse(QPointF(12, 12), 10, 10)
        b.addEllipse(QPointF(17, 8.5), 9, 9)
        p.drawPath(a.subtracted(b))
    elif name == "couverts":
        for x in (4, 7, 10):
            p.drawRoundedRect(QRectF(x, 2, 1.6, 7), .8, .8)
        p.drawRoundedRect(QRectF(4, 7.6, 7.6, 4), 2, 2)
        p.drawRect(QRectF(6.8, 11, 2, 11))
        path.moveTo(16, 2)
        path.cubicTo(20, 4, 20.5, 9, 20, 13)
        path.lineTo(18, 13)
        path.lineTo(18, 22)
        path.lineTo(16, 22)
        path.closeSubpath()
        p.drawPath(path)
    else:                                          # étoile
        pts = []
        for k in range(10):
            a, d = -math.pi / 2 + k * math.pi / 5, (11 if k % 2 == 0 else 4.8)
            pts.append(QPointF(12 + d * math.cos(a), 12 + d * math.sin(a)))
        path.addPolygon(pts)
        path.closeSubpath()
        p.drawPath(path)
    p.restore()


class MoodCard(QPushButton):
    """Une ambiance : grand aplat de couleur, nom, nombre de morceaux."""

    def __init__(self, mood):
        super().__init__()
        self.mood, self.n, self.live = mood, None, False
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(110, 74)
        self.setMaximumHeight(180)
        self.setAccessibleName(mood.name)

    def set_state(self, n, live):
        if (n, live) != (self.n, self.live):
            self.n, self.live = n, live
            self.setEnabled(n is None or n > 0)
            self.setToolTip("Aucun morceau de ta bibliothèque ne colle à ce mood" if n == 0 else
                            "En cours" if live else f"Lancer « {self.mood.name} »")
            self.update()

    def sizeHint(self):
        return QSize(240, 158)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        col = QColor(self.mood.color)
        if self.underMouse() and self.isEnabled():
            col = col.lighter(112)
        if not self.isEnabled():
            p.setOpacity(0.28)
        box = QRectF(2, 2, W - 4, H - 4)
        path = QPainterPath()
        path.addRoundedRect(box, 18, 18)
        p.fillPath(path, col)
        p.setClipPath(path)
        s = min(H * 0.78, W * 0.44)
        ink = QColor(INK)
        ink.setAlpha(48)
        draw_icon(p, self.mood.icon, QRectF(W - s * 0.93, H - s * 0.86, s, s), ink, col)
        p.setClipping(False)
        small = H < 120
        px = int(max(17, min(28, W * 0.105)))
        m = 13 if small else 18
        f = neon.title_font(px)
        p.setFont(f)
        while px > 14 and p.fontMetrics().horizontalAdvance(self.mood.name) > W - 2 * m:
            px -= 1
            p.setFont(neon.title_font(px))
        p.setPen(QColor(INK))
        p.drawText(QRectF(m, m - 3, W - 2 * m, px * 1.3), Qt.AlignLeft | Qt.AlignVCenter, self.mood.name)
        if not small:
            p.setFont(neon.font(13, QFont.DemiBold))
            p.setPen(QColor(7, 7, 11, 205))
            p.drawText(QRectF(m, m + px * 1.3, W * 0.66, 36), int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap),
                       self.mood.text)
        p.setFont(neon.font(13, QFont.ExtraBold))
        p.setPen(QColor(INK))
        txt = "En cours" if self.live else "…" if self.n is None else \
            f"{self.n:,} morceau{'x' if self.n > 1 else ''}".replace(",", "\u202f")
        p.drawText(QRectF(m, H - m - 18, W - 2 * m, 18), Qt.AlignLeft | Qt.AlignVCenter, txt)
        if self.live or self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(tc(neon.TEXT)), 3))
            p.drawRoundedRect(box, 18, 18)
        p.end()

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()


class MoodDelegate(QStyledItemDelegate):
    """Liste des moods à gauche : pastille de couleur et nom."""

    def sizeHint(self, opt, idx):
        return QSize(40, 42)

    def paint(self, p, opt, idx):
        m = moods.BY_ID.get(idx.data(Qt.UserRole))
        if m is None:
            return
        sel = bool(opt.state & QStyle.State_Selected)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        R = QRectF(opt.rect).adjusted(2, 0, -4, 0)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(m.color))
        p.drawRoundedRect(QRectF(R.left(), R.center().y() - 5, 10, 10), 3, 3)
        neon._text(p, R.adjusted(21, 0, 0, 0), m.name, 16, QFont.ExtraBold if sel else QFont.DemiBold,
                   neon.CYAN if sel else "#a4a4b4")
        p.restore()


class MoodPage(QWidget):
    """Les neuf cartes et les réglages (durée, où piocher)."""

    chosen = Signal(str)
    minutes_changed = Signal(int)
    pick_folders = Signal()

    def __init__(self, minutes=0):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        g = QGridLayout()
        g.setSpacing(9)
        self.cards = {}
        for i, m in enumerate(moods.MOODS):
            c = self.cards[m.id] = MoodCard(m)
            c.clicked.connect(lambda _=False, k=m.id: self.chosen.emit(k))
            g.addWidget(c, i // 3, i % 3)
        for k in range(3):
            g.setColumnStretch(k, 1)
        v.addLayout(g, 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        lab = QLabel("DURÉE")
        lab.setObjectName("section")
        row.addWidget(lab)
        self.group = QButtonGroup(self)
        for t, n in (("Sans fin", 0), ("1 h", 60), ("2 h", 120)):
            b = QPushButton(t)
            b.setCheckable(True)
            b.setChecked(n == minutes)
            self.group.addButton(b, n)
            row.addWidget(b)
        self.group.idClicked.connect(self.minutes_changed)
        row.addSpacing(14)
        self.from_lab = QLabel("PIOCHER DANS")
        self.from_lab.setObjectName("section")
        row.addWidget(self.from_lab)
        self.btn_from = QPushButton("Toutes les playlists  ▾")
        self.btn_from.clicked.connect(self.pick_folders)
        row.addWidget(self.btn_from)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(0)


class MoodsMixin:
    """Méthodes ajoutées à la fenêtre principale."""

    # ------------------------------------------------------------ construction

    def _build_moods(self, left_layout):
        """Onglets « Playlists | Moods » et liste des moods, dans la colonne de gauche."""
        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self.tab_pl, self.tab_mood = QPushButton("Playlists"), QPushButton("Moods")
        for b, on, tip in ((self.tab_pl, True, "Tes playlists (tes dossiers de musique)"),
                           (self.tab_mood, False, "Choisis une ambiance, MixApp choisit les morceaux (M)")):
            b.setObjectName("tab")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setChecked(on)
            b.setToolTip(tip)
            tabs.addWidget(b)
        tabs.addStretch(1)
        left_layout.addLayout(tabs)
        self.tab_mood.toggled.connect(self._on_mood_tab)
        self.mood_list = QListWidget()
        self.mood_list.setItemDelegate(MoodDelegate(self.mood_list))
        self.mood_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for m in moods.MOODS:
            it = QListWidgetItem(m.name)
            it.setData(Qt.UserRole, m.id)
            it.setToolTip(m.text[0].upper() + m.text[1:])
            self.mood_list.addItem(it)
        self.mood_list.itemClicked.connect(lambda it: self.show_mood(it.data(Qt.UserRole)))
        self.mood_list.hide()
        self.current_mood = None
        self._mood_rows, self._mood_counts = {}, {}
        self._mood_after = "stay"
        self._counting = False

    def _build_mood_page(self, mid_layout):
        self.mood_page = MoodPage(int(self.settings.get("mood_minutes", 0)))
        self.mood_page.chosen.connect(self.play_mood)
        self.mood_page.minutes_changed.connect(self._on_mood_minutes)
        self.mood_page.pick_folders.connect(self._pick_mood_folders)
        self.mood_page.hide()
        mid_layout.addWidget(self.mood_page, 1)

    def _connect_moods(self):
        self.bus.mood_counts.connect(self._on_mood_counts)
        self.bus.mood_next.connect(self._on_mood_next)
        self.btn_mix_again.clicked.connect(self.reshuffle_mood)
        self.btn_keep.clicked.connect(self.keep_as_playlist)
        self.table.cellClicked.connect(self._on_mood_cell)

    # ------------------------------------------------------------ affichage

    def _on_mood_tab(self, on):
        self.mood_list.setVisible(on)
        self.playlist_list.setVisible(not on)
        self.pl_tools.setVisible(not on)
        self.drop_hint.setVisible(not on)
        if on:
            self.show_moods()
        else:
            self._set_mid("table")
            self.mood_list.clearSelection()
            if self.current_folder:
                self.show_playlist(self.current_folder)
            else:
                self.mode = "playlist"
                self.tracks_title.setText("Choisis une playlist")
                self.tracks_sub.setText("")
                self._fill_table([])

    def _set_mid(self, what):
        """Zone du centre : les cartes d'ambiance ou la liste des morceaux."""
        cards = what == "cards"
        self.mood_page.setVisible(cards)
        self.table.setVisible(not cards)
        mood = self.mode == "mood" and not cards
        self.btn_play_here.setVisible(not cards)
        self.btn_play_next.setVisible(not cards and not mood)
        self.btn_enqueue.setVisible(not cards and not mood)
        self.btn_mix_again.setVisible(mood)
        self.btn_keep.setVisible(mood)
        self._mood_columns(mood)
        self.mid_layout.setStretch(self.mid_layout.indexOf(self.table), 0 if cards else 1)

    def _mood_columns(self, mood):
        self.table.setColumnHidden(2, not (mood and self.table.width() > 610))
        self.table.setColumnHidden(4, mood)
        self.table.setColumnHidden(5, mood)
        self.table.setColumnHidden(6, not mood)

    def show_moods(self):
        """Les cartes : « C'est quoi l'ambiance ? »"""
        self.mode, self.current_mood = "moods", None
        self.mood_list.clearSelection()
        self.shown_rows = []
        self.table.setRowCount(0)
        self.tracks_title.setText("C'est quoi l'ambiance ?")
        self._moods_sub()
        self._set_mid("cards")
        self._refresh_cards()
        self.count_moods()

    def _moods_sub(self):
        only = self._mood_folders()
        where = "toutes tes playlists" if only is None else \
            f"{len(only)} playlist{'s' if len(only) > 1 else ''}"
        txt = (f"Choisis, MixApp pioche dans <b style='color:{tc(neon.LIME)}'>{where}</b> "
               "et s'occupe du reste")
        left = self._vibe_left
        if left:
            txt += f" · écoute en cours, encore {left:,} morceau{'x' if left > 1 else ''}".replace(",", "\u202f")
        self.tracks_sub.setText(txt)
        self.mood_page.btn_from.setText(("Toutes les playlists" if only is None else
                                         f"{len(only)} playlist{'s' if len(only) > 1 else ''}") + "  ▾")

    def _refresh_cards(self):
        live = self._current_source()
        for k, card in self.mood_page.cards.items():
            card.set_state(self._mood_counts.get(k), live == "mood:" + k)

    def _mood_folders(self):
        """Playlists où piocher (None : toutes)."""
        f = [x for x in self.settings.get("mood_folders") or [] if x in getattr(self, "_playlist_order", [])]
        return set(f) or None

    def _allowed_folders(self):
        """Dossiers utilisables : ceux des playlists affichées ou choisies (pas les
        morceaux glissés d'ailleurs)."""
        only = self._mood_folders()
        shown = {f for f in getattr(self, "_playlist_order", []) if not f.startswith((library.SAVED, library.ALL))}
        return only if only is not None else shown

    def count_moods(self):
        """Compte les morceaux de chaque mood, hors du fil de l'interface."""
        if self._counting:
            return
        self._counting = True
        only, hidden = self._allowed_folders(), dict(self.settings.get("hidden", {}))

        def work():
            try:
                conn = db.connect(self.db_path)
                try:
                    self.bus.mood_counts.emit(moods.counts(conn, hidden, only))
                finally:
                    conn.close()
            except Exception:
                sys.excepthook(*sys.exc_info())
            finally:
                self._counting = False
        threading.Thread(target=work, daemon=True, name="moods").start()

    def _on_mood_counts(self, counts):
        self._mood_counts = counts
        if self.mode == "moods":
            self._moods_sub()
            self._refresh_cards()

    def _pick(self, mood_id, conn=None):
        """Sélection du mood, coupée à la durée voulue."""
        rows = moods.select(conn or self.conn, mood_id, self.settings.get("hidden", {}), self._allowed_folders())
        limit = int(self.settings.get("mood_minutes", 0)) * 60
        if limit:
            from .gui import effective_duration
            total, out = 0.0, []
            for r in rows:
                if total >= limit:
                    break
                out.append(r)
                total += effective_duration(r, False)
            rows = out
        return rows

    def _prefetch_mood(self, mood_id):
        """Prépare d'avance la suite d'un mood : le moteur la prendra sans attendre."""
        store = self.__dict__.setdefault("_mood_ready", {})

        def work():
            try:
                conn = db.connect(self.db_path)
                try:
                    store[mood_id] = self._pick(mood_id, conn)
                finally:
                    conn.close()
            except Exception:
                sys.excepthook(*sys.exc_info())
        threading.Thread(target=work, daemon=True, name="mood-suite").start()

    def _next_mood_rows(self, mood_id, conn):
        """Appelé par le moteur (autre fil) quand le mood arrive au bout."""
        rows = self.__dict__.setdefault("_mood_ready", {}).pop(mood_id, None) or self._pick(mood_id, conn)
        self.bus.mood_next.emit(mood_id, rows)
        return rows

    def _on_mood_next(self, mood_id, rows):
        cur = self._current_track_row()
        self._mood_rows[mood_id] = ([cur] if cur else []) + [r for r in rows if not cur or r["id"] != cur["id"]]
        if self.mode == "mood" and self.current_mood == mood_id:
            self.show_mood(mood_id)
        self._prefetch_mood(mood_id)

    def show_mood(self, mood_id, rows=None):
        """La liste des morceaux d'un mood (celle qui joue si c'est lui qui joue)."""
        self.mode, self.current_mood = "mood", mood_id
        self.search_box.blockSignals(True)
        self.search_box.clear()
        self.search_box.blockSignals(False)
        for i in range(self.mood_list.count()):
            if self.mood_list.item(i).data(Qt.UserRole) == mood_id:
                self.mood_list.setCurrentRow(i)
        if rows is None:
            rows = self._mood_rows.get(mood_id)
        if not rows:
            rows = self._pick(mood_id)
        self._mood_rows[mood_id] = rows
        self._fill_table(rows)
        self._set_mid("table")
        self._mood_header()
        self._update_play_here()

    def _mood_header(self):
        rows = self.shown_rows
        self.tracks_title.setText(moods.BY_ID[self.current_mood].name)
        n, f = len(rows), len({r["folder"] for r in rows})
        if not n:
            self.tracks_sub.setText("Aucun morceau de ta bibliothèque ne colle à ce mood")
            return
        mins = int(self.settings.get("mood_minutes", 0))
        end = "sans fin" if not mins else f"environ {mins // 60} h"
        self.tracks_sub.setText(f"<b style='color:{tc(neon.LIME)}'>{n} morceau{'x' if n > 1 else ''}</b> "
                                f"choisi{'s' if n > 1 else ''} dans {f} playlist{'s' if f > 1 else ''} · {end}")

    # ------------------------------------------------------------ lecture

    def play_mood(self, mood_id, start=0):
        rows = self._mood_rows.get(mood_id) if start or self.mode == "mood" else None
        rows = rows or self._pick(mood_id)
        if not rows:
            self.status.setText("Aucun morceau ne colle à ce mood pour l'instant")
            return
        self._mood_after = "stop" if self.settings.get("mood_minutes") else "stay"
        self.show_mood(mood_id, rows)
        self._prefetch_mood(mood_id)
        self._start_rows(rows, start, f"mood « {moods.BY_ID[mood_id].name} »")

    def reshuffle_mood(self):
        """« Autre mélange » : d'autres morceaux, sans couper celui qui joue."""
        k = self.current_mood
        if k is None:
            return
        rows = self._pick(k)
        if self._current_source() == "mood:" + k:
            cur = self._current_track_row() or {}
            done = [r for r in self._mood_rows.get(k, []) if r["id"] in self.played_ids and r["id"] != cur.get("id")]
            now = [r for r in self._mood_rows.get(k, []) if r["id"] == cur.get("id")]
            keep = {r["id"] for r in done + now}
            fresh = [r for r in rows if r["id"] not in keep and r["id"] not in self.played_ids]
            self.engine.replace_rest(fresh or [r for r in rows if r["id"] != cur.get("id")])
            rows = done + now + fresh
            self._queue_sig = None
            self.refresh_queue()
        self.show_mood(k, rows)
        self.status.setText("Nouveau mélange")

    def _on_mood_cell(self, i, col):
        """« Pas ce mood » : retiré, et retenu pour toujours."""
        if self.mode != "mood" or col != 6 or i >= len(self.shown_rows):
            return
        r, k = self.shown_rows[i], self.current_mood
        moods.refuse(self.conn, r["path"], k)
        rows = [x for x in self.shown_rows if x["id"] != r["id"]]
        self._mood_rows[k] = rows
        self.__dict__.get("_mood_ready", {}).pop(k, None)
        self._prefetch_mood(k)
        if self.engine is not None and self._current_source() == "mood:" + k:
            self.engine.drop_from_rest(r["id"])
            self._queue_sig = None
            self.refresh_queue()
        pos = self.table.verticalScrollBar().value()
        self._fill_table(rows)
        self.table.verticalScrollBar().setValue(pos)
        self._mood_header()
        self._mood_counts = {}
        self.status.setText(f"« {r.get('title') or r['filename']} » ne sera plus choisi pour "
                            f"{moods.BY_ID[k].name}")

    def keep_as_playlist(self):
        """Enregistre la sélection comme playlist de MixApp (aucun fichier touché)."""
        if not self.shown_rows or self.current_mood is None:
            return
        t = time.localtime()
        base = f"{moods.BY_ID[self.current_mood].name} {t.tm_mday:02d}-{t.tm_mon:02d}"
        name, ok = QInputDialog.getText(self, "Garder comme playlist", "Nom de la playlist :", text=base)
        name = name.strip()
        if not ok or not name:
            return
        name = library.save_list(self.conn, name, [r["path"] for r in self.shown_rows])
        self.refresh_playlists(keep=True)
        self.status.setText(f"Playlist « {name} » enregistrée dans MixApp")

    # ------------------------------------------------------------ réglages

    def _on_mood_minutes(self, n):
        from .gui import save_settings
        self.settings["mood_minutes"] = n
        self.__dict__["_mood_ready"] = {}
        save_settings(self.settings)
        self._mood_rows = {}

    def _pick_mood_folders(self):
        from .gui import save_settings
        chosen = self._mood_folders() or set()
        b = self.mood_page.btn_from
        while True:                                  # le menu reste ouvert tant qu'on coche
            menu = QMenu(self)
            a_all = menu.addAction("Toutes les playlists")
            a_all.setCheckable(True)
            a_all.setChecked(not chosen)
            menu.addSeparator()
            for f in self._playlist_order:
                if f.startswith((library.SAVED, library.ALL)):
                    continue
                a = menu.addAction(self._display_name(f))
                a.setCheckable(True)
                a.setChecked(f in chosen)
                a.setData(f)
            act = menu.exec(b.mapToGlobal(b.rect().bottomLeft()))
            if act is None:
                break
            if act is a_all:
                chosen = set()
                break
            chosen ^= {act.data()}
        self.settings["mood_folders"] = sorted(chosen)
        self.__dict__["_mood_ready"] = {}
        save_settings(self.settings)
        self._mood_rows, self._mood_counts = {}, {}
        self._moods_sub()
        self._refresh_cards()
        self.count_moods()

    # ------------------------------------------------------------ écoute et genres, en arrière-plan

    @property
    def _vibe_left(self):
        return self.__dict__.get("_vibe_n", 0)

    def _measure_vibes(self, conn):
        """Petite mesure d'ambiance des morceaux déjà analysés : en pause pendant la musique."""
        from . import analysis, vibe

        def wait():
            while self._is_playing() and not self._prep.get("running"):
                time.sleep(2.0)

        def progress(done, total):
            self._vibe_n = total - done
            if done % 25 == 0 or done == total:
                self.bus.vibe_progress.emit(done, total)
        self._vibe_n = len(vibe.todo(conn, analysis.MAX_ANALYSIS_S))
        vibe.measure_library(conn, analysis.MAX_ANALYSIS_S, progress,
                             lambda: bool(self._prep.get("running")) or self._analysis_again, wait)

    def _on_vibe_progress(self, done, total):
        if done < total:
            self.status.setText(f"Écoute des ambiances : {done}/{total}")
        if self.mode == "moods":
            self._moods_sub()
            self.count_moods()

    def _start_genres(self):
        """Cherche les genres et années manquants (iTunes, gratuit), doucement :
        une question toutes les 4 secondes. Rien n'est écrit dans les MP3."""
        t = getattr(self, "_genre_thread", None)
        if (t is not None and t.is_alive()) or not self.settings.get("covers_online", True):
            return

        def work():
            conn = db.connect(self.db_path)
            errors = 0
            try:
                for i, (key, artist, title) in enumerate(moods.missing_genres(conn), 1):
                    if not self.settings.get("covers_online", True):
                        return
                    try:
                        genre, year = moods.lookup_genre(artist, title)
                        errors = 0
                    except Exception:
                        errors += 1
                        if errors >= 3:
                            return                    # pas de réseau : on réessaiera au prochain démarrage
                        time.sleep(30)
                        continue
                    moods.save_genre(conn, key, genre, year)
                    time.sleep(4.0)
            except Exception:
                sys.excepthook(*sys.exc_info())
            finally:
                conn.close()
        self._genre_thread = threading.Thread(target=work, daemon=True, name="genres")
        self._genre_thread.start()


