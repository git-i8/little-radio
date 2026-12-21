"""Connect to the Little Radio audio app through Supervisor discovery or manual setup."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import selector

from .api import RadioAPI, RadioAPIError, RadioAuthError, normalize_host
from .const import CONF_API_KEY, CONF_HOST, DOMAIN, LOCAL_HOST, REPOSITORY_HOST


def schema(host=REPOSITORY_HOST):
    return vol.Schema({
        vol.Required(CONF_HOST, default=host): selector.TextSelector(),
        vol.Required(CONF_API_KEY): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
    })


def valid_key(key):
    return isinstance(key, str) and 24 <= len(key) <= 128 and all(33 <= ord(c) <= 126 for c in key)


class LittleRadioConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    async def _validate(self, user_input):
        try:
            host = normalize_host(user_input.get(CONF_HOST))
        except ValueError:
            return {CONF_HOST: "invalid_host"}
        key = user_input.get(CONF_API_KEY, "")
        if not valid_key(key):
            return {CONF_API_KEY: "invalid_auth"}
        try:
            await RadioAPI(async_get_clientsession(self.hass), key, host).state()
        except RadioAuthError:
            return {CONF_API_KEY: "invalid_auth"}
        except RadioAPIError:
            return {"base": "cannot_connect"}
        user_input[CONF_HOST] = host
        return {}

    async def async_step_hassio(self, discovery_info):
        # Discovery is sent over the authenticated Supervisor channel, not a public service.
        config = discovery_info.config
        try:
            host = normalize_host(config.get("host"))
            expected_host = normalize_host(discovery_info.slug)
        except (ValueError, AttributeError):
            return self.async_abort(reason="invalid_discovery")
        if (host != expected_host or config.get("port") != 8099 or not valid_key(config.get("api_key"))):
            return self.async_abort(reason="invalid_discovery")
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        self._discovered_data = {CONF_HOST:host, CONF_API_KEY:config["api_key"]}
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(self, user_input=None):
        errors = {}
        if user_input is not None:
            errors = await self._validate(self._discovered_data)
            if not errors:
                return self.async_create_entry(title="Little Radio", data=self._discovered_data)
            errors = {"base": "cannot_connect" if "base" in errors else "invalid_auth"}
        return self.async_show_form(step_id="hassio_confirm", errors=errors)

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors = {}
        if user_input is not None:
            errors = await self._validate(user_input)
            if not errors:
                return self.async_create_entry(title="Little Radio", data=user_input)
        return self.async_show_form(step_id="user", data_schema=schema(), errors=errors)

    async def async_step_reconfigure(self, user_input=None):
        errors = {}
        if user_input is not None:
            errors = await self._validate(user_input)
            if not errors:
                return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data_updates=user_input)
        entry = self._get_reconfigure_entry()
        return self.async_show_form(step_id="reconfigure", data_schema=schema(entry.data.get(CONF_HOST, LOCAL_HOST)), errors=errors)
