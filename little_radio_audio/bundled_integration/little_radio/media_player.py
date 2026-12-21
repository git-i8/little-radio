"""Display and control the direct radio stream from Home Assistant."""
from homeassistant.components.media_player import MediaPlayerEntity, MediaPlayerEntityFeature, MediaPlayerDeviceClass, MediaPlayerState
from .const import DOMAIN
from .entity import RadioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([RadioPlayer(hass.data[DOMAIN][entry.entry_id], entry, "player")])


class RadioPlayer(RadioEntity, MediaPlayerEntity):
    _attr_name = None
    _attr_icon = "mdi:radio"
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_supported_features = (MediaPlayerEntityFeature.PLAY | MediaPlayerEntityFeature.PAUSE | MediaPlayerEntityFeature.STOP |
        MediaPlayerEntityFeature.TURN_ON | MediaPlayerEntityFeature.TURN_OFF |
        MediaPlayerEntityFeature.SELECT_SOURCE | MediaPlayerEntityFeature.VOLUME_SET |
        MediaPlayerEntityFeature.VOLUME_STEP | MediaPlayerEntityFeature.VOLUME_MUTE)

    @property
    def state(self):
        return MediaPlayerState(self.coordinator.data["state"])

    @property
    def source(self):
        return self.coordinator.data["station"]

    @property
    def source_list(self):
        return self.coordinator.data["stations"]

    @property
    def media_title(self):
        return (self.coordinator.data.get("title") or self.source) if self.coordinator.data["state"] != "off" else None

    @property
    def media_artist(self):
        return self.coordinator.data.get("artist") if self.coordinator.data["state"] != "off" else None

    @property
    def media_content_type(self):
        return "music" if self.media_title else None

    @property
    def volume_level(self):
        return self.coordinator.data["volume"]

    @property
    def is_volume_muted(self):
        return self.coordinator.data["muted"]

    @property
    def extra_state_attributes(self):
        return {"now_playing": self.coordinator.data.get("now_playing") or self.source,
                "audio_output": self.coordinator.data.get("output"),
                "audio_output_name": self.coordinator.data.get("output_selected"),
                "output_available": self.coordinator.data.get("output_available"),
                "playback_error": self.coordinator.data.get("error")}

    async def async_turn_on(self):
        await self.coordinator.async_command("play")

    async def async_turn_off(self):
        await self.coordinator.async_command("stop")

    async def async_media_play(self):
        await self.async_turn_on()

    async def async_media_pause(self):
        await self.coordinator.async_command("pause")

    async def async_media_stop(self):
        await self.async_turn_off()

    async def async_select_source(self, source):
        await self.coordinator.async_command("select", {"station": source})

    async def async_set_volume_level(self, volume):
        await self.coordinator.async_command("volume", {"volume": max(0, min(100, volume * 100))})

    async def async_volume_up(self):
        await self.async_set_volume_level(min(1, self.volume_level + 0.05))

    async def async_volume_down(self):
        await self.async_set_volume_level(max(0, self.volume_level - 0.05))

    async def async_mute_volume(self, mute):
        await self.coordinator.async_command("mute", {"muted": mute})
