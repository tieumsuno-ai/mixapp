"""Bouton « Mise à jour » : une icône discrète, verte quand une nouvelle version existe.

Un clic ouvre une petite fenêtre : à jour, nouveautés, téléchargement, installation.
Rien ne se télécharge ni ne s'installe sans un clic, et la musique n'est jamais
coupée sans la confirmation habituelle."""

from __future__ import annotations

import html
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QSize, QStandardPaths, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from . import theme, updates
from .theme import c as tc
from .widgets import make_icon

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
IDLE = "QPushButton { background: transparent; border: none; padding: 4px; } QPushButton:hover { background: #20202e; }"
LIT = ("QPushButton { background: #c6ff1a; color: #101600; border: none; border-radius: 12px; "
       "padding: 10px 13px; font-size: 14px; font-weight: 800; } QPushButton:hover { background: #d9ff6b; }")


def _day(date: str) -> str:
    try:
        y, m, d = (int(x) for x in date.split("-"))
        return f"{'1er' if d == 1 else d} {MOIS[m - 1]} {y}"
    except (ValueError, IndexError):
        return ""


def _mo(n: int) -> str:
    return f"{round(n / 1e6)} Mo"


class UpdateDialog(QDialog):
    """La même fenêtre pour toutes les étapes : seul son contenu change."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Mise à jour")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 26, 28, 24)
        v.setSpacing(12)
        v.setSizeConstraint(QVBoxLayout.SetFixedSize)       # la fenêtre suit son contenu
        self.title, self.text = QLabel(), QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        self.text.setFixedWidth(444)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        v.addWidget(self.title)
        v.addWidget(self.text)
        v.addWidget(self.bar)
        v.addSpacing(6)
        self.row = QHBoxLayout()
        self.row.setSpacing(9)
        v.addLayout(self.row)
        self.buttons = []

    def fill(self, title, text, buttons, bar=None):
        self.setStyleSheet(theme.css("""
            QDialog { background: #171722; }
            QLabel { background: transparent; color: #c9c9d6; font-size: 15px; }
            QPushButton { background: #26263a; }
            QPushButton#primary { background: #00e5ff; color: #001014; }"""))
        self.title.setStyleSheet(theme.css("color: #f5f5fa; font-size: 23px; font-weight: 800;"))
        self.title.setText(title)
        self.text.setText(text)
        self.text.ensurePolished()
        self.text.setMinimumHeight(0)                     # sinon la hauteur de l'étape précédente reste
        self.text.setMaximumHeight(16777215)
        self.text.setFixedHeight(self.text.heightForWidth(444))
        self.bar.setVisible(bar is not None)
        self.bar.setValue(bar or 0)
        while self.row.count():
            it = self.row.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        self.row.addStretch(1)
        self.buttons = []
        for name, fn, primary in buttons:
            b = QPushButton(name)
            b.setAutoDefault(False)
            if primary:
                b.setObjectName("primary")
            b.clicked.connect(fn)
            self.row.addWidget(b)
            self.buttons.append(b)
        self.layout().activate()


class UpdateMixin:
    """Méthodes ajoutées à la fenêtre principale."""

    def _build_update_button(self):
        self._up = {"state": "idle"}        # idle, checking, latest, new, loading, ready, error
        self._up_dlg = None
        self._install = None
        self.btn_update = QPushButton()
        self.btn_update.setIconSize(QSize(18, 18))
        self.btn_update.clicked.connect(self.show_update)
        self.bus.update.connect(self._on_update)
        self._sync_update_button()
        return self.btn_update

    def _sync_update_button(self):
        st = self._up["state"]
        lit = st in ("new", "loading", "ready")
        wide = self.width() >= 1240 and not self.btn_view.isChecked()
        text = {"new": "Mise à jour", "ready": "Installer"}.get(st, "") if wide else ""
        if st == "loading":
            text = f"{self._percent()} %"
        key = (lit, text, theme.is_light())
        if getattr(self, "_up_key", None) == key:
            return
        self._up_key = key
        b = self.btn_update
        b.setText(" " + text if text else "")
        b.setIcon(make_icon("download", 18, "#101600" if lit else tc("#c9c9d6")))
        if b.property("css0") != (LIT if lit else IDLE):
            self._ss(b, LIT if lit else IDLE)
        b.setToolTip({"new": "Une nouvelle version de MixApp est disponible",
                      "loading": "Téléchargement de la nouvelle version…",
                      "ready": "La nouvelle version est prête à installer"}.get(st, "Vérifier les mises à jour"))

    def _percent(self):
        return min(100, int(100 * self._up.get("done", 0) / max(1, self._up.get("total", 1))))

    def _on_update(self, d: dict):
        """Reçoit les nouvelles des fils de fond, dans le fil de l'interface."""
        was = self._up["state"]
        self._up.update(d)
        self._sync_update_button()
        if self._up_dlg is not None:
            if was == self._up["state"] == "loading":
                self._up_dlg.bar.setValue(self._percent())
                self._up_dlg.text.setText(self._loading_text())
            else:
                self._fill_update()

    def _check_update(self, asked=False):
        from . import BUILD_DATE, __version__
        if self._up["state"] in ("checking", "loading", "ready") or (not asked and self._up["state"] != "idle"):
            return
        if not BUILD_DATE:                              # version de développement
            if asked:
                self._on_update({"state": "latest"})
            return
        if asked:
            self._on_update({"state": "checking"})

        def work():
            try:
                rel = updates.check(__version__)
            except Exception:
                if asked:                               # au démarrage, pas d'internet : sans rien dire
                    self.bus.update.emit({"state": "error", "why": "check"})
                return
            self.bus.update.emit({"state": "new", "rel": rel} if rel else {"state": "latest"})
        threading.Thread(target=work, daemon=True, name="mise-a-jour").start()

    def show_update(self):
        if self._up_dlg is not None:
            self._up_dlg.raise_()
            self._up_dlg.activateWindow()
            return
        dlg = self._up_dlg = UpdateDialog(self)
        dlg.finished.connect(self._update_closed)
        if self._up["state"] in ("idle", "latest", "error"):
            self._check_update(asked=True)
        self._fill_update()
        dlg.show()

    def _update_closed(self, *_):
        dlg, self._up_dlg = self._up_dlg, None
        if dlg is not None:
            dlg.deleteLater()

    def _loading_text(self):
        d, t = self._up.get("done", 0), self._up.get("total", 0)
        return (f"{_mo(d)} sur {_mo(t)}<br><span style='color:{tc('#8a8a9c')}'>"
                "La musique continue, tu peux fermer cette fenêtre.</span>")

    def _fill_update(self):
        from . import BUILD_DATE, __version__
        dlg, st = self._up_dlg, self._up["state"]
        soft = lambda t: f"<span style='color:{tc('#8a8a9c')}'>{t}</span>"
        close = ("Fermer", dlg.close, True)
        site = ("Ouvrir le site", lambda: QDesktopServices.openUrl(QUrl(updates.SITE)), False)
        if st == "latest":
            if BUILD_DATE:
                txt = f"Tu as la dernière version : <b>{__version__}</b>, du {_day(BUILD_DATE)}.<br>" + soft("Vérifié à l'instant")
            else:
                txt = "Version de développement : pas de mise à jour automatique."
            dlg.fill("MixApp est à jour", txt, [close])
        elif st == "new":
            rel = self._up["rel"]
            lines = "".join(f"<br>•&nbsp; {html.escape(n)}" for n in rel["news"][:8])
            when = _day(rel["date"])
            dlg.fill(f"Nouvelle version {rel['version']}",
                     (f"<b>Nouveautés</b>{lines}<br><br>" if lines else "")
                     + soft((f"Publiée le {when}<br>" if when else "")
                            + f"Tu as la {__version__} · {_mo(rel['size'])} à télécharger<br>"
                              "Tes réglages et tes analyses sont gardés."),
                     [("Plus tard", dlg.close, False), ("Télécharger", self._download_update, True)])
        elif st == "loading":
            dlg.fill("Téléchargement…", self._loading_text(),
                     [("Annuler", self._cancel_download, False), ("Fermer", dlg.close, False)], self._percent())
        elif st == "ready":
            then = ("Glisse ensuite MixApp dans Applications, puis choisis « Remplacer »."
                    if sys.platform == "darwin" else "Suis ensuite les étapes à l'écran.")
            extra = "" if self.engine is None else "<br>" + soft("La musique joue : MixApp te demandera d'abord de confirmer.")
            dlg.fill("Prête à installer", f"MixApp se ferme et ouvre l'installateur.<br>{then}{extra}",
                     [("Plus tard", dlg.close, False), ("Quitter et installer", self._quit_and_install, True)])
        elif st == "error":
            why = {"room": "Il n'y a pas assez de place sur ton disque.",
                   "file": "Le téléchargement n'a pas abouti. Rien n'a été installé."}.get(
                self._up.get("why"), "Impossible de vérifier. Regarde si internet fonctionne.")
            retry = self._download_update if self._up.get("rel") and self._up.get("why") != "check" \
                else lambda: self._check_update(asked=True)
            dlg.fill("Ça n'a pas marché", why, [site, ("Réessayer", retry, True)])
        else:
            dlg.fill("Vérification…", soft("Un instant"), [("Fermer", dlg.close, False)])

    # ------------------------------------------------------------ téléchargement et installation

    def _download_update(self):
        rel = self._up["rel"]
        stop = threading.Event()
        self._up["stop"] = stop
        self._on_update({"state": "loading", "done": 0, "total": rel["size"]})
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or Path.home() / "Downloads")
        last = [0.0]

        def progress(done, total):
            now = time.monotonic()
            if now - last[0] > 0.25:
                last[0] = now
                self.bus.update.emit({"done": done, "total": total})

        def work():
            try:
                path = updates.download(rel, folder, progress, stop.is_set)
                res = {"state": "ready", "path": str(path)}
            except updates.Cancelled:
                res = {"state": "new"}
            except updates.NoRoom:
                res = {"state": "error", "why": "room"}
            except Exception as e:
                self.bus.log.emit(f"⚠ mise à jour : {e}")
                res = {"state": "error", "why": "file"}
            self.bus.update.emit(res)
        threading.Thread(target=work, daemon=True, name="telechargement").start()

    def _cancel_download(self):
        if self._up.get("stop"):
            self._up["stop"].set()

    def _quit_and_install(self):
        path = Path(self._up.get("path") or "")
        if not path.is_file():                          # déplacé ou supprimé entre-temps
            self._on_update({"state": "new"})
            return
        if self._up_dlg is not None:
            self._up_dlg.close()
        self._install = path
        self.close()                                    # confirmation habituelle si la musique joue

    def _open_installer(self):
        """Appelé quand la fenêtre se ferme pour de bon."""
        self._cancel_download()
        if self._install is not None:
            try:
                updates.open_installer(self._install)
            except Exception:
                sys.excepthook(*sys.exc_info())
