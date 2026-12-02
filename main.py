import asyncio
import os

import decky

import kls_core as core
from kls_gamescope import Gamescope

POLL_SECONDS = 2


class Plugin:
    def _init(self):
        if getattr(self, "_ready", False):
            return
        self.config = core.Config(
            os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "config.json"))
        self.catalog = core.load_catalog()
        self.gamescope = Gamescope(decky.logger)
        self.seen = None  # identifiants des claviers vus au dernier passage
        self.error = ""
        self._ready = True

    async def _main(self):
        self._init()
        self.watcher = asyncio.get_event_loop().create_task(self._watch())
        decky.logger.info("Keyboard Layout Switcher démarré")

    async def _unload(self):
        watcher = getattr(self, "watcher", None)
        if watcher:
            watcher.cancel()

    async def _uninstall(self):
        pass

    # --- surveillance des claviers -------------------------------------------

    async def _watch(self):
        while True:
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                decky.logger.exception("Erreur pendant la surveillance des claviers")
            await asyncio.sleep(POLL_SECONDS)

    async def _tick(self):
        keyboards = core.list_keyboards()
        ids = {kb["id"] for kb in keyboards}
        if self.seen is None:
            # Premier passage : l'interface applique la disposition à son chargement.
            self.seen = ids
            return
        if ids == self.seen:
            return
        added = ids - self.seen
        self.seen = ids

        if self.config.auto:
            target = core.pick_target(keyboards, self.config.keyboards)
            if target:
                keyboard, layout = target
                previous = self.config.current
                if layout != previous or keyboard["id"] in added:
                    if await self._apply(layout) and layout != previous:
                        await decky.emit("auto_switched", keyboard["name"],
                                         core.spec_label(layout, self.catalog))
        await decky.emit("state_changed", await self._state())

    async def _apply(self, spec):
        ok = await self.gamescope.set_layout(spec)
        if ok:
            self.error = ""
            if spec != self.config.current:
                self.config.current = spec
                self.config.save()
        else:
            self.error = "Impossible de joindre gamescope (voir le journal du plugin)."
        return ok

    # --- état envoyé à l'interface -------------------------------------------

    def _option(self, spec):
        return {"spec": spec, "label": core.spec_label(spec, self.catalog)}

    async def _state(self):
        connected = core.list_keyboards()
        connected_ids = {kb["id"] for kb in connected}
        keyboards = []
        for kb in reversed(connected):  # le plus récemment branché en premier
            saved = self.config.keyboards.get(kb["id"], {})
            keyboards.append({"id": kb["id"], "name": kb["name"], "bus": kb["bus"],
                              "connected": True, "layout": saved.get("layout", "")})
        for kid, saved in self.config.keyboards.items():
            if kid not in connected_ids:
                keyboards.append({"id": kid, "name": saved["name"], "bus": "",
                                  "connected": False, "layout": saved["layout"]})

        active = await self.gamescope.get_layout()
        if active is None:
            active = self.config.current
        support, version = await self.gamescope.probe()
        return {
            "support": support,
            "gamescope_version": version,
            "current": active,
            "current_label": core.spec_label(active, self.catalog) if active else "",
            "favorites": [self._option(spec) for spec in self.config.favorites],
            "keyboards": keyboards,
            "auto": self.config.auto,
            "error": self.error,
        }

    def _check(self, spec):
        if not core.is_valid_spec(spec, self.catalog):
            raise ValueError(f"Disposition inconnue : {spec!r}")

    # --- méthodes appelées depuis l'interface --------------------------------

    async def get_state(self):
        self._init()
        return await self._state()

    async def get_catalog(self):
        self._init()
        return self.catalog

    async def reapply(self):
        """Appelée à chaque chargement de l'interface Steam : gamescope oublie
        la disposition quand la session redémarre."""
        self._init()
        spec = self.config.current
        if self.config.auto:
            target = core.pick_target(core.list_keyboards(), self.config.keyboards)
            if target:
                spec = target[1]
        if spec:
            await self._apply(spec)
        return await self._state()

    async def set_layout(self, spec: str):
        """Applique une disposition ; chaîne vide = défaut du système."""
        self._init()
        if spec:
            self._check(spec)
        await self._apply(spec)
        return await self._state()

    async def assign_keyboard(self, keyboard_id: str, spec: str):
        """Associe une disposition à un clavier ; chaîne vide = oublier."""
        self._init()
        if not spec:
            self.config.keyboards.pop(keyboard_id, None)
            self.config.save()
            return await self._state()

        self._check(spec)
        connected = {kb["id"]: kb for kb in core.list_keyboards()}
        name = keyboard_id
        if keyboard_id in connected:
            name = connected[keyboard_id]["name"]
        elif keyboard_id in self.config.keyboards:
            name = self.config.keyboards[keyboard_id]["name"]
        self.config.keyboards[keyboard_id] = {"name": name, "layout": spec}
        self.config.save()
        if keyboard_id in connected:
            await self._apply(spec)
        return await self._state()

    async def set_auto(self, enabled: bool):
        self._init()
        self.config.auto = bool(enabled)
        self.config.save()
        return await self._state()

    async def add_favorite(self, spec: str):
        self._init()
        self._check(spec)
        if spec not in self.config.favorites:
            self.config.favorites.append(spec)
            self.config.save()
        return await self._state()

    async def remove_favorite(self, spec: str):
        self._init()
        if spec in self.config.favorites:
            self.config.favorites.remove(spec)
            # Un clavier ne peut pas rester associé à une disposition retirée.
            self.config.keyboards = {
                kid: kb for kid, kb in self.config.keyboards.items()
                if kb["layout"] != spec
            }
            self.config.save()
        return await self._state()
