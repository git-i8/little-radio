"""Power and preset switches for guest dashboards such as HAPass."""
import hashlib

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback

from .const import DOMAIN
from .entity import RadioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([RadioSwitch(coordinator, entry, "power")])
    seen = set()

    @callback
    def add_presets():
        if not coordinator.data.get("station_switches", True):
            return
        new_entities = []
        for station in coordinator.data.get("stations", []):
            if station not in seen:
                seen.add(station)
                new_entities.append(RadioPresetSwitch(coordinator, entry, station))
        if new_entities:
            async_add_entities(new_entities)

    add_presets()
    entry.async_on_unload(coordinator.async_add_listener(add_presets))


class RadioSwitch(RadioEntity, SwitchEntity):
    _attr_name = "Power"
    _attr_icon = "mdi:radio"

    @property
    def is_on(self):
        return self.coordinator.data["state"] != "off"

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_command("play")

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_command("stop")


class RadioPresetSwitch(RadioEntity, SwitchEntity):
    """One switch per station, with state driven by the single radio player."""

    _attr_icon = "mdi:radio-tower"

    def __init__(self, coordinator, entry, station):
        # Stable even when other presets are added or reordered. Renaming a
        # preset intentionally creates a different entity.
        suffix = "preset_" + hashlib.sha256(station.encode()).hexdigest()
        super().__init__(coordinator, entry, suffix)
        self.station = station
        self._attr_name = f"Station {station}"

    @property
    def available(self):
        return (super().available and self.coordinator.data.get("station_switches", True)
                and self.station in self.coordinator.data.get("stations", []))

    @property
    def is_on(self):
        data = self.coordinator.data
        return data.get("station") == self.station and data.get("state") in {"playing", "paused", "buffering"}

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_command("play_station", {"station": self.station})

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_command("stop_station", {"station": self.station})
