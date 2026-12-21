# La star du jour : ajouter des personnalités

- `stars.txt` : une ligne par star, `Nom|illustration|rôle|dates|phrase` (`*mot*` = en vert). **Ajouter seulement à la fin** : l'ordre des lignes est l'ordre des jours, à partir du 22 décembre 2026.
- `illustrations.py` : les dessins à facettes (dictionnaire `ILL`) et les palettes de fond (`PALS`). Pour un nouveau dessin : une fonction, une entrée dans `ILL`, et ses palettes dans `PREF` (`construire.py`).
- `python3 construire.py` (besoin de numpy, scipy, shapely, pillow, playwright) crée les images manquantes et met à jour `index.html`.

Règles : pas de visage ni de portrait de personne réelle, pas de logo ni de personnage connu. Musique et cinéma d'abord, années 70 à 2000, autant de Français que d'internationaux. Pas deux fois le même dessin à la suite. Phrase courte (95 caractères environ), positive, adaptée à un enfant, et vérifiée. Pour une personne vivante : « né en … ». JavaScript de `index.html` en ES5 strict (iPad iOS 12).
