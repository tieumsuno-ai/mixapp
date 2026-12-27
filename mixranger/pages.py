"""Pages « Contrôle IA » et « Listes clients »."""
from __future__ import annotations
import os
import subprocess
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QInputDialog, QLabel, QLineEdit,
                               QPlainTextEdit, QProgressBar, QVBoxLayout)

from . import ai, audio, classify, control, lists, names, online, plan, scan

FIELD = dict(control.FIELDS)
FUVI = "https://music.fuvi-clan.com"


class ControlPage:
    def p_control(self):
        from .gui import Table, btn, lab, row
        w, v, _ = self.page("Contrôle", "Années, styles et noms vérifiés un par un. Rien ne change sans ton accord. "
                            "Seuls les noms et les étiquettes sont envoyés, jamais le son.")
        self.c_net = QCheckBox("Comparer aux catalogues en ligne (gratuit)")
        self.c_net.setChecked(True)
        self.c_ai = QCheckBox("Faire contrôler par l'IA Claude")
        self.c_model = QComboBox()
        for n, m in ai.MODELS.items():
            self.c_model.addItem(n, m)
        self.c_scope = QComboBox()
        self.c_scope.addItems(["Toute la bibliothèque", "Seulement les morceaux douteux"])
        self.c_est = lab("", "dim")
        self.c_go = btn("Contrôler", self.c_start, "primary")
        self.c_stop = btn("Arrêter", self.cancel)
        self.c_bar, self.c_status = QProgressBar(textVisible=False), lab("", "dim")
        for x in (self.c_stop, self.c_bar):
            x.hide()
        self.c_ai.toggled.connect(self.c_ai_on)
        for x in (self.c_model, self.c_scope):
            x.activated.connect(lambda *_: self.c_estimate())
        self.c_net.toggled.connect(lambda *_: self.c_estimate())
        v.addWidget(self.card(row(self.c_net, None, self.c_scope), row(self.c_ai, self.c_model, btn("Clé…", self.c_key), None), self.c_est,
                              row(self.c_go, self.c_stop, None, btn("Sans clé : fichier pour Claude", self.c_export,
                                  tip="Enregistre un fichier CSV à joindre à une conversation Claude"), btn("Reprendre le fichier corrigé", self.c_import)),
                              self.c_bar, self.c_status))
        self.c_rows = []
        self.ct = Table([("", lambda p: "", "on"), ("Morceau", lambda p: f"{p['tr']['new_artist'] or '?'} - {p['tr']['new_title']}", None),
                         ("Champ", lambda p: FIELD[p["field"]], None), ("Actuel", lambda p: str(p["old"] or "(vide)"), None),
                         ("Proposé", lambda p: str(p["new"]), "new"), ("Confiance", lambda p: {"sure": "Sûre"}.get(p["conf"], p["conf"].capitalize()), None),
                         ("Pourquoi", lambda p: p["why"], None)], [34, 250, 70, 150, 160, 86, 0], lambda p: self.play(p and p["tr"]))
        self.ct.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.ct.m.edited.connect(lambda *_: self.c_count())
        self.c_filter = QComboBox()
        self.c_filter.addItems(["Tous les champs"] + list(FIELD.values()))
        self.c_filter.activated.connect(self.c_filtered)
        v.addLayout(row(self.c_filter, btn("Tout cocher", lambda: self.c_check(True)), btn("Tout décocher", lambda: self.c_check(False)), None,
                        btn("Écouter  ▶", lambda: self.play((self.ct.selected() or [{"tr": None}])[0]["tr"]), tip="Barre d'espace")))
        v.addWidget(self.ct, 1)
        self.c_foot = lab("", "dim")
        self.c_apply = btn("Accepter les corrections cochées", self.c_accept, "primary")
        v.addLayout(row(self.c_foot, self.c_apply, btn("Continuer  →", lambda: self.go(3)), stretch=self.c_foot))
        return w

    # ---- réglages
    def c_key(self):
        from .gui import btn, lab, row
        q = QDialog(self)
        q.setWindowTitle("Clé de l'IA")
        q.resize(560, 230)
        v = QVBoxLayout(q)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(12)
        v.addWidget(lab("Brancher l'IA Claude", "h2"))
        v.addWidget(lab("Il faut une clé d'accès du site Claude Console (platform.claude.com). C'est un compte prépayé, facturé à l'usage et "
                        "séparé de l'abonnement Claude. La clé reste dans le trousseau de ton Mac.", "dim"))
        e = QLineEdit(ai.load_key(), placeholderText="Colle ta clé ici", echoMode=QLineEdit.Password)
        v.addWidget(e)

        def ok():
            k = e.text().strip()
            if k and not k.startswith("sk-ant-"):
                return self.say("Cette clé ne ressemble pas à une clé Claude", "Elle commence normalement par « sk-ant- ».")
            if not ai.save_key(k) and k:
                self.say("Clé gardée pour cette fois", "Le trousseau du Mac n'a pas accepté la clé. Il faudra la recoller au prochain lancement.")
            q.accept()
        v.addLayout(row(btn("Obtenir une clé", lambda: QDesktopServices.openUrl(QUrl("https://platform.claude.com/settings/keys"))), None,
                        btn("Annuler", q.reject), btn("Enregistrer", ok, "primary")))
        q.exec()
        self.c_ai.setChecked(bool(ai.load_key()))
        self.c_estimate()

    def c_ai_on(self, on):
        if on and not ai.load_key():
            self.c_ai.setChecked(False)
            return self.c_key()
        self.c_estimate()

    def c_tracks(self):
        K = [t for t in self.kept() if not t["error"]]
        if self.c_scope.currentIndex() == 1:
            K = [t for t in K if not t["new_artist"] or not t["year"] or classify.style(t) in (None, "Pop") or not t["artist"] or not t["title"]]
        return K

    def c_estimate(self):
        if not self.T:
            return
        n = len(self.c_tracks())
        s = []
        if self.c_net.isChecked():
            m = n * 1.4 / 60
            s.append(f"catalogues : environ {max(1, round(m))} min" if m < 90 else f"catalogues : environ {m / 60:.1f} h".replace(".", ","))
        if self.c_ai.isChecked():
            c = ai.estimate(self.c_model.currentData(), n)
            s.append("IA : moins de 0,10 $" if c < .1 else f"IA : environ {c:.2f} $".replace(".", ","))
        self.c_est.setText(f"{n} morceaux. " + (s[0][0].upper() + ", ".join(s)[1:] + ". Déjà vérifiés : ni temps ni frais en plus." if s else "Coche au moins un contrôle."))
        self.c_go.setEnabled(bool(s) and not self.job)

    def fill_control(self):
        if ai._mem["k"]:
            self.c_ai.setChecked(True)
        self.c_estimate()
        self.c_count()

    # ---- contrôle
    def c_start(self):
        if self.job or not self.T:
            return
        T, net, model = self.c_tracks(), self.c_net.isChecked(), self.c_model.currentData() if self.c_ai.isChecked() else None
        self.run(lambda j: control.run(j, self.cache, T, net, model), self.c_done)

    def c_done(self, r):
        rows, notes, cost = r
        self.c_set(rows)
        n = sum(p["on"] for p in rows)
        txt = f"{len(rows)} corrections proposées, dont {n} sûres, déjà cochées." if rows else "Aucune erreur trouvée."
        if cost:
            txt += f"<br>Coût de l'IA : {cost:.2f} $.".replace(".", ",", 1) if cost >= .01 else "<br>Coût de l'IA : moins de 0,01 $."
        self.say("Contrôle terminé" if not notes else "Contrôle incomplet", txt + "".join(f"<br><br>{x}" for x in notes))

    def c_set(self, rows):
        self.c_rows = rows
        self.ct.m.set(rows)
        self.c_filtered()

    def c_filtered(self, *_):
        f = self.c_filter.currentText()
        self.ct.p.only = None if self.c_filter.currentIndex() == 0 else (lambda p: FIELD[p["field"]] == f)
        self.ct.p.refresh()
        self.c_count()

    def c_check(self, on):
        for i in range(self.ct.p.rowCount()):
            self.ct.m.rows[self.ct.p.mapToSource(self.ct.p.index(i, 0)).row()]["on"] = on
        self.ct.viewport().update()
        self.c_count()

    def c_count(self):
        n = sum(p["on"] for p in self.c_rows)
        self.c_apply.setEnabled(n > 0)
        self.c_foot.setText(f"{n} cochées sur {len(self.c_rows)}. Les lignes à faible confiance sont à vérifier à l'oreille." if self.c_rows else
                            "Les corrections proposées s'afficheront ici.")

    def set_fix(self, t, fix):
        """Retient une correction. Elle survit à un déplacement, un renommage et une nouvelle analyse."""
        for x in self.T:
            if x["audio_id"] == t["audio_id"]:
                scan.apply_fix(x, fix)
        self.cache.write("fix", t["audio_id"], t["fix"])

    def c_accept(self):
        ok = [p for p in self.c_rows if p["on"]]
        for p in ok:
            new = p["new"]
            if p["field"] == "year":
                new = online._year(new)
            if new:
                self.set_fix(p["tr"], {p["field"]: new})
        self.c_set([p for p in self.c_rows if not p["on"]])
        if any(p["field"] in ("artist", "title") for p in ok):
            self.redupe()
        else:
            self.update_counts()
        self.c_foot.setText(f"{len(ok)} corrections retenues. Elles seront écrites dans les fichiers à l'étape « Appliquer ».")

    # ---- sans clé
    def c_export(self):
        p, _ = QFileDialog.getSaveFileName(self, "Fichier pour Claude", str(Path.home() / "Desktop" / "MixRanger a controler.csv"), "CSV (*.csv)")
        if not p:
            return
        try:
            control.export(p, self.c_tracks())
        except OSError as e:
            return self.say("Enregistrement impossible", str(e))
        QGuiApplication.clipboard().setText(control.PROMPT)
        self.say("Fichier prêt", "Ouvre Claude, joins ce fichier et colle le message : je viens de le copier pour toi. "
                 "Enregistre le CSV corrigé, puis clique sur « Reprendre le fichier corrigé ».")

    def c_import(self):
        p, _ = QFileDialog.getOpenFileName(self, "Fichier corrigé", str(Path.home() / "Downloads"), "CSV (*.csv *.txt)")
        if p:
            try:
                rows = control.import_csv(p, self.T)
            except (OSError, ValueError) as e:
                return self.say("Fichier non reconnu", str(e))
            self.c_set(rows)
            self.say("Fichier repris", f"{len(rows)} corrections à valider.")


class ListPage:
    def p_lists(self):
        from .gui import Table, btn, lab, row
        w, v, _ = self.page("Listes clients", "Compare la playlist d'un client à ta musique : ce que tu as, ce qui est à vérifier, ce qu'il te manque.")
        self.L = lists.load()
        self.l_res = []
        self.l_pick = QComboBox()
        self.l_pick.setMinimumWidth(240)
        self.l_pick.activated.connect(lambda *_: self.fill_lists())
        v.addLayout(row(btn("Nouvelle liste", self.l_new, "primary"), self.l_pick, btn("Supprimer", self.l_del), None))
        self.l_sum = lab("", "h2")
        self.l_show = QComboBox()
        self.l_show.addItems(["Tout afficher", lists.HAVE, lists.MAYBE, lists.MISS])
        self.l_show.activated.connect(self.l_filter)
        v.addLayout(row(self.l_sum, self.l_show, stretch=self.l_sum))
        self.lt = Table([("Verdict", lambda r: r["v"], None), ("Artiste", lambda r: r["x"]["artist"], None), ("Titre", lambda r: r["x"]["title"], None),
                         ("Mon fichier", lambda r: f"{r['t']['new_artist']} - {r['t']['new_title']}" if r["t"] else "", None),
                         ("Pourquoi", lambda r: r["why"], None)], [90, 170, 220, 0, 190], self.l_play)
        v.addWidget(self.lt, 1)
        v.addLayout(row(btn("Écouter  ▶", lambda: self.l_play((self.lt.selected() or [None])[0]), tip="Ton fichier, ou un extrait de 30 secondes s'il te manque"),
                        btn("C'est le bon", lambda: self.l_choose(True)), btn("Je ne l'ai pas", lambda: self.l_choose(False)), None,
                        btn("Copier les manquants", self.l_copy)))
        self.l_fuvi = btn("Chercher sur FuviClan", self.l_hunt)
        v.addLayout(row(self.l_fuvi, None, btn("Dossier de soirée", self.l_folder, tip="Copies numérotées dans l'ordre : une playlist pour MixApp"),
                        btn("Créer la crate Serato", self.l_crate, "primary")))
        self.l_bar, self.l_status = QProgressBar(textVisible=False), lab("", "dim")
        self.l_bar.hide()
        v.addWidget(self.l_bar)
        v.addWidget(self.l_status)
        self.l_combo()
        return w

    def l_combo(self, name=None):
        name = name or self.l_pick.currentText()
        self.l_pick.clear()
        self.l_pick.addItems(list(self.L["listes"]))
        if name in self.L["listes"]:
            self.l_pick.setCurrentText(name)

    def fill_lists(self, *_):
        xs = self.L["listes"].get(self.l_pick.currentText(), [])
        ix = lists.Index(self.T)
        self.l_res = [dict(x=x, v=v, t=t, why=y) for x in xs for v, t, y in [ix.compare(x, self.L["choix"])]]
        self.lt.m.set(self.l_res)
        self.l_filter()
        n = lambda k: sum(r["v"] == k for r in self.l_res)
        self.l_sum.setText(f"{n(lists.HAVE)} que j'ai, {n(lists.MAYBE)} à vérifier, {n(lists.MISS)} à trouver" if xs else
                           "Ajoute la playlist d'un client pour commencer.")
        self.l_fuvi.setEnabled(n(lists.MISS) > 0)

    def l_filter(self, *_):
        k = self.l_show.currentText()
        self.lt.p.only = None if self.l_show.currentIndex() == 0 else (lambda r: r["v"] == k)
        self.lt.p.refresh()

    def l_new(self):
        from .gui import btn, lab, row
        q = QDialog(self)
        q.setWindowTitle("Nouvelle liste")
        q.resize(640, 520)
        v = QVBoxLayout(q)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(10)
        name = QLineEdit(placeholderText="Nom : Mariage Julie et Karim, 14 juin")
        txt = QPlainTextEdit(placeholderText="Un titre par ligne, par exemple :\nGala - Freed From Desire\n\nou un lien de playlist Deezer publique")
        use = QCheckBox("Faire lire la liste par l'IA (message en vrac, fautes de frappe)")
        use.setChecked(bool(ai.load_key()))
        use.setEnabled(bool(ai.load_key()))
        img = {}
        info = lab("", "dim")
        v.addWidget(lab("La playlist du client", "h2"))
        v.addWidget(name)
        v.addWidget(txt, 1)
        v.addWidget(use)
        v.addWidget(lab("Spotify et Apple Music : exporte la liste en CSV ou en texte, ou fais une capture d'écran si l'IA est branchée.", "dim"))
        v.addWidget(info)

        def file():
            p, _ = QFileDialog.getOpenFileName(q, "Ouvrir une playlist", str(Path.home() / "Downloads"), "Playlists (*.txt *.csv *.m3u *.m3u8 *.xml *.nml)")
            if p:
                try:
                    n, xs = lists.parse_file(p)
                except Exception as e:
                    return self.say("Fichier non lu", str(e))
                txt.setPlainText("\n".join(f"{x['artist']}\t{x['title']}" if x["artist"] else x["title"] for x in xs))
                name.setText(name.text() or n)
                use.setChecked(False)
                info.setText(f"{len(xs)} titres lus.")

        def shot():
            if not ai.load_key():
                return self.say("Il faut brancher l'IA", "Ajoute ta clé dans l'onglet Contrôle pour lire une capture d'écran.")
            p, _ = QFileDialog.getOpenFileName(q, "Capture d'écran", str(Path.home() / "Desktop"), "Images (*.png *.jpg *.jpeg *.webp)")
            if p:
                if os.path.getsize(p) > 4_500_000:
                    return self.say("Image trop lourde", "Recadre la capture sur la liste (moins de 4,5 Mo).")
                img["p"] = p
                info.setText(f"Capture : {Path(p).name}")

        def ok():
            s = txt.toPlainText().strip()
            if not s and not img:
                return self.say("La liste est vide", "Colle des titres, ouvre un fichier ou donne un lien Deezer.")
            model, smart = self.c_model.currentData(), use.isChecked()

            def work(j):
                j.tick.emit(0, 0, "Lecture de la liste…")
                if img:
                    k = "image/" + {"jpg": "jpeg"}.get(Path(img["p"]).suffix[1:].lower(), Path(img["p"]).suffix[1:].lower())
                    return ai.read_list(model, s, Path(img["p"]).read_bytes(), k)
                if s.startswith("http"):
                    host = urllib.parse.urlsplit(s.split()[0]).hostname or ""
                    if host == "deezer.com" or host.endswith((".deezer.com", "deezer.page.link")):
                        return online.deezer_playlist(s.split()[0])
                    raise ValueError("Seuls les liens Deezer se lisent directement. Pour Spotify, Apple Music ou YouTube, exporte la liste en CSV ou "
                                     "en texte, ou utilise une capture d'écran avec l'IA.")
                return ai.read_list(model, s) if smart else ("", lists.parse_text(s))

            def done(r):
                n, xs = r
                seen, keep = set(), []
                for x in xs:
                    if lists.key(x) not in seen:
                        seen.add(lists.key(x))
                        keep.append(x)
                if not keep:
                    return self.say("Aucun titre reconnu", "Vérifie que chaque ligne contient « Artiste - Titre ».")
                base = nm = (name.text().strip() or n or "Liste " + time.strftime("%d-%m-%Y"))[:80]
                i = 2
                while nm in self.L["listes"]:
                    nm, i = f"{base} ({i})", i + 1
                self.L["listes"][nm] = keep
                lists.save(self.L)
                self.l_combo(nm)
                self.fill_lists()
            q.accept()
            self.run(work, done)
        v.addLayout(row(btn("Ouvrir un fichier…", file), btn("Capture d'écran…", shot), None, btn("Annuler", q.reject), btn("Comparer", ok, "primary")))
        q.exec()

    def l_del(self):
        n = self.l_pick.currentText()
        if n and self.ask("Supprimer cette liste ?", f"« {n} » sera retirée de MixRanger. Tes morceaux ne bougent pas.", "Supprimer"):
            del self.L["listes"][n]
            lists.save(self.L)
            self.l_combo()
            self.fill_lists()

    def l_choose(self, yes):
        for r in self.lt.selected():
            if yes and r["t"]:
                self.L["choix"][lists.key(r["x"])] = r["t"]["audio_id"]
            elif not yes:
                self.L["choix"][lists.key(r["x"])] = "non"
        lists.save(self.L)
        self.fill_lists()

    def l_play(self, r):
        if not r:
            return
        if r["t"]:
            return self.play(r["t"])
        x = r["x"]
        self.l_status.setText("Recherche d'un extrait…")

        def get(j):
            u = online.preview(x["artist"], x["title"])
            if not u:
                return None
            p = Path(tempfile.gettempdir()) / "mixranger-extrait.mp3"
            p.write_bytes(online.get(u, raw=True))
            return str(p)

        def done(p):
            self.l_status.setText("" if p else "Pas d'extrait disponible pour ce titre.")
            if p:
                self.play(dict(path=p, name=f"{x['artist']} - {x['title']} (extrait)"))
        if not self.job:
            self.run(get, done)

    def l_missing(self):
        return [r["x"] for r in self.l_res if r["v"] == lists.MISS]

    def l_copy(self):
        m = self.l_missing()
        QGuiApplication.clipboard().setText("\n".join(f"{x['artist']} - {x['title']}" if x["artist"] else x["title"] for x in m))
        self.l_status.setText(f"{len(m)} titres copiés." if m else "Il ne te manque rien.")

    def l_have(self):
        """Morceaux possédés, dans l'ordre de la liste, sans répétition."""
        seen, out = set(), []
        for r in self.l_res:
            if r["v"] == lists.HAVE and r["t"]["path"] not in seen:
                seen.add(r["t"]["path"])
                out.append(r["t"])
        return out

    def l_note(self):
        n = sum(r["v"] != lists.HAVE for r in self.l_res)
        return f"<br>{n} titres à vérifier ou à trouver n'y sont pas." if n else ""

    def l_crate(self):
        T = self.l_have()
        if not T:
            return self.say("Rien à mettre dans la crate", "Aucun titre de cette liste n'est marqué « Je l'ai ».")
        name = self.l_pick.currentText()
        if not self.ask("Créer la crate Serato ?", f"« {name} » contiendra {len(T)} morceaux, dans l'ordre de la liste. "
                        "Tes crates existantes ne changent pas." + self.l_note(), "Créer"):
            return
        try:
            done = lists.write_crates(name, [t["path"] for t in T])
        except (OSError, RuntimeError) as e:
            return self.say("Crate non créée", str(e))
        self.say("Crate créée", f"« {done[0]} » apparaîtra au prochain démarrage de Serato."
                 + ("<br>Tes morceaux sont sur plusieurs disques : il y a une crate par disque." if len(done) > 1 else ""))

    def l_folder(self):
        T = self.l_have()
        if not T:
            return self.say("Rien à copier", "Aucun titre de cette liste n'est marqué « Je l'ai ».")
        name, root = self.l_pick.currentText(), self.root
        self.run(lambda j: lists.make_folder(name, T, root, lambda i, n: j.tick.emit(i, n, f"Copie : {i} sur {n}")),
                 lambda d: (self.say("Dossier prêt", f"{len(T)} morceaux numérotés dans l'ordre.{self.l_note()}"),
                            QDesktopServices.openUrl(QUrl.fromLocalFile(d))))

    def l_hunt(self):
        if self.l_missing():
            self.hunt = Hunt(self, self.l_missing())
            self.hunt.show()


class Hunt(QDialog):
    """Assistant FuviClan : prépare chaque recherche, puis reconnaît et range le fichier dès qu'il arrive."""
    def __init__(self, win, todo, folder=None):
        from .gui import btn, lab, row
        super().__init__(win)
        self.win, self.todo, self.i, self.got = win, list(todo), 0, 0
        self.folder = Path(folder or Path.home() / "Downloads")
        self.dest = Path(win.root) / "Nouveautés MixRanger"
        self.t0, self.sizes, self.seen = time.time(), {}, set()
        self.setWindowTitle("Chercher sur FuviClan")
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.resize(520, 270)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(10)
        self.n, self.what, self.st = lab("", "dim"), lab("", "h2"), lab("", "dim")
        v.addWidget(self.n)
        v.addWidget(self.what)
        v.addWidget(lab("Le titre est déjà copié : colle-le dans la recherche de FuviClan (⌘V) et télécharge la version voulue. "
                        "Je range le fichier et je passe au suivant.", "dim"))
        v.addWidget(self.st)
        v.addLayout(row(btn("Ouvrir FuviClan", lambda: QDesktopServices.openUrl(QUrl(FUVI)), "primary"), btn("Recopier", self.copy), None,
                        btn("Introuvable, suivant", self.skip)))
        self.timer = QTimer(self, interval=1500, timeout=self.look)
        try:
            self.seen = {p.name for p in self.folder.iterdir()}
            self.timer.start()
        except OSError:
            self.st.setText("Je n'ai pas accès au dossier Téléchargements. Autorise MixRanger dans Réglages Système › Confidentialité et sécurité › "
                            "Fichiers et dossiers.")
        self.show_cur()

    def show_cur(self):
        if self.i >= len(self.todo):
            self.timer.stop()
            self.n.setText("Terminé")
            self.what.setText(f"{self.got} titres ajoutés sur {len(self.todo)}")
            return
        x = self.todo[self.i]
        self.n.setText(f"Titre {self.i + 1} sur {len(self.todo)}, {self.got} déjà ajoutés")
        self.what.setText(f"{x['artist']} - {x['title']}" if x["artist"] else x["title"])
        self.copy()

    def copy(self):
        if self.i < len(self.todo):
            x = self.todo[self.i]
            QGuiApplication.clipboard().setText(f"{online.bare(x['artist'])} {online.bare(x['title'])}".strip())

    def skip(self):
        self.i += 1
        self.st.setText("")
        self.show_cur()

    def look(self):
        try:
            files = [p for p in self.folder.iterdir() if p.name not in self.seen and p.suffix.lower() in scan.EXTS and not p.name.startswith(".")]
        except OSError:
            return
        for p in files:
            try:
                s = p.stat().st_size
            except OSError:
                continue
            if not s or self.sizes.get(p.name) != s:      # encore en cours de téléchargement
                self.sizes[p.name] = s
                continue
            self.seen.add(p.name)
            self.take(p)

    def take(self, p):
        try:
            t = scan.read(str(p), str(self.folder))
        except OSError as e:
            return self.st.setText(f"{p.name} : {e}")
        if t["error"]:
            return self.st.setText(f"« {p.name} » est illisible. Télécharge-le de nouveau.")
        ix = lists.Index([t])
        left = list(range(self.i, len(self.todo))) + list(range(self.i))
        res = {k: ix.compare(self.todo[k], {})[0] for k in left if not self.todo[k].get("_ok")}
        k = next((k for k in left if res.get(k) == lists.HAVE), None)
        if k is None and res.get(self.i) == lists.MAYBE:
            k = self.i
        if k is None:
            return self.st.setText(f"« {p.name} » ne correspond à aucun titre cherché. Je l'ai laissé dans Téléchargements.")
        self.dest.mkdir(exist_ok=True)
        n = names.filename(t)
        s, e = os.path.splitext(n)
        d, j = self.dest / n, 2
        while d.exists():
            d, j = self.dest / f"{s} ({j}){e}", j + 1
        try:
            plan.copy(str(p), str(d))
        except OSError as er:
            return self.st.setText(f"Copie impossible : {er}")
        t = scan.read(str(d), self.win.root)
        self.win.T.append(t)
        x = self.todo[k]
        x_key = lists.key(x)
        self.win.L["choix"][x_key] = t["audio_id"]
        lists.save(self.win.L)
        self.todo[k] = dict(x, _ok=True)
        self.got += 1

        def deep():
            try:
                r = audio.analyze(t["path"])
                self.win.cache.put(t, r)
                t.update(r, analyzed=True)
            except Exception:
                pass
        threading.Thread(target=deep, daemon=True).start()
        self.win.fill_lists()
        self.win.update_counts()
        self.st.setText(f"Ajouté : {d.name}")
        while self.i < len(self.todo) and self.todo[self.i].get("_ok"):
            self.i += 1
        self.show_cur()

    def done(self, r):
        self.timer.stop()
        super().done(r)
