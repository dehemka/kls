#!/bin/sh
# Compile le plugin et fabrique out/keyboard-layout-switcher.zip, installable
# depuis Decky (Réglages > Développeur > Installer un plugin depuis un ZIP).
set -eu
cd "$(dirname "$0")"

NAME=keyboard-layout-switcher
STAGE=out/$NAME

pnpm install --frozen-lockfile
pnpm build

rm -rf out
mkdir -p "$STAGE/dist" "$STAGE/py_modules"
cp dist/index.js "$STAGE/dist/"
cp py_modules/*.py "$STAGE/py_modules/"
cp main.py plugin.json package.json LICENSE README.md "$STAGE/"

(cd out && zip -qr "$NAME.zip" "$NAME")
echo "Créé : $(pwd)/out/$NAME.zip"
