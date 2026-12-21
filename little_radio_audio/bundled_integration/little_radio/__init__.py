"""Little Radio direct audio integration."""
import logging
from homeassistant.const import Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import RadioAPI
from .const import CONF_API_KEY, CONF_HOST, DOMAIN
from .coordinator import RadioCoordinator

PLATFORMS = [Platform.MEDIA_PLAYER, Platform.SWITCH, Platform.SELECT]
_LOGGER = logging.getLogger(__name__)


async def async_migrate_entry(hass, entry):
    if entry.version == 2:
        return True
    _LOGGER.error("Little Radio v1 and v2 use different audio backends. Remove the v1 integration entry and add Little Radio again to connect to the new audio app.")
    return False


async def async_setup_entry(hass, entry):
    api = RadioAPI(async_get_clientsession(hass), entry.data[CONF_API_KEY], entry.data.get(CONF_HOST))
    coordinator = RadioCoordinator(hass, api, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)
        return True
    return False
