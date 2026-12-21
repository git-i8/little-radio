"""Authentication initialization tests with a simulated Supervisor."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).parents[1] / "little_radio_audio"))
from setup_key import ensure_api_key, valid_key, announce_to_home_assistant


class TestKey(unittest.TestCase):
    def test_discovery_uses_supervisor_and_private_hostname(self):
        request=Mock(return_value={"uuid":"test"})
        key="test-key-that-is-long-enough-for-discovery"
        announce_to_home_assistant(key, request, lambda:"abc12345-little-radio-audio")
        request.assert_called_once_with("/discovery", "POST", {"service":"little_radio","config":{"host":"abc12345-little-radio-audio","port":8099,"api_key":key}})
    def test_discovery_hostname_fallback(self):
        request=Mock(side_effect=[{"slug":"local_little_radio_audio"},{"uuid":"test"}])
        announce_to_home_assistant("a-test-key-only-for-discovery",request,lambda:"unknown")
        self.assertEqual(request.call_args.args[2]["config"]["host"],"local-little-radio-audio")
    def test_existing_key_unchanged(self):
        request = Mock()
        key = "a-valid-private-key-for-test-only"
        self.assertEqual(ensure_api_key({"api_key": key}, request), key)
        request.assert_not_called()

    def test_blank_key_generated_and_saved_to_configuration(self):
        raw_options = {"api_key":"", "stations":[{"name":"A", "url":"!secret stream_url"}], "audio_output":"default"}
        request = Mock(side_effect=[{"options": raw_options}, {}])
        key = ensure_api_key({}, request)
        self.assertTrue(valid_key(key))
        request.assert_any_call("/addons/self/info")
        request.assert_any_call("/addons/self/options", "POST", {"options": {**raw_options, "api_key": key}})
        self.assertEqual(raw_options["api_key"], "")

    def test_failure_never_starts_unauthenticated(self):
        with self.assertRaisesRegex(RuntimeError, "Automatic key setup failed"):
            ensure_api_key({}, Mock(side_effect=RuntimeError("private detail")))

    def test_invalid_manual_key_rejected(self):
        for key in ("short", "a" * 24 + " ", "a" * 24 + "\n"):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                ensure_api_key({"api_key":key})

if __name__ == "__main__": unittest.main()
