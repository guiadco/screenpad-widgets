# Widgets ScreenPad

Un tableau de bord tactile pour le ScreenPad (l'écran-touchpad) des ZenBook Pro, sous Linux et GNOME Wayland.

![Le tableau de bord](docs/tableau-de-bord.png)

- **Métriques en direct** : processeur (total et par cœur), mémoire, températures, ventilateur, disque, réseau, batterie.
- **Spotify** en plein écran sur le ScreenPad, utilisable au doigt.
- **Lecture en cours** : titre, pochette, pause, piste précédente et suivante (MPRIS).
- **Bascule widgets / touchpad** sur la même surface.

## Matériel

Développé et testé sur un seul modèle : **ASUS ZenBook Pro 14 UX480FD**, Manjaro, GNOME 51.
Sur un autre modèle, il faudra sans doute adapter :

- `PREFIX` dans `touchpad.py` : le nom du pavé (`grep Name /proc/bus/input/devices`) ;
- `VENDOR`, `PRODUCT` et `LANDSCAPE` dans `screen.py` : l'écran et son orientation ;
- les noms de capteurs dans `metrics.py`.

## Installation

Il faut Python 3, PyGObject avec cairo, GTK 4, Google Chrome (pour Spotify), et l'accès au pavé tactile
via le groupe `input` :

```bash
sudo usermod -aG input "$USER"   # puis fermer et rouvrir la session
./install.sh
```

> Le groupe `input` permet à tous tes programmes de lire le clavier et la souris. À activer en connaissance de cause.

`install.sh` copie l'app dans `~/.local/share/screenpad-widgets` et la lance à l'ouverture de session.

## Utilisation

| Geste | Effet |
|---|---|
| Appui maintenu en haut à droite | Active les widgets |
| Tap en haut à droite | Rend le touchpad |
| Tap sur Spotify | Ouvre Spotify sur le ScreenPad |
| « ‹ Tableau de bord » | Revient aux métriques, Spotify reste ouvert |

Pour basculer aussi au clavier, ajoute un raccourci dans les Paramètres de GNOME avec cette commande :

```bash
gapplication action dev.screenpad.Widgets toggle
```

## Fonctionnement

- En mode widgets, l'app capture le pavé (`EVIOCGRAB`), donc le curseur ne bouge plus. Si elle s'arrête, le noyau rend le pavé à GNOME.
- Spotify tourne dans un Chrome à part, avec son propre profil, piloté par un tube privé (`--remote-debugging-pipe`) sans port réseau. Le profil, qui contient ta session Spotify, reste dans `~/.local/share/screenpad-widgets/spotify-profile`.

## Tests

```bash
python3 -m unittest
```

Projet indépendant, sans lien avec ASUS ni Spotify.

## Licence

[MIT](LICENSE)
