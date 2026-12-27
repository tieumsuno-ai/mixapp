# MixRanger

App Mac qui remet au propre une bibliothèque de DJ : analyse, doublons, noms, dossiers pour Serato, idées d'amélioration.

- **Analyse** : tags, BPM et tonalité (moteur de MixApp), vraie qualité (repère les faux « 320 kb/s »), volume, silences.
- **Doublons** : compare le son, pas seulement les noms. Garde le meilleur son, puis celui qui a des points cue Serato.
- **Noms** : « Artiste - Titre (Version) », dans le nom du fichier et dans les tags.
- **Contrôle** : années, styles et noms comparés à MusicBrainz, Deezer et iTunes, avec un fichier à faire relire par Claude si on veut. Tout est gratuit, sans compte ni clé.
- **Listes clients** : playlist d'un client comparée à ta musique, crate Serato ou dossier de soirée, assistant pour les titres manquants.
- **Dossiers** : par style, décennie, tempo, ou les dossiers actuels. À glisser dans Serato pour obtenir des crates.
- **Sécurité** : copie neuve par défaut ; en rangement direct, corbeille et bouton « Annuler ». La base de Serato n'est jamais modifiée.

Lancer depuis le code : `pip install -r requirements.txt` puis `python MixRanger.pyw`.
Essais : `python tests/test_names.py`, `tests/test_cutoff.py`, `tests/test_engine.py <mp3>`, `tests/test_gui.py <mp3> <captures>`.
