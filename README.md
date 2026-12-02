# Keyboard Layout Switcher

Plugin [Decky Loader](https://decky.xyz) pour le Steam Deck : change la disposition
(AZERTY, QWERTY…) des claviers externes en mode Gaming, sans redémarrer.

- Un bouton par disposition dans le menu d'accès rapide.
- Une disposition mémorisée par clavier (Bluetooth ou USB), appliquée
  automatiquement quand ce clavier se connecte.
- La liste des dispositions est modifiable (toutes celles connues du système).

## Prérequis

gamescope **3.16.29 ou plus récent** (septembre 2026) : c'est la première version
capable de changer la disposition à chaud. Sur une version plus ancienne, le
plugin l'indique dans son panneau et ses boutons n'ont aucun effet.

## Fonctionnement

gamescope utilise une seule disposition pour tous les claviers physiques ; elle
ne dépend pas du clavier ni de sa connexion (un clavier n'envoie que des numéros
de touches). Le plugin écrit la disposition voulue dans la propriété
`GAMESCOPE_KEYBOARD_LAYOUT` de la fenêtre racine (avec `xprop`, ou à défaut
`gamescopectl xkb_layout`), et surveille `/proc/bus/input/devices` pour repérer
les claviers qui arrivent. Il tourne sans droits root.

Deux claviers de dispositions différentes branchés en même temps ne peuvent donc
pas être corrects tous les deux : c'est le dernier connecté qui l'emporte.

## Installer

Dans Decky : Réglages > Général > activer le mode développeur, puis dans
l'onglet Développeur, « Installer un plugin depuis une URL » avec :

```
https://github.com/dehemka/kls/releases/latest/download/keyboard-layout-switcher.zip
```

## Construire soi-même

```sh
./package.sh
```

Le zip est créé dans `out/keyboard-layout-switcher.zip` ; il s'installe depuis
le même onglet Développeur (« Installer un plugin depuis un ZIP »).

## Publier une version

Mettre à jour `version` dans `package.json`, puis pousser un tag du même nom :

```sh
git tag v0.1.0 && git push origin main v0.1.0
```

GitHub Actions lance les tests, construit le zip et crée la Release.

## Tests

```sh
pnpm test        # backend Python, avec de faux xprop / gamescopectl
pnpm typecheck   # interface
```

Le journal du plugin est dans `~/homebrew/logs/keyboard-layout-switcher/` sur le Deck.
