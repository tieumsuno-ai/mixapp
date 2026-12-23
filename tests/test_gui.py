"""Parcours complet dans la vraie fenêtre, avec captures."""
import os, sys, shutil, tempfile
from pathlib import Path
W = Path(tempfile.mkdtemp()); os.environ["MIXRANGER_DATA"] = str(W / "d"); os.environ["XDG_DATA_HOME"] = str(W / "x"); (W / "x").mkdir()
OUT = Path(sys.argv[2]); OUT.mkdir(exist_ok=True); R = W / "MP3 Macbook"; shutil.copytree(sys.argv[1], R)
from PySide6.QtWidgets import QApplication; from PySide6.QtGui import QFontDatabase, QDesktopServices; from PySide6.QtCore import Qt
from mixranger import gui, scan, plan
app = QApplication([]); app.setStyle("Fusion")
for f in (Path(gui.__file__).parent / "fonts").glob("*.otf"): QFontDatabase.addApplicationFont(str(f))
app.setStyleSheet(gui.css()); said = []
gui.Win.say = lambda s, a, b, d=None: said.append((a, b, d)); gui.Win.ask = lambda s, a, b, y: said.append((a, b)) or True
QDesktopServices.openUrl = lambda u: True
w = gui.Win(); w.path.setText(str(R)); w.show()
def shot(n): app.processEvents(); app.processEvents(); w.grab().save(str(OUT / f"{n}.png"))
def wait():
    while w.job: app.processEvents()
    app.processEvents()
shot("0"); w.start(); wait(); shot("1")
n0 = len(w.T); print(n0, "morceaux", len(w.groups), "groupes", said)
for i in range(1, 6): w.go(i); shot(str(i + 1))
w.go(1); it = w.tree.topLevelItem(0).child(1); w.tree.setCurrentItem(it); p = w.d_cur()["path"]; w.keep_this(); assert w.groups[0]["rows"][0]["path"] == p
w.go(3); w.fs.selectAll(); w.dest.setCurrentText("Slows/Années 80"); w.move_sel(); assert "Slows/Années 80" in w.byf
w.scheme.setCurrentIndex(4); w.scheme_changed(); wait(); assert w.num.isChecked()
w.scheme.setCurrentIndex(0); w.scheme_changed(); wait()
w.go(5); w.apply(); wait(); print(said[-1]); d = next(W.glob("MixRanger*")); print(len(list(d.rglob("*.mp3"))), "copiés")
before = sorted(str(x.relative_to(R)) for x in R.rglob("*.mp3"))
w.m_in.setChecked(True); w.apply(); wait(); print(said[-1]); assert sorted(str(x.relative_to(R)) for x in R.rglob("*.mp3")) != before
shot("7"); w.undo(); wait(); print(said[-1]); assert sorted(str(x.relative_to(R)) for x in R.rglob("*.mp3")) == before
w.start(); wait(); w.m_dup.setChecked(True); w.go(5); w.apply(); wait(); print(said[-1]); w.undo(); wait()
assert sorted(str(x.relative_to(R)) for x in R.rglob("*.mp3")) == before
w.close(); print("INTERFACE OK"); shutil.rmtree(W)
