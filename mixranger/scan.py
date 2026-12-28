"""Lecture des fichiers et des tags, avec mémoire des analyses déjà faites."""
from __future__ import annotations
import base64
import hashlib
import json
import os
import pickle
import re
import sqlite3
import sys
import threading
from pathlib import Path

import mutagen
from mutagen.id3 import ID3
from .names import nfc, propose

EXTS = {".mp3", ".m4a", ".aac", ".wav", ".aif", ".aiff", ".flac"}
SOUND = {".mp3", ".wav", ".aif", ".aiff", ".flac"}      # formats dont on sait analyser le son
SKIP = re.compile(r"^(\..*|_Serato_.*|.*\.(musiclibrary|photoslibrary|app|band|logicx)|"
                  r"_Doublons.*|_Anciens dossiers.*|_A supprimer.*|MixRanger \d{4}-.*|Soirées MixRanger)$", re.I)


def data_dir() -> Path:
    if os.environ.get("MIXRANGER_DATA"):
        d = Path(os.environ["MIXRANGER_DATA"])
    elif sys.platform == "darwin":
        d = Path.home() / "Library/Application Support/MixRanger"
    else:
        d = Path(os.environ.get("APPDATA") or Path.home() / ".local/share") / "MixRanger"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Cache:
    """Résultats d'analyse par contenu sonore : renommer ou déplacer un fichier ne fait rien perdre."""
    V = 1

    def __init__(self):
        self.c = sqlite3.connect(data_dir() / "analyses.db", check_same_thread=False)
        self.lock = threading.Lock()
        for t in ("a", "fix", "net"):                     # analyses, corrections, réponses en ligne
            self.c.execute(f"CREATE TABLE IF NOT EXISTS {t} (k TEXT PRIMARY KEY, v BLOB)")

    def key(self, tr):
        return f"{self.V}|{tr['audio_id']}"

    def get(self, tr):
        with self.lock:
            r = self.c.execute("SELECT v FROM a WHERE k=?", (self.key(tr),)).fetchone()
        try:
            return pickle.loads(r[0]) if r else None
        except Exception:
            return None

    def put(self, tr, v):
        with self.lock:
            self.c.execute("REPLACE INTO a VALUES (?,?)", (self.key(tr), pickle.dumps(v)))
            self.c.commit()


    def read(self, table, k):
        with self.lock:
            r = self.c.execute(f"SELECT v FROM {table} WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else None

    def write(self, table, k, v):
        with self.lock:
            self.c.execute(f"REPLACE INTO {table} VALUES (?,?)", (k, json.dumps(v, ensure_ascii=False)))
            self.c.commit()


def apply_fix(tr, fix):
    """Pose des corrections (artiste, titre, année, style) sur un morceau, sans toucher au fichier."""
    f = tr.setdefault("fix", {})
    f.update({k: v for k, v in fix.items() if v})
    tr["new_artist"] = f.get("artist") or tr["new_artist"]
    tr["new_title"] = f.get("title") or tr["new_title"]
    tr["year"] = f.get("year") or tr["year"]


def audio_span(path: str):
    """Début et fin de la partie sonore d'un MP3 (sans les tags)."""
    size = os.path.getsize(path)
    a, b = 0, size
    with open(path, "rb") as f:
        while True:
            f.seek(a)
            h = f.read(10)
            if len(h) == 10 and h[:3] == b"ID3" and max(h[6:10]) < 128:
                a += 10 + (h[6] << 21 | h[7] << 14 | h[8] << 7 | h[9]) + (10 if h[5] & 16 else 0)
            else:
                break
        if size - a > 128:
            f.seek(size - 128)
            if f.read(3) == b"TAG":
                b -= 128
    return min(a, b), b


def audio_id(path: str, full=False) -> str:
    """Identifiant du contenu sonore. Rapide : 3 extraits ; full : tout le son."""
    a, b = audio_span(path) if path.lower().endswith(".mp3") else (0, os.path.getsize(path))
    h = hashlib.sha1(str(b - a).encode())
    with open(path, "rb") as f:
        if full:
            f.seek(a)
            left = b - a
            while left > 0:
                d = f.read(min(1 << 20, left))
                if not d:
                    break
                h.update(d)
                left -= len(d)
        else:
            for p in (a, (a + b) // 2, max(a, b - 65536)):
                f.seek(p)
                h.update(f.read(min(65536, b - p)))
    return h.hexdigest()


def serato_cues(tags) -> int:
    """Nombre de points cue Serato enregistrés dans le fichier."""
    try:
        for g in tags.getall("GEOB"):
            if g.desc == "Serato Markers2":
                raw = re.sub(rb"[^A-Za-z0-9+/]", b"", g.data[2:].split(b"\0")[0])
                raw = raw[:len(raw) // 4 * 4] if len(raw) % 4 == 1 else raw + b"=" * (-len(raw) % 4)
                return base64.b64decode(raw).count(b"CUE\0")
    except Exception:
        pass
    return 0


def _num(v):
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m[0].replace(",", ".")) if m else None


def read(path: str, root: str) -> dict:
    p = Path(path)
    st = p.stat()
    rel = os.path.relpath(p.parent, root)
    tr = dict(path=path, stem=nfc(p.stem), ext=p.suffix, size=st.st_size, mtime=st.st_mtime,
              folder="" if rel == "." else nfc(rel).replace(os.sep, "/"),
              artist="", title="", album="", genre="", year=None, track_no=None, duration=0.0, kbps=0,
              tag_bpm=None, tag_key="", cues=0, serato=False, error=None, bpm=None, camelot=None, key=None,
              loud=None, cutoff=None, env=None, silence_start=None, silence_end=None, analyzed=False)
    try:
        f = mutagen.File(path, easy=True)
        if f is None:
            raise ValueError("format non reconnu")
        tr["duration"] = float(getattr(f.info, "length", 0) or 0)
        br = getattr(f.info, "bitrate", 0) or 0
        tr["kbps"] = int(round(br / 1000)) if br else int(st.st_size * 8 / 1000 / max(tr["duration"], 1))
        g = lambda k: nfc(str((f.tags or {}).get(k, [""])[0])).strip() if f.tags and k in f.tags else ""
        for k in ("artist", "title", "album", "genre"):
            try:
                tr[k] = g(k)
            except Exception:
                pass
        for k in ("originaldate", "date"):
            try:
                y = re.search(r"(19[2-9]\d|20[0-4]\d)", g(k))
            except Exception:
                y = None
            if y:
                tr["year"] = int(y[1])
                break
        try:
            tr["track_no"] = int(_num(g("tracknumber")) or 0) or None
            tr["tag_bpm"] = _num(g("bpm"))
        except Exception:
            pass
    except Exception as e:
        tr["error"] = f"illisible ({e})"
    if p.suffix.lower() == ".mp3":
        try:
            t = ID3(path)
            tr["cues"] = serato_cues(t)
            tr["serato"] = any(k.startswith("GEOB:Serato") for k in t)
            tr["tag_key"] = str(t.get("TKEY", ""))
        except Exception:
            pass
    tr["audio_id"] = audio_id(path)
    tr["new_artist"], tr["new_title"], tr["num"] = propose(tr["artist"], tr["title"], tr["stem"], tr["track_no"])
    return tr


def find(root: str) -> list[str]:
    out = []
    for d, subs, files in os.walk(root):
        subs[:] = sorted(s for s in subs if not SKIP.match(s))
        out += [os.path.join(d, f) for f in sorted(files)
                if os.path.splitext(f)[1].lower() in EXTS and not f.startswith(".")]
    return out
