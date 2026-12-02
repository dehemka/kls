"""Tests du backend, sans Steam Deck : Decky est simulé, et `xprop` /
`gamescopectl` sont remplacés par de faux programmes qui notent leurs appels.

    python3 -m unittest discover -s tests -v
"""

import asyncio
import importlib
import json
import logging
import os
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "py_modules"))
sys.path.insert(0, str(ROOT))

import kls_core as core  # noqa: E402
import kls_gamescope  # noqa: E402

KEYS = "3f00733fff 0 0 483ffff17aff32d bfd4444600000000 1 130ff38b17d000 677bfad9415fed f1beffdff3cfffff fffffffffffffffe"


def device(bus, vendor, product, name, sysfs, uniq="", handlers="sysrq kbd leds event9", keys=KEYS):
    return (
        f"I: Bus={bus} Vendor={vendor} Product={product} Version=0001\n"
        f'N: Name="{name}"\n'
        "P: Phys=whatever\n"
        f"S: Sysfs={sysfs}\n"
        f"U: Uniq={uniq}\n"
        f"H: Handlers={handlers}\n"
        "B: PROP=0\n"
        "B: EV=120013\n"
        f"B: KEY={keys}\n"
    )


AZERTY = device("0005", "046d", "b342", "Keyboard K380", "/devices/virtual/misc/uhid/0005:046D:B342.0005/input/input23", "aa:bb:cc:00:00:01")
QWERTY = device("0005", "05ac", "0220", "Clavier QWERTY", "/devices/virtual/misc/uhid/0005:05AC:0220.0007/input/input31", "aa:bb:cc:00:00:02")
USB = device("0003", "1b1c", "1ba1", "Corsair K55", "/devices/pci0000:00/usb3/3-6/0003:1B1C:1BA1.0002/input/input40")

# Ce que le Deck expose lui-même et qu'il ne faut pas prendre pour un clavier externe.
DECK_INTERNAL = [
    device("0003", "28de", "1205", "Valve Software Steam Deck Controller", "/devices/pci0000:00/usb1/1-3/0003:28DE:1205.0001/input/input5"),
    device("0011", "0001", "0001", "AT Translated Set 2 keyboard", "/devices/platform/i8042/serio0/input/input2"),
    device("0006", "28de", "11ff", "Steam Virtual Keyboard", "/devices/virtual/input/input50"),
    device("0006", "1234", "5678", "Clavier uinput", "/devices/virtual/input/input51"),
    device("0019", "0000", "0001", "Power Button", "/devices/LNXSYSTM:00/LNXPWRBN:00/input/input1", handlers="kbd event1", keys="10000000000000 0"),
    device("0005", "046d", "b023", "Logitech Wireless Mouse MX Master 3", "/devices/virtual/misc/uhid/0005:046D:B023.0009/input/input60", "aa:bb:cc:00:00:03", handlers="sysrq kbd mouse0 event4"),
]

ID_AZERTY = "0005:046d:b342:aa:bb:cc:00:00:01"
ID_QWERTY = "0005:05ac:0220:aa:bb:cc:00:00:02"

CATALOG = """! model
  pc105           Generic 105-key PC
! layout
  us              English (US)
  fr              French
! variant
  intl            us: English (US, intl., with dead keys)
  bepo            fr: French (BEPO)
! option
  grp             Switching to another layout
"""


class CoreTest(unittest.TestCase):
    def write(self, *blocks):
        handle = tempfile.NamedTemporaryFile("w", suffix=".devices", delete=False)
        handle.write("\n".join(blocks))
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_ignores_deck_internal_devices(self):
        self.assertEqual(core.list_keyboards(self.write(*DECK_INTERNAL)), [])

    def test_lists_external_keyboards_oldest_first(self):
        found = core.list_keyboards(self.write(QWERTY, *DECK_INTERNAL, USB, AZERTY))
        self.assertEqual([kb["name"] for kb in found], ["Keyboard K380", "Clavier QWERTY", "Corsair K55"])
        self.assertEqual([kb["bus"] for kb in found], ["Bluetooth", "Bluetooth", "USB"])
        self.assertEqual(found[0]["id"], ID_AZERTY)
        self.assertEqual(found[2]["id"], "0003:1b1c:1ba1")

    def test_same_keyboard_with_two_interfaces_is_listed_once(self):
        second = USB.replace("input40", "input41").replace("Corsair K55", "Corsair K55 Keyboard")
        self.assertEqual(len(core.list_keyboards(self.write(USB, second))), 1)

    def test_missing_file(self):
        self.assertEqual(core.list_keyboards("/nonexistent/devices"), [])

    def test_pick_target_prefers_most_recent_assigned_keyboard(self):
        keyboards = core.list_keyboards(self.write(AZERTY, QWERTY, USB))
        assignments = {ID_AZERTY: {"name": "a", "layout": "fr"}, ID_QWERTY: {"name": "q", "layout": "us"}}
        keyboard, layout = core.pick_target(keyboards, assignments)
        self.assertEqual((keyboard["id"], layout), (ID_QWERTY, "us"))
        self.assertIsNone(core.pick_target(keyboards, {}))

    def test_catalog(self):
        catalog = core.parse_catalog(CATALOG)
        self.assertEqual([entry["code"] for entry in catalog], ["us", "fr"])
        self.assertEqual(core.spec_label("fr:bepo", catalog), "French (BEPO) — fr:bepo")
        self.assertEqual(core.spec_label("xx", catalog), "xx")
        for spec, valid in [("fr", True), ("us:intl", True), ("fr:intl", False), ("de", False),
                            ("", False), ("fr us", False), ("fr;reboot", False), (None, False)]:
            self.assertEqual(core.is_valid_spec(spec, catalog), valid, spec)
        self.assertTrue(core.is_valid_spec("de", []))
        self.assertFalse(core.is_valid_spec("de;x", []))

    def test_config_roundtrip_and_corruption(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "sub", "config.json")
        config = core.Config(path)
        self.assertEqual(config.favorites, ["fr", "us"])
        config.keyboards[ID_AZERTY] = {"name": "K380", "layout": "fr"}
        config.current = "fr"
        config.auto = False
        config.save()
        again = core.Config(path)
        self.assertEqual((again.keyboards, again.current, again.auto), (config.keyboards, "fr", False))
        Path(path).write_text("{pas du json")
        self.assertEqual(core.Config(path).favorites, ["fr", "us"])


class ParsingTest(unittest.TestCase):
    def test_probe(self):
        new = ("gamescopectl version 3.16.31\ngamescope_control info:\n  Features:\n"
               "  - Look (6) - Version: 1 - Flags: 0x0\n  - Keyboard Layout (8) - Version: 1 - Flags: 0x0\n")
        old = ("gamescopectl version 3.16.14\ngamescope_control info:\n  Features:\n"
               "  - Look (6) - Version: 1 - Flags: 0x0\n  - Unknown (18) - Version: 8 - Flags: 0x0\n")
        self.assertEqual(kls_gamescope.parse_probe(new), ("runtime", "3.16.31"))
        self.assertEqual(kls_gamescope.parse_probe(old), ("unsupported", "3.16.14"))

    def test_xprop(self):
        self.assertEqual(kls_gamescope.parse_xprop('GAMESCOPE_KEYBOARD_LAYOUT(UTF8_STRING) = "fr:bepo"\n'), "fr:bepo")
        self.assertEqual(kls_gamescope.parse_xprop("GAMESCOPE_KEYBOARD_LAYOUT:  not found.\n"), "")
        self.assertEqual(kls_gamescope.parse_xprop("GAMESCOPE_KEYBOARD_LAYOUT:  no such atom on any window.\n"), "")
        self.assertIsNone(kls_gamescope.parse_xprop("n'importe quoi"))


FAKE_XPROP = """#!/usr/bin/env python3
import json, os, sys
state = os.environ["KLS_FAKE"]
args = sys.argv[1:]
with open(os.path.join(state, "calls.log"), "a") as log:
    log.write(json.dumps(["xprop"] + args) + "\\n")
display = args[args.index("-display") + 1]
if display != os.environ.get("KLS_FAKE_DISPLAY", ":0"):
    sys.stderr.write("xprop:  unable to open display '%s'\\n" % display)
    sys.exit(1)
prop = os.path.join(state, "prop")
if "-set" in args:
    open(prop, "w").write(args[-1])
elif "-remove" in args:
    if os.path.exists(prop):
        os.unlink(prop)
elif os.path.exists(prop):
    print('GAMESCOPE_KEYBOARD_LAYOUT(UTF8_STRING) = "%s"' % open(prop).read())
else:
    print("GAMESCOPE_KEYBOARD_LAYOUT:  not found.")
"""

FAKE_GAMESCOPECTL = """#!/usr/bin/env python3
import json, os, sys
state = os.environ["KLS_FAKE"]
with open(os.path.join(state, "calls.log"), "a") as log:
    log.write(json.dumps(["gamescopectl"] + sys.argv[1:]) + "\\n")
if len(sys.argv) == 1:
    print("gamescopectl version 3.16.31")
    print("  Features:")
    print("  - Keyboard Layout (8) - Version: 1 - Flags: 0x0")
else:
    open(os.path.join(state, "convar"), "w").write(sys.argv[2])
"""


class PluginTest(unittest.IsolatedAsyncioTestCase):
    """Le plugin complet, de l'appel venu de l'interface jusqu'à la commande lancée."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.bin = os.path.join(self.dir, "bin")
        os.mkdir(self.bin)
        self.fake("xprop", FAKE_XPROP)
        self.fake("gamescopectl", FAKE_GAMESCOPECTL)

        self.old_env = dict(os.environ)
        os.environ["PATH"] = self.bin + os.pathsep + os.environ["PATH"]
        os.environ["KLS_FAKE"] = self.dir
        os.environ["LD_LIBRARY_PATH"] = "/tmp/_MEIxxxx"  # comme sous Decky
        self.addCleanup(self.restore_env)

        self.events = []
        decky = types.ModuleType("decky")
        decky.DECKY_PLUGIN_SETTINGS_DIR = os.path.join(self.dir, "settings")
        decky.logger = logging.getLogger("kls-test")
        decky.logger.setLevel(logging.CRITICAL)

        async def emit(event, *args):
            self.events.append((event, args))

        decky.emit = emit
        sys.modules["decky"] = decky

        self.devices = os.path.join(self.dir, "devices")
        self.plug()
        # list_keyboards lit son chemin par défaut à la définition : on le rebranche.
        self.real_list = core.list_keyboards
        core.list_keyboards = lambda path=None: self.real_list(self.devices)
        self.addCleanup(setattr, core, "list_keyboards", self.real_list)
        self.real_catalog = core.load_catalog
        core.load_catalog = lambda paths=None: core.parse_catalog(CATALOG)
        self.addCleanup(setattr, core, "load_catalog", self.real_catalog)

        sys.modules.pop("main", None)
        self.plugin = importlib.import_module("main").Plugin()

    def restore_env(self):
        os.environ.clear()
        os.environ.update(self.old_env)

    def fake(self, name, source):
        path = os.path.join(self.bin, name)
        # Chemin absolu : certains tests vident le PATH.
        Path(path).write_text(source.replace("#!/usr/bin/env python3", "#!" + sys.executable))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)

    def plug(self, *blocks):
        Path(self.devices).write_text("\n".join(blocks))

    def calls(self):
        path = os.path.join(self.dir, "calls.log")
        if not os.path.exists(path):
            return []
        return [json.loads(line) for line in Path(path).read_text().splitlines()]

    def prop(self):
        path = os.path.join(self.dir, "prop")
        return Path(path).read_text() if os.path.exists(path) else None

    async def test_manual_switch_sets_the_gamescope_property(self):
        state = await self.plugin.set_layout("fr")
        self.assertEqual(self.prop(), "fr")
        self.assertEqual(state["current"], "fr")
        self.assertEqual(state["current_label"], "French — fr")
        self.assertEqual(state["support"], "runtime")
        self.assertEqual(state["gamescope_version"], "3.16.31")
        self.assertIn(["xprop", "-display", ":0", "-root", "-f", "GAMESCOPE_KEYBOARD_LAYOUT", "8u",
                       "-set", "GAMESCOPE_KEYBOARD_LAYOUT", "fr"], self.calls())

        state = await self.plugin.set_layout("")
        self.assertIsNone(self.prop())
        self.assertEqual(state["current"], "")

    async def test_rejects_unknown_layout(self):
        with self.assertRaises(ValueError):
            await self.plugin.set_layout("fr; reboot")
        with self.assertRaises(ValueError):
            await self.plugin.add_favorite("zz")
        self.assertEqual(self.calls(), [])

    async def test_falls_back_to_second_display_then_remembers_it(self):
        os.environ["KLS_FAKE_DISPLAY"] = ":1"
        await self.plugin.set_layout("us")
        await self.plugin.set_layout("fr")
        self.assertEqual(self.prop(), "fr")
        displays = [call[2] for call in self.calls() if "-set" in call]
        self.assertEqual(displays, [":0", ":1", ":1"])

    async def test_falls_back_to_gamescopectl_without_xprop(self):
        os.unlink(os.path.join(self.bin, "xprop"))
        os.environ["PATH"] = self.bin  # aucun xprop ailleurs non plus
        state = await self.plugin.set_layout("fr:bepo")
        self.assertEqual(Path(self.dir, "convar").read_text(), "fr:bepo")
        self.assertEqual(state["current"], "fr:bepo")
        self.assertEqual(state["error"], "")

    async def test_reports_failure_when_gamescope_is_unreachable(self):
        os.environ["PATH"] = os.path.join(self.dir, "vide")
        state = await self.plugin.set_layout("fr")
        self.assertNotEqual(state["error"], "")
        self.assertEqual(state["support"], "unknown")
        self.assertEqual(state["current"], "")

    async def test_assigning_a_connected_keyboard_applies_and_remembers(self):
        self.plug(AZERTY)
        state = await self.plugin.assign_keyboard(ID_AZERTY, "fr")
        self.assertEqual(self.prop(), "fr")
        self.assertEqual(state["keyboards"], [
            {"id": ID_AZERTY, "name": "Keyboard K380", "bus": "Bluetooth", "connected": True, "layout": "fr"}])

        self.plug()
        state = await self.plugin.get_state()
        self.assertEqual(state["keyboards"][0]["connected"], False)
        self.assertEqual(state["keyboards"][0]["name"], "Keyboard K380")

        state = await self.plugin.assign_keyboard(ID_AZERTY, "")
        self.assertEqual(state["keyboards"], [])

    async def test_auto_switch_follows_the_keyboard_that_connects(self):
        self.plug(AZERTY, QWERTY)
        await self.plugin.assign_keyboard(ID_AZERTY, "fr")
        await self.plugin.assign_keyboard(ID_QWERTY, "us")
        self.plug()
        await self.plugin._tick()  # premier passage : rien de branché
        self.events.clear()

        self.plug(AZERTY)
        await self.plugin._tick()
        self.assertEqual(self.prop(), "fr")
        self.assertEqual(self.events[0], ("auto_switched", ("Keyboard K380", "French — fr")))
        self.assertEqual(self.events[1][0], "state_changed")

        self.plug(AZERTY, QWERTY)
        await self.plugin._tick()
        self.assertEqual(self.prop(), "us")

        before = len(self.calls())
        await self.plugin._tick()  # rien n'a changé : aucune commande lancée
        self.assertEqual(len(self.calls()), before)

        self.plug(AZERTY)  # le QWERTY s'éteint : retour à l'AZERTY encore branché
        await self.plugin._tick()
        self.assertEqual(self.prop(), "fr")

    async def test_auto_switch_can_be_disabled(self):
        self.plug(AZERTY)
        await self.plugin.assign_keyboard(ID_AZERTY, "fr")
        await self.plugin.set_layout("us")
        await self.plugin.set_auto(False)
        self.plug()
        await self.plugin._tick()
        self.plug(AZERTY)
        await self.plugin._tick()
        self.assertEqual(self.prop(), "us")

    async def test_reapply_restores_layout_after_session_restart(self):
        await self.plugin.set_layout("us")
        os.unlink(os.path.join(self.dir, "prop"))  # gamescope a redémarré
        sys.modules.pop("main", None)
        fresh = importlib.import_module("main").Plugin()  # Decky aussi
        state = await fresh.reapply()
        self.assertEqual(self.prop(), "us")
        self.assertEqual(state["current"], "us")

        self.plug(AZERTY)
        await fresh.assign_keyboard(ID_AZERTY, "fr")
        await fresh.set_layout("us")
        await fresh.reapply()  # un clavier associé est branché : il l'emporte
        self.assertEqual(self.prop(), "fr")

    async def test_removing_a_favorite_drops_its_assignments(self):
        self.plug(AZERTY)
        await self.plugin.assign_keyboard(ID_AZERTY, "fr")
        state = await self.plugin.add_favorite("us:intl")
        self.assertEqual([f["spec"] for f in state["favorites"]], ["fr", "us", "us:intl"])
        state = await self.plugin.remove_favorite("fr")
        self.assertEqual([f["spec"] for f in state["favorites"]], ["us", "us:intl"])
        self.assertEqual(state["keyboards"][0]["layout"], "")

    async def test_watcher_task_starts_and_stops(self):
        await self.plugin._main()
        await asyncio.sleep(0.05)
        await self.plugin._unload()
        await asyncio.sleep(0)
        self.assertTrue(self.plugin.watcher.cancelled() or self.plugin.watcher.done())

    async def test_children_do_not_inherit_decky_library_path(self):
        self.fake("xprop", "#!/bin/sh\necho \"$LD_LIBRARY_PATH|$XDG_RUNTIME_DIR\" > \"$KLS_FAKE/env\"\n")
        os.environ.pop("XDG_RUNTIME_DIR", None)
        await self.plugin.set_layout("fr")
        self.assertEqual(Path(self.dir, "env").read_text().strip(), f"|/run/user/{os.getuid()}")


if __name__ == "__main__":
    unittest.main()
