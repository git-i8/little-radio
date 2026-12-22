"""Forward Bluetooth media buttons from BlueZ to the selected radio output."""
import asyncio
import logging

from dbus_next import Message, MessageType, Variant
from dbus_next.constants import PropertyAccess
from dbus_next.errors import AuthError, InvalidAddressError
from dbus_next.service import ServiceInterface, dbus_property, method

from bluetooth_audio import DEVICE, BlueZError, bluez_connection

LOG = logging.getLogger("little_radio")
MEDIA = "org.bluez.Media1"
PLAYER = "org.mpris.MediaPlayer2.Player"
PLAYER_PATH = "/org/mpris/MediaPlayer2"
REFRESH_SECONDS = 2


class BluetoothPlayer(ServiceInterface):
    def __init__(self, radio, stopping):
        super().__init__(PLAYER)
        self.radio = radio
        self.stopping = stopping
        self.address = None
        self.status = "Stopped"
        self.lock = asyncio.Lock()

    @dbus_property(access=PropertyAccess.READ)
    def PlaybackStatus(self) -> "s":
        return self.status

    def update_status(self, status):
        if status != self.status:
            self.status = status
            self.emit_properties_changed({"PlaybackStatus": status})

    async def _command(self, toggle):
        async with self.lock:
            if self.address and not self.stopping.is_set():
                status = await asyncio.to_thread(self.radio.bluetooth_button, self.address, toggle)
                if status is not None:
                    self.update_status(status)

    @method()
    async def Play(self):
        await self._command(toggle=False)

    @method()
    async def Pause(self):
        # The UE Boom sends Pause for its physical play/pause button.
        await self._command(toggle=True)

    @method()
    async def PlayPause(self):
        await self._command(toggle=True)


def connected_adapter(objects, address):
    for interfaces in objects.values():
        device = interfaces.get(DEVICE, {})
        adapter = device.get("Adapter")
        if (device.get("Address") == address and device.get("Connected")
                and MEDIA in objects.get(adapter, {})):
            return adapter
    return None


async def _serve(bluez, radio, stopping):
    player = BluetoothPlayer(radio, stopping)
    bluez.bus.export(PLAYER_PATH, player)

    def check_sender(message):
        if (message.message_type == MessageType.METHOD_CALL and message.path == PLAYER_PATH
                and message.interface == PLAYER and message.sender != bluez.owner):
            return Message.new_error(message, "org.freedesktop.DBus.Error.AccessDenied", "Expected BlueZ")
        return None

    bluez.bus.add_message_handler(check_sender)
    adapter = None
    while not stopping.is_set():
        async with player.lock:
            address, status = await asyncio.to_thread(radio.bluetooth_playback)
            if address is None:
                return
            target = connected_adapter(await bluez.objects(), address)
            if target != adapter:
                player.address = None
                if adapter:
                    await bluez.call(adapter, MEDIA, "UnregisterPlayer", "o", (PLAYER_PATH,))
                adapter = target
                if adapter:
                    props = {name: Variant("b", True) for name in ("CanControl", "CanPlay", "CanPause")}
                    props["PlaybackStatus"] = Variant("s", status)
                    await bluez.call(adapter, MEDIA, "RegisterPlayer", "oa{sv}", (PLAYER_PATH, props))
                    LOG.info("Bluetooth media buttons enabled for %s", address)
            player.address = address if adapter else None
            player.update_status(status)
        await asyncio.sleep(REFRESH_SECONDS)


async def _watch(radio, stopping):
    reported_error = None
    while not stopping.is_set():
        address, _ = await asyncio.to_thread(radio.bluetooth_playback)
        if address:
            try:
                async with bluez_connection() as bluez:
                    await _serve(bluez, radio, stopping)
                reported_error = None
            except (AuthError, BlueZError, InvalidAddressError, OSError, EOFError, TimeoutError) as exc:
                if str(exc) != reported_error:
                    LOG.warning("Bluetooth media buttons unavailable: %s", exc)
                    reported_error = str(exc)
        if not stopping.is_set():
            await asyncio.sleep(REFRESH_SECONDS)


def watch_bluetooth_player(radio, stopping):
    asyncio.run(_watch(radio, stopping))
