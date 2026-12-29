"""Bibliothèque : scan des dossiers, lecture des tags, playlists par dossier.

Règle : chaque dossier qui contient au moins un MP3 devient une playlist,
nommée d'après le dossier. Les morceaux sont dans l'ordre des noms de
fichiers (« 2_… » avant « 10_… »).
"""

from __future__ import annotations

import os
import re
import unicodedata
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from mutagen import MutagenError
from mutagen import File as AudioFile
from mutagen.easyid3 import EasyID3
from mutagen.mp3 import MP3

from . import db

AUDIO_EXTS = {".mp3", ".flac", ".wav", ".aif", ".aiff"}      # ce que le lecteur sait lire

# Dossiers techniques de MixRanger, de Serato et de Musique : jamais des playlists
IGNORED = re.compile(r"(\..*|_Serato_.*|_Anciens dossiers.*|_A supprimer.*|_À vérifier \(illisibles\).*|"
                     r"_Mes anciennes playlists|.*\.(musiclibrary|photoslibrary|app|band|logicx))$", re.I)

# Un dossier rangé en sous-dossiers (« Disco & Funk » › Années 70, 80…) donne aussi
# une playlist qui les réunit : « tout: » suivi du dossier.
ALL = "tout:"

# Playlists enregistrées dans l'appli (« Garder comme playlist ») : elles se
# comportent comme un dossier dont le nom commence par « liste: ».
SAVED = "liste:"
SAVED_SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_list (
    name TEXT NOT NULL, pos INTEGER NOT NULL, path TEXT NOT NULL, PRIMARY KEY (name, pos)
);
CREATE TABLE IF NOT EXISTS saved_date (name TEXT PRIMARY KEY, added REAL NOT NULL);
"""


def save_list(conn: sqlite3.Connection, name: str, paths) -> str:
    """Enregistre une playlist (jamais par-dessus une autre). Renvoie son nom."""
    conn.executescript(SAVED_SCHEMA)
    taken = {r[0] for r in conn.execute("SELECT DISTINCT name FROM saved_list")}
    base, k = name, 2
    while name in taken:
        name, k = f"{base} ({k})", k + 1
    conn.executemany("INSERT INTO saved_list VALUES (?,?,?)", [(name, i, p) for i, p in enumerate(paths)])
    conn.execute("INSERT OR REPLACE INTO saved_date VALUES (?,?)", (name, time.time()))
    conn.commit()
    return name


def delete_list(conn: sqlite3.Connection, key: str):
    """Oublie une playlist enregistrée ; les morceaux et leurs dossiers restent."""
    conn.executescript(SAVED_SCHEMA)
    conn.execute("DELETE FROM saved_list WHERE name = ?", (key[len(SAVED):],))
    conn.execute("DELETE FROM saved_date WHERE name = ?", (key[len(SAVED):],))
    conn.commit()


@dataclass
class ScanResult:
    added: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    moved: int = 0
    errors: list[str] | None = None


def _first(tags, key):
    try:
        v = tags.get(key)
        return v[0].strip() if v else None
    except Exception:
        return None


def read_tags(path: Path) -> dict:
    info = {"title": None, "artist": None, "album": None, "genre": None,
            "year": None, "track_no": None, "duration": None}
    try:
        mp3 = path.suffix.lower() == ".mp3"
        audio = MP3(path) if mp3 else AudioFile(path, easy=True)
        if audio is None:
            return info
        info["duration"] = float(audio.info.length)
    except MutagenError:
        return info
    try:
        tags = EasyID3(path) if mp3 else (audio.tags or {})
        if tags and not hasattr(tags, "valid_keys") and not mp3 and path.suffix.lower() != ".flac":
            tags = EasyID3(path)                 # WAV / AIFF : tags ID3 dans le fichier
    except MutagenError:
        tags = {}
    info["title"] = _first(tags, "title")
    info["artist"] = _first(tags, "artist")
    info["album"] = _first(tags, "album")
    info["genre"] = _first(tags, "genre")
    info["year"] = _first(tags, "date")
    tn = _first(tags, "tracknumber")
    if tn:
        try:
            info["track_no"] = int(tn.split("/")[0])
        except ValueError:
            pass
    if not info["title"]:
        info["title"] = path.stem.replace("_", " ")
    return info


def iter_audio_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        # ignorer les dossiers cachés (.Trash, .DS_Store…)
        dirnames[:] = [d for d in dirnames if not IGNORED.match(nfc(d))]
        for name in filenames:
            if not name.startswith(".") and Path(name).suffix.lower() in AUDIO_EXTS:
                yield Path(dirpath) / name


def follow_roots(conn: sqlite3.Connection, roots: list[str]) -> dict[str, str]:
    """Dossiers de musique renommés, ou dont le contenu a été remonté d'un cran.
    Un dossier disparu est retrouvé si son voisin (ou son parent) contient au moins
    la moitié de ses sous-dossiers. Renvoie {ancien: nouveau}."""
    out = {}
    folders = None
    for r in roots:
        old = Path(r)
        up = old.parent
        # disque débranché (ou emplacement disparu) : on attend son retour
        if old.is_dir() or not up.is_dir() or str(up) in ("/", "/Volumes") or up == Path(up.anchor):
            continue
        if folders is None:
            folders = [x[0] for x in conn.execute("SELECT DISTINCT folder FROM tracks")]
        n = len(old.parts)
        known = {nfc(Path(f).parts[n]) for f in folders if under(f, r, strict=True)}
        if len(known) < 2:
            continue
        cands = [d for d in _subdirs(up) if str(d) not in roots]
        if up != Path.home():
            cands.append(up)
        scores = sorted(((len(known & {nfc(d.name) for d in _subdirs(c)}), str(c)) for c in cands), reverse=True)
        if scores and scores[0][0] >= max(2, len(known) / 2) and (
                len(scores) == 1 or scores[1][0] < scores[0][0]):
            out[r] = scores[0][1]
    return out


def _subdirs(d: Path) -> list[Path]:
    try:
        return [x for x in d.iterdir() if not IGNORED.match(nfc(x.name)) and x.is_dir()]
    except OSError:
        return []


_scan_lock = threading.Lock()


def scan(conn: sqlite3.Connection, roots: list[str | Path], exclude=()) -> ScanResult:
    """Une seule lecture des dossiers à la fois (ouverture, surveillance, retour dans l'appli)."""
    with _scan_lock:
        return _scan(conn, roots, exclude)


def _scan(conn: sqlite3.Connection, roots: list[str | Path], exclude=()) -> ScanResult:
    """Synchronise la base avec le contenu des dossiers racine.
    `exclude` : playlists (dossiers) retirées par l'utilisateur, ignorées."""
    res = ScanResult(errors=[])
    conn.executescript(SAVED_SCHEMA)
    # un dossier absent (disque débranché) n'est pas un dossier vidé : on garde ses morceaux
    roots = [p for p in (Path(r).expanduser().resolve() for r in roots) if p.is_dir()]
    excl = {nfc(Path(e)) for e in exclude}
    seen: set[str] = set()

    # morceaux connus dont le fichier n'est plus là : peut-être seulement déplacés ou renommés
    lost: dict[tuple, list] = {}
    for r in conn.execute("SELECT id, path, folder, mtime, duration, analyzed_mtime, added FROM tracks "
                          "WHERE duration IS NOT NULL").fetchall():
        if not os.path.exists(r["path"]):
            lost.setdefault((round(r["mtime"], 2), round(r["duration"], 1)), []).append(r)

    for root in roots:
        for path in iter_audio_files(root):
            if nfc(path.parent) in excl:
                continue
            spath = str(path)
            seen.add(spath)
            try:
                st = path.stat()
                mtime = st.st_mtime
            except OSError as e:
                res.errors.append(f"{spath}: {e}")
                continue
            row = conn.execute("SELECT id, mtime, added FROM tracks WHERE path = ?", (spath,)).fetchone()
            if row and row["added"] is None:         # base d'une version précédente
                conn.execute("UPDATE tracks SET added = ? WHERE id = ?", (st.st_ctime, row["id"]))
            if row and abs(row["mtime"] - mtime) < 1e-6:
                res.unchanged += 1
                continue
            tags = read_tags(path)
            values = dict(path=spath, folder=str(path.parent), filename=path.name,
                          mtime=mtime, added=st.st_ctime, **tags)
            if not row and values["duration"]:
                same = lost.get((round(mtime, 2), round(values["duration"], 1)), [])
                if len(same) == 1:               # un seul candidat : c'est lui, on garde son analyse
                    old = same.pop()
                    keep = old["analyzed_mtime"] is not None and abs(old["analyzed_mtime"] - old["mtime"]) < 1e-6
                    conn.execute("UPDATE tracks SET path=?, added=COALESCE(added, ?), analyzed_mtime=? WHERE id=?",
                                 (spath, values["added"], mtime if keep else None, old["id"]))
                    conn.execute("UPDATE saved_list SET path=? WHERE path=?", (spath, old["path"]))
                    row = old
                    res.moved += 1
            if row:
                conn.execute(
                    "UPDATE tracks SET folder=:folder, filename=:filename, title=:title, "
                    "artist=:artist, album=:album, genre=:genre, year=:year, "
                    "track_no=:track_no, duration=:duration, mtime=:mtime WHERE path=:path",
                    values)
                values["id"] = row["id"]
                res.updated += 1
            else:
                cur = conn.execute(
                    "INSERT INTO tracks(path, folder, filename, title, artist, album, genre, "
                    "year, track_no, duration, mtime, added) VALUES (:path, :folder, :filename, "
                    ":title, :artist, :album, :genre, :year, :track_no, :duration, :mtime, :added)",
                    values)
                values["id"] = cur.lastrowid
                res.added += 1
            db.fts_upsert(conn, values)

    # Supprimer les morceaux disparus (seulement sous les racines scannées)
    for row in conn.execute("SELECT id, path FROM tracks").fetchall():
        p = Path(row["path"])
        under_root = any(p.is_relative_to(r) for r in roots)
        if under_root and row["path"] not in seen and next(r for r in roots if p.is_relative_to(r)).is_dir():
            conn.execute("DELETE FROM tracks WHERE id = ?", (row["id"],))
            db.fts_delete(conn, row["id"])
            res.removed += 1

    conn.commit()
    return res


def playlists(conn: sqlite3.Connection, roots=()) -> list[dict]:
    """Une playlist par dossier contenant de la musique, plus une playlist « tout »
    pour chaque dossier (juste sous une racine) rangé en plusieurs sous-dossiers."""
    rows = conn.execute(
        "SELECT folder, COUNT(*) AS n, SUM(duration) AS total, "
        "SUM(analyzed_mtime IS NOT NULL) AS analyzed, MAX(added) AS added "
        "FROM tracks GROUP BY folder ORDER BY folder COLLATE NOCASE").fetchall()
    out = [dict(name=Path(r["folder"]).name, folder=r["folder"], count=r["n"],
                duration=r["total"] or 0, analyzed=r["analyzed"], added=r["added"] or 0) for r in rows]
    groups: dict[str, list] = {}
    for p in out:
        for r in roots:
            if under(p["folder"], r, strict=True):
                n = len(Path(nfc(r)).parts) + 1
                groups.setdefault(str(Path(*Path(p["folder"]).parts[:n])), []).append(p)
                break
    out += [dict(name=Path(g).name, folder=ALL + g, count=sum(p["count"] for p in ps),
                 duration=sum(p["duration"] for p in ps), analyzed=sum(p["analyzed"] or 0 for p in ps),
                 added=max(p["added"] for p in ps)) for g, ps in groups.items() if len(ps) > 1]
    conn.executescript(SAVED_SCHEMA)
    out += [dict(name=r["name"], folder=SAVED + r["name"], count=r["n"], duration=r["total"] or 0,
                 analyzed=r["analyzed"], added=r["added"] or 0) for r in conn.execute(
        "SELECT s.name, COUNT(*) AS n, SUM(t.duration) AS total, SUM(t.analyzed_mtime IS NOT NULL) AS analyzed, "
        "COALESCE((SELECT d.added FROM saved_date d WHERE d.name = s.name), MAX(t.added)) AS added "
        "FROM saved_list s JOIN tracks t ON t.path = s.path GROUP BY s.name ORDER BY s.name COLLATE NOCASE")]
    return out


def plain(s: str) -> str:
    """Sans accents ni majuscules : « Été » = « ete »."""
    s = unicodedata.normalize("NFKD", str(s or "")).casefold()
    return "".join(ch for ch in s if not unicodedata.combining(ch))


# tris de la colonne des playlists : (clé, texte du menu)
SORTS = (("nom", "Nom A → Z"), ("nom-", "Nom Z → A"),
         ("date-", "Plus récentes"), ("date", "Plus anciennes"),
         ("nombre-", "Plus de morceaux"), ("nombre", "Moins de morceaux"))


def sort_playlists(pls: list[dict], how: str, name=lambda p: p["name"]) -> list[dict]:
    """Trie les playlists ; à égalité, toujours par nom."""
    pls = sorted(pls, key=lambda p: _natural_key(plain(name(p))), reverse=how == "nom-")
    if how.startswith("date"):
        pls.sort(key=lambda p: p.get("added") or 0, reverse=how.endswith("-"))
    elif how.startswith("nombre"):
        pls.sort(key=lambda p: p["count"], reverse=how.endswith("-"))
    return pls


def _natural_key(name: str):
    """« 2_titre » avant « 10_titre » ; sans tenir compte des majuscules."""
    import re
    return [int(t) if t.isdigit() else t.casefold() for t in re.split(r"(\d+)", name)]


def playlist_tracks(conn: sqlite3.Connection, folder: str) -> list[sqlite3.Row]:
    """Morceaux d'une playlist, dans l'ordre des noms de fichiers (01_, 02_…).

    Le numéro de piste des tags vient souvent de l'album d'origine et ne
    reflète pas l'ordre voulu dans le dossier : on ne l'utilise pas.
    """
    if folder.startswith(SAVED):
        conn.executescript(SAVED_SCHEMA)
        return conn.execute("SELECT t.* FROM saved_list s JOIN tracks t ON t.path = s.path "
                            "WHERE s.name = ? ORDER BY s.pos", (folder[len(SAVED):],)).fetchall()
    if folder.startswith(ALL):
        base = folder[len(ALL):]
        rows = [r for r in conn.execute("SELECT * FROM tracks WHERE folder = ? OR substr(folder, 1, ?) = ?",
                                        (base, len(base) + 1, base + os.sep))]
        return sorted(rows, key=lambda r: (_natural_key(r["folder"]), _natural_key(r["filename"])))
    rows = conn.execute("SELECT * FROM tracks WHERE folder = ?", (folder,)).fetchall()
    return sorted(rows, key=lambda r: _natural_key(r["filename"]))


def members(conn: sqlite3.Connection, folder: str) -> list[str]:
    """Vrais dossiers derrière une playlist « tout » (ou le dossier lui-même)."""
    return sorted({r["folder"] for r in playlist_tracks(conn, folder)}) if folder.startswith(ALL) else [folder]


def visible_tracks(conn: sqlite3.Connection, folder: str, hidden: dict) -> list[sqlite3.Row]:
    """Morceaux d'une playlist sans les doublons masqués, y compris ceux masqués dans un sous-dossier."""
    own = set(hidden.get(folder, []))
    many = folder.startswith(ALL)
    sets = {f: set(ps) for f, ps in hidden.items()} if many else {}
    return [r for r in playlist_tracks(conn, folder)
            if r["path"] not in own and not (many and r["path"] in sets.get(r["folder"], ()))]


def nfc(p) -> str:
    """Chemin sous une forme unique : macOS peut écrire « é » de deux façons
    (lettre accentuée, ou lettre + accent) ; sans ça, deux chemins identiques à
    l'écran ne sont pas reconnus comme le même dossier."""
    return unicodedata.normalize("NFC", str(p))


def under(child, parent, strict=False) -> bool:
    """`child` est-il `parent` ou un de ses sous-dossiers ?"""
    c, p = Path(nfc(child)), Path(nfc(parent))
    return (not strict and c == p) or p in c.parents


def forget(conn: sqlite3.Connection, folder: str | Path, recursive: bool) -> list[dict]:
    """Retire de la base les morceaux d'un dossier (et de ses sous-dossiers si
    `recursive`). Ne touche à aucun fichier. Renvoie les morceaux retirés."""
    gone = []
    for row in conn.execute("SELECT id, path, folder, mtime FROM tracks").fetchall():
        f = row["folder"]
        if nfc(f) == nfc(folder) or (recursive and under(f, folder, strict=True)):
            conn.execute("DELETE FROM tracks WHERE id = ?", (row["id"],))
            db.fts_delete(conn, row["id"])
            gone.append(dict(row))
    conn.commit()
    return gone


def watch(conn_factory, roots: list[str | Path], on_change=None, exclude=lambda: ()):
    """Surveille les dossiers et relance un scan à chaque changement.

    Nécessite le paquet optionnel `watchdog`. Les événements sont regroupés
    (attente de 2 s sans changement) pour ne pas rescanner pendant une copie.
    Renvoie l'observer (appeler .stop() pour arrêter).
    """
    from watchdog.events import FileSystemEventHandler
    from watchdog.observers import Observer

    RELEVANT = {"created", "deleted", "moved", "modified"}

    class Handler(FileSystemEventHandler):
        def __init__(self):
            self._timer = None
            self._first = 0.0
            self._tlock = threading.Lock()
            self._lock = threading.Lock()

        def on_any_event(self, event):
            # Ignorer les simples lectures (ouverture / fermeture de fichier)
            if event.event_type not in RELEVANT:
                return
            paths = [event.src_path, getattr(event, "dest_path", "") or ""]
            if not event.is_directory and not any(
                    Path(p).suffix.lower() in AUDIO_EXTS for p in paths if p):
                return
            if event.is_directory and event.event_type == "modified":
                return
            with self._tlock:
                now = time.monotonic()
                if self._timer:
                    self._timer.cancel()
                else:
                    self._first = now
                # longue copie : on montre l'avancée toutes les 20 s sans attendre la fin
                self._timer = threading.Timer(min(2.0, max(0.1, self._first + 20 - now)), self._rescan)
                self._timer.daemon = True
                self._timer.start()

        def _rescan(self):
            with self._tlock:
                self._timer = None
            with self._lock:  # jamais deux scans / analyses en même temps
                conn = conn_factory()
                try:
                    res = scan(conn, roots, exclude())
                finally:
                    conn.close()
                if on_change and (res.added or res.updated or res.removed):
                    on_change(res)

    observer = Observer()
    handler = Handler()
    for r in roots:
        observer.schedule(handler, str(Path(r).expanduser()), recursive=True)
    observer.start()
    return observer
