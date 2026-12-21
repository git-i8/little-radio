"""Synchronize all radio entities with the private playback app."""
import asyncio
from datetime import timedelta
import logging

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import RadioAPIError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class RadioCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, api, entry):
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(seconds=4))
        self.api = api
        self._lock = asyncio.Lock()

    async def _async_update_data(self):
        async with self._lock:
            try:
                return await self.api.state()
            except RadioAPIError as exc:
                raise UpdateFailed(str(exc)) from exc

    async def async_command(self, command, data=None):
        async with self._lock:
            try:
                fresh = await self.api.command(command, data)
            except RadioAPIError as exc:
                raise HomeAssistantError(str(exc)) from exc
            self.async_set_updated_data(fresh)
