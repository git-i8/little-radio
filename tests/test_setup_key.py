"""Authentication initialization tests with a simulated Supervisor."""
import json
import os
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).parents[1] / "little_radio_audio"))
from setup_key import (
    announce_to_home_assistant,
    ensure_api_key,
    register_discovery,
    supervisor_request,
    valid_key,
)


class TestKey(unittest.TestCase):
    def test_socket_discovery_without_supervisor_token(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, self.headers.get("Authorization"), data))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"result":"ok","data":{"uuid":"test"}}')

            def log_message(self, *args):
                pass

        key = "a-test-key-only-for-discovery"
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / "supervisor.sock")
            with UnixStreamServer(path, Handler) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                try:
                    with patch.dict(os.environ, {"SUPERVISOR_SOCKET": path}, clear=True):
                        result = announce_to_home_assistant(key, hostname=lambda: "local-little-radio-audio")
                finally:
                    server.shutdown()
                    thread.join()
        self.assertEqual(result, {"uuid": "test"})
        self.assertEqual(requests, [
            ("/discovery", None, {
                "service": "little_radio",
                "config": {"host": "local-little-radio-audio", "port": 8099, "api_key": key},
            })
        ])

    def test_legacy_supervisor_connection_sends_token(self):
        with (
            patch.dict(os.environ, {"HASSIO_TOKEN": "test-token"}, clear=True),
            patch("setup_key.HTTPConnection") as connect,
        ):
            connection = connect.return_value
            response = connection.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"result":"ok","data":{"slug":"local_little_radio_audio"}}'
            self.assertEqual(supervisor_request("/addons/self/info"), {"slug": "local_little_radio_audio"})
        connect.assert_called_once_with("supervisor", timeout=10)
        connection.request.assert_called_once_with(
            "GET", "/addons/self/info", body=None,
            headers={"Content-Type": "application/json", "Authorization": "Bearer test-token"},
        )
        connection.close.assert_called_once()

    def test_discovery_retries_after_temporary_failure(self):
        key = "a-test-key-only-for-discovery"
        stopping = Mock()
        stopping.is_set.return_value = False
        stopping.wait.return_value = False
        announce = Mock(side_effect=[OSError("response with private details"), {}])
        with self.assertLogs("little_radio", "WARNING") as warnings:
            register_discovery(key, stopping, announce)
        self.assertEqual(announce.call_count, 2)
        announce.assert_called_with(key)
        stopping.wait.assert_called_once_with(5)
        self.assertNotIn("private details", "\n".join(warnings.output))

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
