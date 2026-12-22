"""Thème clair / sombre.

L'interface est dessinée avec la palette sombre ; en mode clair, chaque
couleur est remplacée par son équivalent clair (feuille de style, textes des
listes, éléments dessinés à la main)."""

from __future__ import annotations

import re

_light = False

# couleur sombre → couleur claire. Les couleurs absentes (accents bleus,
# blanc « #fff » sur fond coloré…) restent identiques dans les deux thèmes.
LIGHT = {
    # fonds : gris doux plutôt que blanc pur (moins éblouissant)
    "#07070b": "#e3e6ec",   # fenêtre
    "#0f0f16": "#f1f3f7",   # panneau de droite, champs, console
    "#12121b": "#d6dbe4",   # barre du bas
    "#171722": "#ffffff",   # cartes, boutons, étiquettes
    "#20202e": "#eceff5",   # survol
    "#26263a": "#c3d6f2",   # sélection
    "#2b2b3a": "#b4bbc8",   # traits
    "#3a3a48": "#9aa2b1",   # rails des réglettes
    # textes
    "#f5f5fa": "#0d1016",
    "#c9c9d6": "#262c38",
    "#a4a4b4": "#3a4150",
    "#8a8a9c": "#4a5163",
    "#5c5c6e": "#667083",
    # accents écrits (les aplats néon des boutons, eux, ne changent pas)
    "#00e4fe": "#00647f",
    "#c6ff1b": "#406600",
    "#ff2bd7": "#a80088",
    "#00e3fd": "#00a3c4",   # barre de lecture, égaliseur
    "#c6ff1c": "#6fae00",
    "#ffae1b": "#8a4d00",
}

# en clair, un trait fin détache les boutons et les champs du fond
LIGHT_EXTRA = """
QLineEdit, QPushButton, QComboBox { border: 1px solid #b4bbc8; }
QPushButton#play, QPushButton#next, QPushButton#stop, QPushButton#deck, QPushButton#primary { border: none; }
"""

_HEX = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")


def set_light(on: bool):
    global _light
    _light = bool(on)


def is_light() -> bool:
    return _light


def c(color: str) -> str:
    """La couleur à utiliser dans le thème actuel."""
    if not _light:
        return color
    return LIGHT.get(color.lower(), color)


def css(sheet: str) -> str:
    """Feuille de style adaptée au thème actuel."""
    if not _light or not sheet:
        return sheet
    return _HEX.sub(lambda m: LIGHT.get(m.group(0).lower(), m.group(0)), sheet)


def app_css(sheet: str) -> str:
    """Feuille de style générale de l'appli dans le thème actuel."""
    return css(sheet) + (LIGHT_EXTRA if _light else "")
