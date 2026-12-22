"""Control local Bluetooth audio devices through the host's BlueZ service."""
import asyncio
from contextlib import asynccontextmanager, suppress
import re
import threading

BLUEZ = "org.bluez"
ADAPTER = f"{BLUEZ}.Adapter1"
DEVICE = f"{BLUEZ}.Device1"
PROPERTIES = "org.freedesktop.DBus.Properties"
A2DP_SINK = "0000110b-0000-1000-8000-00805f9b34fb"
AGENT_PATH = "/little_radio/agent"
DEVICE_PATH = re.compile(r"/org/bluez/hci[0-9]+/dev_(?:[0-9A-F]{2}_){5}[0-9A-F]{2}")
SCAN_SECONDS = 8


class BluetoothError(Exception):
    pass


class BlueZError(Exception):
    pass


@asynccontextmanager
async def bluez_connection():
    from dbus_next import BusType
    from dbus_next.aio import MessageBus

    bus = MessageBus(bus_type=BusType.SYSTEM)
    try:
        await asyncio.wait_for(bus.connect(), timeout=4)
        yield BlueZ(bus)
    finally:
        bus.disconnect()
        if bus.unique_name is not None:
            with suppress(OSError, EOFError, TimeoutError):
                await asyncio.wait_for(bus.wait_for_disconnect(), timeout=1)


def audio_devices(objects, nearby=()):
    """Include A2DP sinks and likely audio outputs that haven't advertised services yet."""
    devices = []
    for path, interfaces in objects.items():
        if not DEVICE_PATH.fullmatch(path) or DEVICE not in interfaces:
            continue
        props = interfaces[DEVICE]
        paired = bool(props.get("Paired") or props.get("Bonded"))
        if not paired and path not in nearby:
            continue
        # Classic Bluetooth Audio/Video device classes for headsets, speakers and headphones.
        audio_class = props.get("Class", 0) & 0x1FFC
        if A2DP_SINK not in props.get("UUIDs", []) and audio_class not in {0x404, 0x408, 0x414, 0x418, 0x41C, 0x428}:
            continue
        address = path.split("/dev_", 1)[1].replace("_", ":")
        devices.append({"id": path, "address": address, "name": props.get("Alias") or address, "paired": paired})
    return sorted(devices, key=lambda row: (not row["paired"], row["name"].casefold(), row["id"]))


class BlueZ:
    def __init__(self, bus):
        self.bus = bus
        self.owner = None

    async def call(self, path, interface, member, signature="", body=(), timeout=4):
        from dbus_next import Message, MessageType

        reply = await asyncio.wait_for(self.bus.call(Message(
            destination=self.owner or BLUEZ, path=path, interface=interface, member=member,
            signature=signature, body=list(body),
        )), timeout)
        if reply.message_type == MessageType.ERROR:
            raise BlueZError(reply.error_name)
        self.owner = reply.sender
        return reply.body

    async def objects(self):
        rows, = await self.call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
        return {path: {interface: {key: value.value for key, value in props.items()}
                       for interface, props in interfaces.items()} for path, interfaces in rows.items()}

    async def scan(self, objects):
        from dbus_next import Variant

        powered = [path for path, interfaces in objects.items()
                   if interfaces.get(ADAPTER, {}).get("Powered")]
        if not powered:
            raise BluetoothError("No powered local Bluetooth adapter is available on Home Assistant.")
        started = set()
        try:
            for path in powered:
                try:
                    await self.call(path, ADAPTER, "SetDiscoveryFilter", "a{sv}", ({"Transport": Variant("s", "bredr")},))
                    await self.call(path, ADAPTER, "StartDiscovery")
                    started.add(path)
                except (BlueZError, TimeoutError):
                    continue
            if not started:
                raise BluetoothError("Could not scan for speakers. Check the Home Assistant Bluetooth adapter.")
            await asyncio.sleep(SCAN_SECONDS)
            found = await self.objects()
            nearby = {path for path, interfaces in found.items()
                      if (device := interfaces.get(DEVICE)) and device.get("Adapter") in started and "RSSI" in device}
            return found, nearby
        finally:
            for path in started:
                with suppress(BlueZError, TimeoutError):
                    await self.call(path, ADAPTER, "StopDiscovery", timeout=1)

    async def pair(self, path):
        from dbus_next import Message, MessageType

        owner = self.owner

        def pairing_agent(message):
            if (message.message_type != MessageType.METHOD_CALL or message.sender != owner
                    or message.interface != f"{BLUEZ}.Agent1" or message.path != AGENT_PATH):
                return None
            if message.member in {"Cancel", "Release"}:
                return Message.new_method_return(message)
            return Message.new_error(message, f"{BLUEZ}.Error.Rejected", "Little Radio supports Just Works pairing")

        self.bus.add_message_handler(pairing_agent)
        await self.call("/org/bluez", f"{BLUEZ}.AgentManager1", "RegisterAgent", "os", (AGENT_PATH, "NoInputNoOutput"))
        try:
            await self.call(path, DEVICE, "Pair", timeout=22)
        except BlueZError as exc:
            if str(exc).rsplit(".", 1)[-1] != "AlreadyExists":
                raise BluetoothError(
                    "Pairing failed. Put the speaker in pairing mode and try again. "
                    "Use Home Assistant host pairing for speakers that require a PIN or passkey."
                ) from exc
        except TimeoutError as exc:
            with suppress(BlueZError, TimeoutError):
                await self.call(path, DEVICE, "CancelPairing", timeout=1)
            raise BluetoothError("Pairing timed out. Put the speaker in pairing mode and try again.") from exc

    async def connect_audio(self, path):
        try:
            await self.call(path, DEVICE, "ConnectProfile", "s", (A2DP_SINK,), timeout=18)
        except BlueZError as exc:
            if str(exc).rsplit(".", 1)[-1] not in {"AlreadyConnected", "InProgress"}:
                raise BluetoothError(
                    "Could not connect Bluetooth audio. Turn on the speaker and disconnect it from other devices."
                ) from exc


class BluetoothAudio:
    def __init__(self, use_output):
        self._use_output = use_output
        self._lock = threading.Lock()
        self._nearby = set()

    def run(self, action, device=None):
        if not self._lock.acquire(blocking=False):
            raise BluetoothError("Another Bluetooth operation is in progress.")
        try:
            result = asyncio.run(self._session(action, device))
            if action == "connect":
                self._use_output(result["address"])
            return result
        finally:
            self._lock.release()

    async def _session(self, action, device):
        from dbus_next import Variant
        from dbus_next.errors import AuthError, InvalidAddressError

        try:
            async with bluez_connection() as bluez:
                objects = await bluez.objects()
                if action == "scan":
                    objects, self._nearby = await bluez.scan(objects)
                devices = audio_devices(objects, self._nearby)
                if action != "connect":
                    return {"devices": devices}

                target = next((row for row in devices if row["id"] == device), None)
                if target is None:
                    raise BluetoothError("Choose a paired speaker or scan for nearby speakers again.")
                adapter = objects[device][DEVICE].get("Adapter")
                if not objects.get(adapter, {}).get(ADAPTER, {}).get("Powered"):
                    raise BluetoothError("The speaker's Bluetooth adapter is off or unavailable.")
                if not target["paired"]:
                    await bluez.pair(device)
                    await bluez.call(device, PROPERTIES, "Set", "ssv", (DEVICE, "Trusted", Variant("b", True)))
                await bluez.connect_audio(device)
                return target
        except TimeoutError as exc:
            raise BluetoothError("Bluetooth did not respond in time. Try again with the speaker turned on.") from exc
        except (AuthError, BlueZError, InvalidAddressError, OSError, EOFError) as exc:
            raise BluetoothError("Could not access Bluetooth on Home Assistant. Check the local adapter and app access.") from exc
