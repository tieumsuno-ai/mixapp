"""Nouvelle version disponible ? Une seule question à GitHub au démarrage :
aucune information n'est envoyée, et rien n'est téléchargé tout seul."""

from __future__ import annotations

import json
import platform
import sys
import urllib.request

API = "https://api.github.com/repos/tieumsuno-ai/mixapp/releases?per_page=15"
SITE = "https://tieumsuno-ai.github.io/mixapp/"
RELEASES = "https://github.com/tieumsuno-ai/mixapp/releases/tag/"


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


def newest(releases: list, current: str, asset: str):
    """(version, date « AAAA-MM-JJ ») de la version la plus récente qui contient
    le bon fichier et qui est plus neuve que `current`, sinon None."""
    best = None
    for r in releases:
        v = parse(r.get("tag_name") or "")
        if not v or r.get("draft") or r.get("prerelease") or v <= parse(current):
            continue
        if any(a.get("name") == asset for a in r.get("assets", [])) and (best is None or v > best[0]):
            best = (v, (r.get("published_at") or "")[:10])
    return (".".join(map(str, best[0])), best[1]) if best else None


def check(current: str):
    from .covers import _CTX
    req = urllib.request.Request(API, headers={"User-Agent": "MixApp", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=10, context=_CTX) as r:
        return newest(json.loads(r.read().decode("utf-8")), current, asset_name())
