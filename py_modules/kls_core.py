"""Logique pure du plugin : claviers connectés, catalogue XKB, configuration.

Aucune dépendance à Decky ni à gamescope ici, pour pouvoir tester ce module
sur n'importe quelle machine Linux.
"""

import json
import os
import re

INPUT_DEVICES = "/proc/bus/input/devices"

# xkeyboard-config a déplacé ses fichiers en 2.45, on essaie les deux emplacements.
CATALOG_PATHS = (
    "/usr/share/X11/xkb/rules/evdev.lst",
    "/usr/share/xkeyboard-config-2/rules/evdev.lst",
)

DEFAULT_FAVORITES = ("fr", "us")

BUS_LABELS = {"0003": "USB", "0005": "Bluetooth"}

# Codes evdev : une rangée de lettres complète distingue un vrai clavier d'une
# souris ou d'une télécommande qui n'expose que quelques touches.
_REQUIRED_KEYS = (16, 30, 44, 50, 28, 57)  # Q, A, Z, M, Entrée, Espace

_BUS_INTERNAL = {"0011", "0019"}  # clavier i8042 interne, boutons de la machine
_VENDOR_VALVE = "28de"  # les contrôles du Deck exposent aussi un clavier

_SPEC_RE = re.compile(r"^[A-Za-z0-9_]+(:[A-Za-z0-9_-]+)?$")


def parse_input_devices(text):
    """Découpe /proc/bus/input/devices en une liste de dictionnaires."""
    devices = []
    for block in text.strip().split("\n\n"):
        dev = {"bus": "", "vendor": "", "product": "", "name": "", "sysfs": "",
               "uniq": "", "handlers": [], "keys": 0}
        for line in block.splitlines():
            if line.startswith("I:"):
                for part in line[2:].split():
                    key, _, value = part.partition("=")
                    if key.lower() in ("bus", "vendor", "product"):
                        dev[key.lower()] = value.lower()
            elif line.startswith("N: Name="):
                dev["name"] = line[len("N: Name="):].strip().strip('"').strip()
            elif line.startswith("S: Sysfs="):
                dev["sysfs"] = line[len("S: Sysfs="):].strip()
            elif line.startswith("U: Uniq="):
                dev["uniq"] = line[len("U: Uniq="):].strip().lower()
            elif line.startswith("H: Handlers="):
                dev["handlers"] = line[len("H: Handlers="):].split()
            elif line.startswith("B: KEY="):
                dev["keys"] = _parse_bitmap(line[len("B: KEY="):])
        if dev["name"] or dev["sysfs"]:
            devices.append(dev)
    return devices


def _parse_bitmap(text):
    """Le noyau écrit le masque en mots de 64 bits, le plus significatif d'abord."""
    value = 0
    for word in text.split():
        value = (value << 64) | int(word, 16)
    return value


def _input_number(dev):
    match = re.search(r"/input(\d+)$", dev["sysfs"])
    return int(match.group(1)) if match else -1


def is_external_keyboard(dev):
    if "kbd" not in dev["handlers"]:
        return False
    if any(not (dev["keys"] >> code) & 1 for code in _REQUIRED_KEYS):
        return False
    if dev["bus"] in _BUS_INTERNAL or dev["vendor"] == _VENDOR_VALVE:
        return False
    # Certaines souris (Logitech MX…) déclarent un clavier complet pour leurs
    # boutons programmables. Un vrai clavier annonce ses voyants de verrouillage.
    handlers = dev["handlers"]
    if any(h.startswith("mouse") for h in handlers) and "leds" not in handlers:
        return False
    # Périphériques uinput (Steam Input, etc.). Les claviers Bluetooth sont sous
    # /devices/virtual/misc/uhid/, ils ne sont donc pas concernés.
    if dev["sysfs"].startswith("/devices/virtual/input/"):
        return False
    return True


def keyboard_id(dev):
    base = f"{dev['bus']}:{dev['vendor']}:{dev['product']}"
    return f"{base}:{dev['uniq']}" if dev["uniq"] else base


def list_keyboards(path=INPUT_DEVICES):
    """Claviers externes connectés, du plus anciennement au plus récemment branché."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            devices = parse_input_devices(handle.read())
    except OSError:
        return []

    by_id = {}
    for dev in devices:
        if not is_external_keyboard(dev):
            continue
        kid = keyboard_id(dev)
        entry = {
            "id": kid,
            "name": dev["name"] or kid,
            "bus": BUS_LABELS.get(dev["bus"], "Autre"),
            "order": _input_number(dev),
        }
        # Un même clavier peut exposer plusieurs interfaces : on garde la dernière.
        if kid not in by_id or entry["order"] > by_id[kid]["order"]:
            by_id[kid] = entry
    return sorted(by_id.values(), key=lambda kb: kb["order"])


def pick_target(keyboards, assignments):
    """Disposition du clavier associé branché le plus récemment, ou None."""
    for kb in reversed(keyboards):
        layout = assignments.get(kb["id"], {}).get("layout")
        if layout:
            return kb, layout
    return None


def load_catalog(paths=CATALOG_PATHS):
    """Dispositions et variantes connues du système, lues dans evdev.lst."""
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                return parse_catalog(handle.read())
        except OSError:
            continue
    return []


def parse_catalog(text):
    layouts = {}
    section = None
    for line in text.splitlines():
        if line.startswith("!"):
            section = line[1:].strip()
            continue
        if not line.strip():
            continue
        code, _, rest = line.strip().partition(" ")
        rest = rest.strip()
        if section == "layout":
            layouts[code] = {"code": code, "name": rest, "variants": []}
        elif section == "variant":
            layout, _, name = rest.partition(":")
            if layout.strip() in layouts:
                layouts[layout.strip()]["variants"].append(
                    {"code": code, "name": name.strip()})
    return sorted(layouts.values(), key=lambda layout: layout["name"].lower())


def is_valid_spec(spec, catalog):
    """`spec` est « disposition » ou « disposition:variante »."""
    if not isinstance(spec, str) or not _SPEC_RE.match(spec):
        return False
    if not catalog:
        return True  # pas de catalogue sur ce système : on se fie au format
    layout, _, variant = spec.partition(":")
    for entry in catalog:
        if entry["code"] == layout:
            return not variant or any(v["code"] == variant for v in entry["variants"])
    return False


def spec_label(spec, catalog):
    layout, _, variant = spec.partition(":")
    for entry in catalog:
        if entry["code"] != layout:
            continue
        name = entry["name"]
        if variant:
            name = next((v["name"] for v in entry["variants"] if v["code"] == variant), name)
        return f"{name} — {spec}"
    return spec


class Config:
    """Réglages persistants : favoris, associations clavier → disposition."""

    def __init__(self, path):
        self.path = path
        self.favorites = list(DEFAULT_FAVORITES)
        self.keyboards = {}  # id → {"name": ..., "layout": ...}
        self.current = ""
        self.auto = True
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        favorites = data.get("favorites")
        if isinstance(favorites, list):
            self.favorites = [f for f in favorites if isinstance(f, str)]
        keyboards = data.get("keyboards")
        if isinstance(keyboards, dict):
            self.keyboards = {
                kid: {"name": str(kb.get("name", kid)), "layout": str(kb.get("layout", ""))}
                for kid, kb in keyboards.items() if isinstance(kb, dict)
            }
        if isinstance(data.get("current"), str):
            self.current = data["current"]
        if isinstance(data.get("auto"), bool):
            self.auto = data["auto"]

    def save(self):
        data = {"favorites": self.favorites, "keyboards": self.keyboards,
                "current": self.current, "auto": self.auto}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)
