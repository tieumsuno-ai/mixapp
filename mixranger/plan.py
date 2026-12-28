"""Application du rangement : copie propre ou rangement sur place, avec journal pour tout annuler."""
from __future__ import annotations
import ctypes
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

from mutagen import id3
from mutagen.id3 import ID3, ID3NoHeaderError
from . import classify, names
from .scan import EXTS, SKIP, data_dir



def fold(p: str) -> str:
    return names.nfc(p).casefold()


def build(tracks, removed: set, scheme, fmt="{at}", keep_number=False, rename=True) -> list[dict]:
    """Liste des opérations : {tr, dir, name}. Aucun nom en double, même sans tenir compte des majuscules."""
    used, ops = set(), []
    for t in tracks:
        if t["path"] in removed:
            continue
        d = classify.clean_folder(classify.folder(t, scheme))
        n = names.safe(t["name_user"]) + t["ext"].lower() if t.get("name_user") else \
            names.filename(t, fmt, keep_number) if rename else names.nfc(os.path.basename(t["path"]))
        s, e = os.path.splitext(n)
        k = 2
        while fold(f"{d}/{n}") in used:
            n, k = f"{s} ({k}){e}", k + 1
        used.add(fold(f"{d}/{n}"))
        ops.append(dict(tr=t, dir=d, name=n))
    return ops


def serato_running() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        return subprocess.run(["pgrep", "-if", r"/Serato (DJ|Studio)[^/]*\.app/"],
                              capture_output=True, timeout=5).returncode == 0
    except Exception:
        return False


def copy(src, dst):
    """Copie instantanée et sans place perdue sur Mac (clone APFS), copie normale sinon."""
    if sys.platform == "darwin":
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            if libc.clonefile(os.fsencode(src), os.fsencode(dst), 0) == 0:
                return
        except Exception:
            pass
    tmp = dst + ".part"
    try:
        shutil.copy2(src, tmp)
        if os.path.getsize(tmp) != os.path.getsize(src):
            raise OSError("copie incomplète")
        os.rename(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def can_clone(src, dst_dir) -> bool:
    if sys.platform != "darwin":
        return False
    probe = os.path.join(dst_dir, ".mixranger-test")
    try:
        ok = ctypes.CDLL(None).clonefile(os.fsencode(src), os.fsencode(probe), 0) == 0
        if ok:
            os.remove(probe)
        return ok
    except Exception:
        return False


def _id3(path):
    """Tags tels qu'ils sont dans le fichier, sans conversion : en ID3 v2.3, l'année doit rester dans TYER."""
    t = ID3(path, translate=False)
    if t.version[1] not in (3, 4):
        t = ID3(path)
        t.update_to_v23()
        return t, 3
    return t, t.version[1]


def write_tags(path, tr) -> dict:
    """Met au propre artiste et titre ; BPM et tonalité s'ils manquent ; année et style seulement s'ils ont été
    corrigés. Le reste (points cue Serato, pochette…) n'est pas touché. Renvoie les anciennes valeurs."""
    if tr.get("error") or not path.lower().endswith(".mp3"):
        return {}
    try:
        t, v = _id3(path)
    except ID3NoHeaderError:
        t, v = ID3(), 3
    enc = 1 if v == 3 else 3
    year = "TYER" if v == 3 else "TDRC"
    new = {}
    if tr["new_title"]:
        new["TIT2"] = tr["new_title"]
    if tr["new_artist"]:
        new["TPE1"] = tr["new_artist"]
    if tr.get("bpm") and not str(t.get("TBPM", "")).strip(" 0."):
        new["TBPM"] = str(round(tr["bpm"]))
    if tr.get("key") and not str(t.get("TKEY", "")).strip():
        new["TKEY"] = tr["key"]
    fix = tr.get("fix") or {}
    if fix.get("year"):
        new[year] = str(fix["year"])
    if fix.get("style"):
        new["TCON"] = fix["style"]
    old = {}
    if v == 3 and "TDRC" in t:                       # année mal placée par MixRanger 1.0.1 : on la remet en règle
        d = str(t["TDRC"])
        old["TDRC"] = d
        t.delall("TDRC")
        if "TYER" not in t:
            new.setdefault("TYER", d[:4])
    for k, x in new.items():
        cur = str(t[k]) if k in t else None
        if cur != x:
            old[k] = cur
            t.setall(k, [getattr(id3, k)(encoding=enc, text=x)])
    if old:
        st = os.stat(path)
        t.save(path, v2_version=v)
        os.utime(path, (st.st_atime, st.st_mtime))
    return old


def restore_tags(path, old):
    if not old:
        return
    t, v = _id3(path)
    for k, val in old.items():
        if val is None:
            t.delall(k)
        else:
            t.setall(k, [getattr(id3, k)(encoding=1 if v == 3 else 3, text=val)])
    t.save(path, v2_version=v)


class Journal:
    """Écrit avant chaque action : même après une coupure, tout peut être annulé."""
    def __init__(self, mode, root):
        self.path = data_dir() / f"journal-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000}.jsonl"
        self.f = open(self.path, "a", encoding="utf-8")
        self.add(op="start", mode=mode, root=root, at=time.time())

    def add(self, **k):
        self.f.write(json.dumps(k, ensure_ascii=False) + "\n")
        self.f.flush()

    def close(self):
        self.f.close()


def trash(path):
    """Met à la corbeille. Renvoie le nouvel emplacement si le système le donne."""
    from PySide6.QtCore import QFile
    f = QFile(path)
    if not f.moveToTrash():
        raise OSError(f.errorString() or "mise à la corbeille refusée")
    return f.fileName() if f.fileName() != path else None


def free_dest(parent: str) -> str:
    base = os.path.join(parent, f"MixRanger {time.strftime('%Y-%m-%d')}")
    d, k = base, 2
    while os.path.exists(d):
        d, k = f"{base} ({k})", k + 1
    return d


def playlists(ops, tracks, winners, base, made=None) -> int:
    """Une playlist .m3u8 par ancien dossier, pour retrouver sa composition et son ordre."""
    where = {o["tr"]["path"]: os.path.join(o["dir"], o["name"]) for o in ops}
    by = {}
    for t in tracks:
        p = where.get(t["path"]) or where.get(winners.get(t["path"]))
        if p:
            by.setdefault(t["folder"] or "Racine", []).append((t, p))
    if not by:
        return 0
    out = os.path.join(base, "_Mes anciennes playlists")
    os.makedirs(out, exist_ok=True)
    for f, rows in by.items():
        lines = ["#EXTM3U"]
        for t, p in rows:
            lines += [f"#EXTINF:{int(t['duration'])},{t['new_artist']} - {t['new_title']}",
                      "../" + p.replace(os.sep, "/").lstrip("/")]
        dst = os.path.join(out, names.safe(f.replace("/", " - ")) + ".m3u8")
        if made:
            if os.path.exists(dst):
                continue
            made(dst)
        with open(dst, "w", encoding="utf-8") as h:
            h.write("\n".join(lines) + "\n")
    return len(by)


def apply_copy(ops, dest, tags=True, progress=None, stop=None, tracks=None, winners=None):
    """Crée une bibliothèque neuve. Les originaux ne sont jamais modifiés."""
    os.makedirs(dest)
    j = Journal("copy", dest)
    done, errors = 0, []
    if ops and not can_clone(ops[0]["tr"]["path"], dest):
        need = sum(o["tr"]["size"] for o in ops) * 1.02
        if shutil.disk_usage(dest).free < need + 1e9:
            os.rmdir(dest)
            raise OSError(f"Pas assez de place : il faut {need / 1e9:.1f} Go libres.")
    for i, o in enumerate(ops, 1):
        if stop and stop():
            break
        src, dst = o["tr"]["path"], os.path.join(dest, o["dir"], o["name"])
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            copy(src, dst)
            unlock(dst)
            done += 1
            if tags:
                try:
                    write_tags(dst, o["tr"])
                except Exception as e:
                    errors.append(f"{o['name']} : copié, mais tags non mis à jour ({e})")
        except Exception as e:
            errors.append(f"{os.path.basename(src)} : {e}")
        if progress:
            progress(i, len(ops))
    if tracks and not (stop and stop()):
        playlists(ops, tracks, winners or {}, dest)
    j.add(op="end")
    j.close()
    return done, errors


def unlock(path):
    """Retire le verrou du Finder, qui empêche de renommer, de déplacer et d'écrire les tags."""
    f = getattr(os.lstat(path), "st_flags", 0)
    if f & (stat.UF_IMMUTABLE | stat.UF_APPEND):
        os.chflags(path, f & ~(stat.UF_IMMUTABLE | stat.UF_APPEND))


OLD = "_Anciens dossiers"


def _put_away(root, tops, j):
    """Les anciens dossiers vidés de leur musique (pochettes, textes…) sont regroupés au lieu de rester au milieu."""
    for d in sorted(tops):
        src = os.path.join(root, d)
        if not os.path.isdir(src) or SKIP.match(d) or any(
                os.path.splitext(f)[1].lower() in EXTS and not f.startswith(".") for _, _, fs in os.walk(src) for f in fs):
            continue
        dst, k = os.path.join(root, OLD, d), 2
        while os.path.exists(dst):
            dst, k = os.path.join(root, OLD, f"{d} ({k})"), k + 1
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            unlock(src)
            j.add(op="move", src=src, dst=dst)
            os.rename(src, dst)
        except OSError:
            pass


def _prune(root):
    """Retire les dossiers devenus vides. Tout autre fichier fait garder le dossier."""
    gone = []
    for d, subs, files in os.walk(root, topdown=False):
        if d == root or "_Serato_" in d:
            continue
        rest = os.listdir(d)
        if rest and set(rest) <= {".DS_Store"}:
            os.remove(os.path.join(d, ".DS_Store"))
            rest = []
        if not rest:
            os.rmdir(d)
            gone.append(d)
    return gone


def apply_inplace(ops, removed_paths, root, tags=True, progress=None, stop=None, tracks=None, winners=None):
    """Déplace et renomme dans le dossier d'origine ; les doublons vont à la corbeille."""
    j = Journal("inplace", root)
    tops, news = set(), {o["dir"].split("/")[0] for o in ops}
    done, errors, n = 0, [], 0
    total = len(ops) + len(removed_paths)

    def tick():
        nonlocal n
        n += 1
        if progress:
            progress(n, total)
    for p in removed_paths:
        if stop and stop():
            break
        try:
            unlock(p)
            j.add(op="trash?", src=p)
            j.add(op="trash", src=p, dst=trash(p))
        except Exception as e:
            errors.append(f"{os.path.basename(p)} : laissé en place ({e})")
        tick()
    q, stuck = deque(ops), 0
    while q and not (stop and stop()):
        o = q.popleft()
        src = o["tr"]["path"]
        dst = os.path.join(root, o["dir"], o["name"])
        try:
            same = os.path.exists(dst) and os.path.samefile(src, dst)
            if os.path.exists(dst) and not same:
                if stuck < len(q) + 1:                    # la place va peut-être se libérer
                    stuck += 1
                    q.append(o)
                    continue
                s, e = os.path.splitext(dst)
                k = 2
                while os.path.exists(f"{s} ({k}){e}"):
                    k += 1
                dst, same = f"{s} ({k}){e}", False
            stuck = 0
            if src != dst:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                unlock(src)
                unlock(os.path.dirname(src))
                j.add(op="move", src=src, dst=dst)
                os.rename(src, dst)
                tops.add(os.path.relpath(src, root).split(os.sep)[0])
            unlock(dst)
            rel = os.path.relpath(os.path.dirname(dst), root)
            o["name"], o["dir"] = os.path.basename(dst), "" if rel == "." else rel
            done += 1
            if tags:
                try:
                    old = write_tags(dst, o["tr"])
                    if old:
                        j.add(op="tags", path=dst, old=old)
                except Exception as e:
                    errors.append(f"{o['name']} : tags non mis à jour ({e})")
        except Exception as e:
            stuck = 0
            errors.append(f"{os.path.basename(src)} : {e}")
        tick()
    _prune(root)
    _put_away(root, tops - news, j)
    if tracks and not errors and not q:
        playlists(ops, tracks, winners or {}, root, made=lambda p: j.add(op="made", path=p))
    j.add(op="end")
    j.close()
    return done, errors


def trash_only(paths, root, progress=None, stop=None):
    return apply_inplace([], paths, root, False, progress, stop)


def last_journal():
    """Dernier rangement sur place non annulé."""
    for p in sorted(data_dir().glob("journal-*.jsonl"), reverse=True):
        rows = []
        for l in p.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(l))
            except ValueError:
                pass
        if rows and rows[0].get("mode") == "inplace" and any(r["op"] in ("move", "trash", "tags") for r in rows):
            return p, rows
    return None


def undo(journal, progress=None):
    """Remet chaque fichier à sa place, avec son ancien nom et ses anciens tags."""
    p, rows = journal
    ok, errors = 0, []
    acts = [r for r in rows if r["op"] in ("move", "trash", "tags")][::-1]
    for i, r in enumerate(acts, 1):
        try:
            if r["op"] == "tags":
                restore_tags(r["path"], r["old"])
            else:
                src, dst = r["src"], r.get("dst")
                if dst and os.path.exists(dst) and (not os.path.exists(src) or os.path.samefile(src, dst)):
                    os.makedirs(os.path.dirname(src), exist_ok=True)
                    shutil.move(dst, src) if r["op"] == "trash" else os.rename(dst, src)
                    ok += 1
                elif os.path.exists(src):
                    pass                                   # n'avait pas été déplacé
                else:
                    raise OSError("introuvable, regarde dans la corbeille")
        except Exception as e:
            errors.append(f"{os.path.basename(r.get('src') or r.get('path'))} : {e}")
        if progress:
            progress(i, len(acts))
    for r in rows:
        if r["op"] == "made" and r["path"].endswith(".m3u8") and os.path.exists(r["path"]):
            os.remove(r["path"])
    _prune(rows[0]["root"])
    p.rename(p.with_suffix(".annule"))
    return ok, errors
