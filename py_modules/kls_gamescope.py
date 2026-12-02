"""Dialogue avec gamescope, le compositeur du mode Gaming.

Depuis la version 3.16.29, gamescope reconstruit la disposition des claviers
physiques à chaud quand la propriété GAMESCOPE_KEYBOARD_LAYOUT de la fenêtre
racine change (valeur « disposition » ou « disposition:variante », vide pour
revenir au défaut du système). La variable de console `xkb_layout` fait la même
chose et sert de solution de repli quand xprop est absent.
"""

import asyncio
import os
import re

ATOM = "GAMESCOPE_KEYBOARD_LAYOUT"
DISPLAYS = (":0", ":1")
FEATURE_KEYBOARD_LAYOUT = 8  # gamescope_control.feature.keyboard_layout

SUPPORTED = "runtime"
UNSUPPORTED = "unsupported"
UNKNOWN = "unknown"


def parse_probe(output):
    """Lit la sortie de `gamescopectl` lancé sans argument."""
    version = re.search(r"version\s+(\S+)", output)
    features = re.findall(r"^\s*-\s.*\((\d+)\)\s+-\s+Version:", output, re.MULTILINE)
    supported = str(FEATURE_KEYBOARD_LAYOUT) in features
    return (SUPPORTED if supported else UNSUPPORTED), (version.group(1) if version else "")


def parse_xprop(output):
    """Valeur lue par `xprop -root ATOM`, ou None si la sortie est illisible."""
    if "not found" in output or "no such atom" in output:
        return ""
    match = re.search(r'=\s*"(.*)"\s*$', output.strip())
    return match.group(1) if match else None


class Gamescope:
    def __init__(self, logger):
        self.log = logger
        self.display = None  # écran X sur lequel xprop a fonctionné
        self._probe = None

    def _env(self, display=None):
        env = dict(os.environ)
        # Decky est un binaire PyInstaller : son LD_LIBRARY_PATH casse les
        # programmes du système lancés depuis un plugin.
        env.pop("LD_LIBRARY_PATH", None)
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        if display:
            env["DISPLAY"] = display
        return env

    async def _run(self, *argv, display=None, timeout=4):
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, env=self._env(display),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT)
        except OSError as error:
            return 127, str(error)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return 124, "délai dépassé"
        return proc.returncode, out.decode("utf-8", "replace")

    def _displays(self):
        return (self.display,) if self.display else DISPLAYS

    async def probe(self):
        """(prise en charge, version de gamescope)."""
        if self._probe:
            return self._probe
        code, out = await self._run("gamescopectl")
        if code != 0:
            return UNKNOWN, ""
        result = parse_probe(out)
        if result[0] == SUPPORTED:
            self._probe = result  # ne change pas tant que la session tourne
        return result

    async def set_layout(self, spec):
        """Applique la disposition ; une chaîne vide rend la main au système."""
        errors = []
        for display in self._displays():
            if spec:
                argv = ("xprop", "-display", display, "-root",
                        "-f", ATOM, "8u", "-set", ATOM, spec)
            else:
                argv = ("xprop", "-display", display, "-root", "-remove", ATOM)
            code, out = await self._run(*argv)
            if code == 0:
                self.display = display
                return True
            errors.append(f"xprop {display}: {out.strip()}")

        # Attention : gamescopectl envoie toujours une valeur, vide si on n'en
        # donne pas. Ne jamais l'appeler sans valeur pour « lire » la variable.
        code, out = await self._run("gamescopectl", "xkb_layout", spec)
        if code == 0:
            return True
        errors.append(f"gamescopectl: {out.strip()}")
        self.log.error("Impossible d'appliquer « %s » : %s", spec, " | ".join(errors))
        return False

    async def get_layout(self):
        """Disposition actuellement demandée à gamescope, None si illisible."""
        for display in self._displays():
            code, out = await self._run("xprop", "-display", display, "-root", ATOM)
            if code == 0:
                self.display = display
                return parse_xprop(out)
        return None
