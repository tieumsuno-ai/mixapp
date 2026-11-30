import os, sys, time
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
from PySide6.QtWidgets import QApplication
from mixapp import gui
app = QApplication([]); app.setStyleSheet(gui.STYLE)
w = gui.MainWindow(None); w.resize(1440, 860); w.show()
def pump(s):
    t = time.time() + s
    while time.time() < t:
        app.processEvents(); time.sleep(0.01)
pump(3)
while w._analysis_running: pump(0.5)
for i in range(w.playlist_list.count()):
    if "Soirée Disco" in w.playlist_list.item(i).text(): w.playlist_list.setCurrentRow(i)
pump(1); w.table.selectRow(0); w.play_from_selection(); pump(2)
t0 = time.time(); last = None
logs = []
eng = w.engine
while time.time() - t0 < float(sys.argv[1]):
    pump(1)
    st = eng.deck_state() or {}
    cur = (st.get("a") or {}).get("title") if isinstance(st.get("a"), dict) else None
    tr = eng.transition_state()
    msg = f"{time.time()-t0:5.0f}s  {w.now_title.text()[:28]:28s} {w.pos_label.text():>6} trans={'oui' if tr else 'non'}  hl_connus={sum(1 for r in w.shown_rows if w.hl_known(r,'on') is not None)}/{len(w.shown_rows)}  file_hl={len(w._hl_queue)}  {w.transition_label.text()[:50]}"
    if int(time.time()-t0) % 5 == 0: print(msg, flush=True)
print("journal:", [l for l in getattr(w, "_log_lines", [])][-8:])
os._exit(0)
