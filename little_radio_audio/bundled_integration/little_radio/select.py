"""Station dropdown for guest dashboards."""
from homeassistant.components.select import SelectEntity
from .const import DOMAIN
from .entity import RadioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([RadioSelect(coordinator, entry, "station"),
                        RadioOutputSelect(coordinator, entry, "output")])


class RadioSelect(RadioEntity, SelectEntity):
    _attr_name = "Station"
    _attr_icon = "mdi:radio-tower"

    @property
    def options(self):
        return self.coordinator.data["stations"]

    @property
    def current_option(self):
        return self.coordinator.data["station"]

    async def async_select_option(self, option):
        await self.coordinator.async_command("select", {"station": option})


class RadioOutputSelect(RadioEntity, SelectEntity):
    _attr_name = "Audio output"
    _attr_icon = "mdi:speaker"

    @property
    def options(self):
        return self.coordinator.data["outputs"]

    @property
    def current_option(self):
        return self.coordinator.data["output_selected"]

    async def async_select_option(self, option):
        await self.coordinator.async_command("output", {"output": option})
