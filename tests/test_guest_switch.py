"""Test preset entity behavior with minimal HA platform stubs."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

PATH = Path(__file__).parents[1] / "little_radio_audio/bundled_integration/little_radio/switch.py"


class EntityStub:
    def __init__(self, coordinator, entry, suffix):
        self.coordinator = coordinator
        self._attr_unique_id = entry.entry_id + "_" + suffix

    @property
    def available(self):
        return self.coordinator.last_update_success


class SwitchStub:
    pass


def load_switch():
    package = "_little_radio_preset_test"
    modules = {}
    for name in ("homeassistant", "homeassistant.components", "homeassistant.components.switch",
                 "homeassistant.core", package, package + ".const", package + ".entity"):
        modules[name] = types.ModuleType(name)
    modules["homeassistant.components.switch"].SwitchEntity = SwitchStub
    modules["homeassistant.core"].callback = lambda f: f
    modules[package + ".const"].DOMAIN = "little_radio"
    modules[package + ".entity"].RadioEntity = EntityStub
    spec = importlib.util.spec_from_file_location(package + ".switch", PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


switch = load_switch()


class TestGuestSwitch(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.coordinator = Mock()
        self.coordinator.data = {"stations": ["A", "B"], "station": "B", "state": "playing"}
        self.coordinator.last_update_success = True
        self.coordinator.async_command = AsyncMock()
        self.entry = Mock(entry_id="entry")

    async def test_preset_command_and_state(self):
        a = switch.RadioPresetSwitch(self.coordinator, self.entry, "A")
        b = switch.RadioPresetSwitch(self.coordinator, self.entry, "B")
        self.assertFalse(a.is_on)
        self.assertTrue(b.is_on)
        self.assertNotEqual(a._attr_unique_id, b._attr_unique_id)
        self.assertEqual(a._attr_unique_id, switch.RadioPresetSwitch(self.coordinator, self.entry, "A")._attr_unique_id)
        await a.async_turn_on()
        self.coordinator.async_command.assert_awaited_with("play_station", {"station": "A"})
        await b.async_turn_off()
        self.coordinator.async_command.assert_awaited_with("stop_station", {"station": "B"})
        self.coordinator.data["stations"] = ["A"]
        self.assertFalse(b.available)

    async def test_new_station_gets_switch_without_duplicates(self):
        hass = Mock(data={"little_radio": {"entry": self.coordinator}})
        add = Mock()
        await switch.async_setup_entry(hass, self.entry, add)
        self.assertEqual(len(add.call_args.args[0]), 2)
        listener = self.coordinator.async_add_listener.call_args.args[0]
        self.coordinator.data["stations"] = ["B", "A", "C"]
        listener()
        self.assertEqual([e.station for e in add.call_args.args[0]], ["C"])
        count = add.call_count
        listener()
        self.assertEqual(add.call_count, count)

    async def test_preset_switches_opt_in(self):
        hass = Mock(data={"little_radio": {"entry": self.coordinator}})
        add = Mock()
        self.coordinator.data["station_switches"] = False
        await switch.async_setup_entry(hass, self.entry, add)
        add.assert_called_once()
        self.assertIsInstance(add.call_args.args[0][0], switch.RadioSwitch)

        listener = self.coordinator.async_add_listener.call_args.args[0]
        self.coordinator.data["station_switches"] = True
        listener()
        preset = add.call_args.args[0][0]
        self.assertIsInstance(preset, switch.RadioPresetSwitch)
        self.assertTrue(preset.available)
        self.coordinator.data["station_switches"] = False
        self.assertFalse(preset.available)

if __name__ == "__main__":
    unittest.main()
