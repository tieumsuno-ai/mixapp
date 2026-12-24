"""Nouvelle version disponible ? Une seule question à GitHub au démarrage (puis au
clic sur le bouton) : aucune information n'est envoyée, et rien n'est téléchargé
ni installé sans un clic."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

API = "https://api.github.com/repos/tieumsuno-ai/mixapp/releases?per_page=15"
SITE = "https://tieumsuno-ai.github.io/mixapp/"
FILES = "https://github.com/tieumsuno-ai/mixapp/releases/download/"


def asset_name() -> str:
    """Le fichier d'installation qui correspond à cet ordinateur."""
    if sys.platform.startswith("win"):
        return "MixApp-Setup-Windows.exe"
    if platform.machine() == "arm64":
        return "MixApp-Mac-AppleSilicon.dmg"
    try:
        major = int(platform.mac_ver()[0].split(".")[0])
    except ValueError:
        major = 14
    return "MixApp-Mac-Intel.dmg" if major >= 14 else "MixApp-Mac-Catalina.dmg"


def parse(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.lstrip("v").split("."))
    except ValueError:
        return ()


def news(body: str) -> list[str]:
    """Les lignes « - … » de la partie « Nouveautés » d'une page de version."""
    out, on = [], False
    for line in (body or "").splitlines():
        line = line.strip()
        if line.startswith("## "):
            on = line[3:].strip().lower() == "nouveautés"
        elif on and line.startswith("- "):
            out.append(line[2:].strip())
    return out


def newest(releases: list, current: str, asset: str) -> dict | None:
    """La version la plus récente qui contient le bon fichier et qui est plus
    neuve que `current`, avec les nouveautés de toutes les versions manquées."""
    found = []
    for r in releases:
        v = parse(r.get("tag_name") or "")
        if not v or r.get("draft") or r.get("prerelease") or v <= parse(current):
            continue
        a = next((a for a in r.get("assets", []) if a.get("name") == asset), None)
        if a:
            found.append((v, r, a))
    if not found:
        return None
    found.sort(key=lambda x: x[0], reverse=True)
    v, r, a = found[0]
    lines = []
    for _v, rel, _a in found:
        lines += [n for n in news(rel.get("body")) if n not in lines]
    digest = a.get("digest") or ""
    return dict(version=".".join(map(str, v)), date=(r.get("published_at") or "")[:10], news=lines,
                name=asset, size=int(a.get("size") or 0), url=a.get("browser_download_url") or "",
                sha256=digest[7:].lower() if digest.startswith("sha256:") else "")


def check(current: str) -> dict | None:
    from .covers import _CTX
    req = urllib.request.Request(API, headers={"User-Agent": "MixApp", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=10, context=_CTX) as r:
        return newest(json.loads(r.read().decode("utf-8")), current, asset_name())


# ------------------------------------------------------------------ téléchargement

class Cancelled(Exception):
    pass


class NoRoom(Exception):
    pass


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def target(rel: dict, folder: Path) -> Path:
    stem, ext = rel["name"].rsplit(".", 1)
    return folder / f"{stem}-{rel['version']}.{ext}"


def download(rel: dict, folder: Path, progress=lambda done, total: None, cancelled=lambda: False) -> Path:
    """Télécharge l'installateur dans `folder` et vérifie que c'est exactement le
    fichier publié (empreinte SHA-256). N'écrase jamais un fichier de l'utilisateur."""
    from .covers import _CTX
    if not rel["url"].startswith(FILES) or not rel["sha256"]:
        raise ValueError("adresse ou empreinte inattendue")
    folder.mkdir(parents=True, exist_ok=True)
    dst, k = target(rel, folder), 2
    while dst.exists():
        if dst.stat().st_size == rel["size"] and _sha(dst) == rel["sha256"]:
            return dst                              # déjà téléchargé
        dst, k = target(rel, folder).with_name(f"{target(rel, folder).stem} ({k}){dst.suffix}"), k + 1
    if shutil.disk_usage(folder).free < rel["size"] + 300 * 2 ** 20:
        raise NoRoom()
    part = dst.with_name(dst.name + ".mixapp-part")
    h, done = hashlib.sha256(), 0
    try:
        req = urllib.request.Request(rel["url"], headers={"User-Agent": "MixApp"})
        with urllib.request.urlopen(req, timeout=30, context=_CTX) as r, open(part, "wb") as f:
            while b := r.read(1 << 18):
                if cancelled():
                    raise Cancelled()
                f.write(b)
                h.update(b)
                done += len(b)
                progress(done, rel["size"])
        if h.hexdigest() != rel["sha256"]:
            raise ValueError("fichier incomplet ou abîmé")
        os.replace(part, dst)
    finally:
        try:
            part.unlink()
        except OSError:
            pass
    return dst


def open_installer(path: Path):
    if sys.platform.startswith("win"):
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", str(path)])
