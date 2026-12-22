"""App API and playback state machine tests (simulated MPV and PulseAudio)."""
from contextlib import closing
import http.client
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import tempfile
import sys
import threading
import unittest
from unittest.mock import Mock, patch

source = Path(__file__).parents[1] / "little_radio_audio/radio_engine.py"
sys.path.insert(0, str(source.parent))
spec = importlib.util.spec_from_file_location("radio_engine", source)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)

OPTIONS = {"audio_output": "bluez_sink.00_11_22_33_44_55.a2dp_sink", "initial_volume": 70,
           "stations": [{"name": "A", "url": "https://example.org/a.m3u8"}, {"name": "B", "url": "https://example.org/b.aac"}]}
KEY = "test-only-key-not-for-production-0123"


class FakeProcess:
    returncode = None
    def poll(self): return self.returncode
    def terminate(self): self.returncode = 0
    def kill(self): self.returncode = -9
    def wait(self, timeout=None): return self.returncode


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        directory = Path(self.tmp.name)
        self.radio = engine.MPVRadio(OPTIONS, directory / "state.json", directory / "sock")
        self.sinks = patch.object(self.radio, "_list_outputs", return_value={OPTIONS["audio_output"]: "Bluetooth speaker", "alsa_output.usb": "USB speaker"}).start()
        self.ipc = patch.object(self.radio, "_ipc", return_value=False).start()
        self.popen = patch.object(engine.subprocess, "Popen", side_effect=lambda *a, **kw: FakeProcess()).start()

    def tearDown(self):
        self.radio.stop()
        patch.stopall()
        self.tmp.cleanup()

    def test_selection_off_and_switch_live(self):
        self.radio.select("B")
        self.popen.assert_not_called()
        self.radio.play()
        args = self.popen.call_args.args[0]
        self.assertIn("--network-timeout=30", args)
        self.assertIn("--cache-secs=15", args)
        self.assertIn("--cache-pause-initial=yes", args)
        self.assertIn("--audio-device=pulse/" + OPTIONS["audio_output"], args)
        self.assertEqual(args[-1], "https://example.org/b.aac")
        self.assertEqual(self.radio.snapshot()["state"], "playing")
        first = self.radio._proc
        self.radio.select("A")
        self.assertEqual(first.returncode, 0)
        self.assertEqual(self.popen.call_args.args[0][-1], "https://example.org/a.m3u8")
        self.radio.stop()
        self.assertEqual(self.radio.snapshot()["state"], "off")

    def test_guest_preset_switches_only_control_the_named_station(self):
        self.radio.play_station("B")
        self.assertEqual(self.radio.snapshot()["station"], "B")
        self.assertEqual(self.radio.snapshot()["state"], "playing")
        first = self.radio._proc
        self.radio.stop_station("A")
        self.assertIs(self.radio._proc, first)
        self.radio.pause()
        self.radio.play_station("B")
        self.assertEqual(self.radio.snapshot()["state"], "playing")
        self.radio.play_station("A")
        self.assertEqual(first.returncode, 0)
        self.assertEqual(self.radio.snapshot()["station"], "A")
        self.radio.stop_station("B")
        self.assertEqual(self.radio.snapshot()["state"], "playing")
        self.radio.stop_station("A")
        self.assertEqual(self.radio.snapshot()["state"], "off")

    def test_guest_preset_rejects_unknown_url(self):
        with self.assertRaises(engine.BadRequest):
            self.radio.play_station("https://unapproved.example/")
        with self.assertRaises(engine.BadRequest):
            self.radio.stop_station("unconfigured")
        self.popen.assert_not_called()

    def test_reject_unknown_preset(self):
        with self.assertRaises(engine.BadRequest): self.radio.select("https://unapproved.example/")
        self.popen.assert_not_called()

    def test_unavailable_speaker(self):
        self.sinks.return_value = {}
        with self.assertRaises(engine.RadioError): self.radio.play()
        self.popen.assert_not_called()
        self.assertFalse(self.radio.snapshot()["output_available"])

    def test_speaker_disconnect_stops(self):
        self.radio.play()
        self.sinks.return_value = {}
        self.assertEqual(self.radio.snapshot()["state"], "off")
        self.assertIsNone(self.radio._proc)

    def test_bluetooth_reconnect_waits_for_matching_sink_and_preserves_selection(self):
        previous_sink = OPTIONS["audio_output"]
        self.radio.play()
        self.sinks.return_value = {}
        self.assertEqual(self.radio.snapshot()["state"], "off")
        self.assertEqual(self.radio.snapshot()["output_bluetooth_address"], "00:11:22:33:44:55")
        self.assertEqual(self.radio.output, previous_sink)
        new_sink = "bluez_output.00_11_22_33_44_55.1"
        other_sink = "bluez_sink.00_11_22_33_44_56.a2dp_sink"
        self.sinks.side_effect = [
            {other_sink: "Same name"},
            {other_sink: "Same name", new_sink: "Same name"},
        ]
        with patch.object(engine.time, "sleep"):
            self.radio.use_bluetooth_output("00:11:22:33:44:55")
        self.sinks.side_effect = None
        self.sinks.return_value = {new_sink: "Same name"}
        state = self.radio.snapshot()
        self.assertEqual(state["output"], new_sink)
        self.assertTrue(state["output_available"])
        self.assertIsNone(state["error"])
        self.assertEqual(state["state"], "off")
        self.assertEqual(self.popen.call_count, 1)
        restored = engine.MPVRadio(OPTIONS, self.radio.state_path, self.radio.socket_path)
        self.assertEqual(restored.output, new_sink)

    def test_bluetooth_pause_button_toggles_playback(self):
        address = "00:11:22:33:44:55"
        self.assertEqual(self.radio.bluetooth_playback(), (address, "Stopped"))
        self.assertEqual(self.radio.bluetooth_button(address, toggle=True), "Playing")
        self.assertEqual(self.radio.bluetooth_button(address, toggle=True), "Paused")
        self.ipc.assert_called_with(["set_property", "pause", True])
        self.assertEqual(self.radio.bluetooth_button(address, toggle=True), "Playing")
        self.ipc.assert_called_with(["set_property", "pause", False])
        self.assertEqual(self.radio.bluetooth_button(address, toggle=False), "Playing")
        self.assertEqual(self.popen.call_count, 1)

    def test_bluetooth_pause_button_cancels_stream_retry(self):
        self.radio.play()
        self.radio._proc.returncode = 0
        self.radio.monitor_playback()
        self.assertIsNotNone(self.radio._retry_at)
        self.assertEqual(self.radio.bluetooth_button("00:11:22:33:44:55", toggle=True), "Paused")
        self.assertIsNone(self.radio._retry_at)
        self.assertEqual(self.popen.call_count, 1)

    def test_bluetooth_button_matches_current_output_including_system_default(self):
        address = "00:11:22:33:44:55"
        self.radio.select_output("USB speaker")
        self.assertIsNone(self.radio.bluetooth_button(address, toggle=True))
        self.popen.assert_not_called()
        self.radio.select_output("System default")
        with patch.object(engine.subprocess, "run") as run:
            run.return_value.stdout = OPTIONS["audio_output"] + "\n"
            self.assertEqual(self.radio.bluetooth_playback(), (address, "Stopped"))
            self.assertEqual(self.radio.bluetooth_button(address, toggle=True), "Playing")
            run.return_value.stdout = "alsa_output.usb\n"
            self.assertIsNone(self.radio.bluetooth_button(address, toggle=True))
            self.assertEqual(self.radio.bluetooth_playback(), (None, "Playing"))

    def test_volume_and_mute_only_mpv(self):
        self.radio.play()
        self.radio.set_volume(36)
        self.ipc.assert_called_with(["set_property", "volume", 36])
        self.radio.set_mute(True)
        self.ipc.assert_called_with(["set_property", "mute", True])
        self.assertEqual(self.radio.snapshot()["volume"], .36)
        self.assertTrue(self.radio.snapshot()["muted"])
        self.radio.stop()
        self.radio.select("B")
        restored = engine.MPVRadio(OPTIONS, self.radio.state_path, self.radio.socket_path)
        self.assertEqual(restored.selected, "B")
        self.assertEqual(restored.volume, 36)
        self.assertTrue(restored.muted)
        self.assertIsNone(restored._proc)

    def test_stalled_stream(self):
        self.radio.play()
        self.ipc.return_value = True
        self.radio._started -= 45
        self.assertEqual(self.radio.snapshot()["state"], "buffering")
        self.assertIsNone(self.radio._proc)
        self.assertIn("Reconnecting", self.radio._error)

    def test_clean_mpv_exit_retries_with_backoff_and_same_settings(self):
        self.radio.play_station("B")
        self.radio.select_output("USB speaker")
        self.radio.set_volume(28)
        self.radio.set_mute(True)
        clock = patch.object(engine.time, "monotonic", return_value=100).start()
        self.radio._proc.returncode = 0
        self.radio.monitor_playback()
        attempts = self.popen.call_count
        clock.return_value = 101
        self.radio.monitor_playback()
        self.assertEqual(self.popen.call_count, attempts)
        clock.return_value = 102
        self.radio.monitor_playback()
        args = self.popen.call_args.args[0]
        self.assertEqual(self.popen.call_count, attempts + 1)
        self.assertIn("--audio-device=pulse/alsa_output.usb", args)
        self.assertIn("--volume=28", args)
        self.assertIn("--mute=yes", args)
        self.assertEqual(args[-1], "https://example.org/b.aac")
        self.radio._proc.returncode = 0
        self.radio.monitor_playback()
        self.assertEqual(self.radio._retry_at, 107)
        clock.return_value = 107
        self.radio.monitor_playback()
        self.assertEqual(self.radio.snapshot()["state"], "playing")
        clock.return_value = 137
        self.radio.monitor_playback()
        self.radio._proc.returncode = 0
        self.radio.monitor_playback()
        self.assertEqual(self.radio._retry_at, 139)

    def test_pause_and_stop_cancel_pending_reconnection(self):
        for command, expected in ((self.radio.pause, "paused"), (self.radio.stop, "off")):
            with self.subTest(command=command.__name__):
                self.radio.play()
                self.radio._proc.returncode = 0
                self.radio.monitor_playback()
                attempts = self.popen.call_count
                command()
                self.assertIsNone(self.radio._retry_at)
                self.radio.monitor_playback()
                self.assertEqual(self.radio.snapshot()["state"], expected)
                self.assertEqual(self.popen.call_count, attempts)

    def test_station_change_replaces_pending_reconnection(self):
        self.radio.play_station("A")
        self.radio._proc.returncode = 0
        self.radio.monitor_playback()
        self.radio.select("B")
        self.assertIsNone(self.radio._retry_at)
        self.assertEqual(self.popen.call_args.args[0][-1], "https://example.org/b.aac")

    def test_abc_metadata_respects_broadcast_window(self):
        item = {"service_id": "doublej", "played_time": "2026-12-21T02:00:00+00:00",
                "recording": {"duration": 180}, "summary": {"title": "A Song", "artist": "An Artist"}}
        start = engine.datetime.fromisoformat(item["played_time"]).timestamp()
        with patch.object(engine, "urlopen", side_effect=lambda *args, **kw: BytesIO(
            json.dumps({"items": [item]}).encode()
        )):
            self.assertEqual(engine.abc_track("doublej", now=start + 60),
                             ("An Artist", "A Song", start + 180))
            self.assertIsNone(engine.abc_track("doublej", now=start + 181))
            self.assertIsNone(engine.abc_track("doublej", now=start - 1))
            self.assertIsNone(engine.abc_track("unearthed", now=start + 60))

    def test_abc_metadata_falls_back_without_overriding_stream_tags(self):
        self.radio.stations["A"] = "https://streaming.abc-cdn.net.au/audio/hls/doublejnsw.m3u8?source=web"
        self.radio.play()
        with patch.object(engine, "abc_track", return_value=("ABC Artist", "ABC Song", engine.time.time() + 60)) as lookup:
            self.radio.update_abc_track()
        lookup.assert_called_once_with("doublej")
        self.assertEqual(self.radio.snapshot()["now_playing"], "ABC Artist — ABC Song")
        self.ipc.side_effect = lambda command, *a: {"icy-title": "Live Artist - Live Track"} if command[-1] == "metadata" else False
        self.assertEqual(self.radio.snapshot()["now_playing"], "Live Artist — Live Track")
        self.radio.select("B")
        self.assertIsNone(self.radio._abc_track)

    def test_ingress_requires_supervisor_and_header_for_controls(self):
        bluetooth = Mock()
        bluetooth.run.side_effect = lambda action, device: (
            {"name": "Test speaker"} if action == "connect" else {"devices": []}
        )
        handler = engine.make_handler(self.radio, KEY, ingress=True, bluetooth=bluetooth)
        with engine.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def call(method, path, headers=None, data=None):
                with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as conn:
                    conn.request(method, path, json.dumps(data) if data is not None else None, headers=headers or {})
                    response = conn.getresponse()
                    return response.status, response.read()

            try:
                self.assertEqual(call("GET", "/")[0], 403)
                self.assertEqual(call("GET", "/v1/state")[0], 403)
                self.assertEqual(call("GET", "/v1/bluetooth")[0], 403)
                with patch.object(engine, "SUPERVISOR_IP", "127.0.0.1"):
                    status, page = call("GET", "/")
                    self.assertEqual(status, 200)
                    self.assertIn(b'id="station"', page)
                    self.assertNotIn(KEY.encode(), page)
                    self.assertEqual(call("GET", "/radio.js")[0], 200)
                    self.assertEqual(call("POST", "/v1/play")[0], 403)
                    self.assertEqual(call("POST", "/v1/play", {"X-Little-Radio": "1"})[0], 200)
                    self.assertEqual(call("POST", "/v1/bluetooth/scan")[0], 403)
                    self.assertEqual(call("POST", "/v1/bluetooth/connect")[0], 403)
                    bluetooth.run.assert_not_called()
                    headers = {"X-Little-Radio": "1"}
                    self.assertEqual(call("GET", "/v1/bluetooth")[0], 200)
                    self.assertEqual(call("POST", "/v1/bluetooth/scan", headers)[0], 200)
                    device = "/org/bluez/hci0/dev_00_11_22_33_44_55"
                    status, body = call("POST", "/v1/bluetooth/connect", headers, {"device": device})
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(body)["name"], "Test speaker")
                    bluetooth.run.assert_called_with("connect", device)
            finally:
                server.shutdown()
                thread.join()

    def test_switch_audio_output_while_playing_and_restore(self):
        self.assertEqual(self.radio.snapshot()["output_selected"], "Bluetooth speaker")
        self.radio.play()
        first = self.radio._proc
        self.radio.select_output("USB speaker")
        self.assertEqual(first.returncode, 0)
        self.assertIn("--audio-device=pulse/alsa_output.usb", self.popen.call_args.args[0])
        self.assertEqual(self.radio.snapshot()["output_selected"], "USB speaker")
        self.radio.stop()
        restored = engine.MPVRadio(OPTIONS, self.radio.state_path, self.radio.socket_path)
        self.assertEqual(restored.output, "alsa_output.usb")
        override = engine.MPVRadio({**OPTIONS, "audio_output": "default"}, self.radio.state_path, self.radio.socket_path)
        self.assertEqual(override.output, "default")

    def test_output_dropdown_disconnected_and_duplicate_names(self):
        self.radio.snapshot()
        self.sinks.return_value = {"usb1": "Speaker", "usb2": "Speaker"}
        state = self.radio.snapshot()
        self.assertIn("Bluetooth speaker (disconnected)", state["outputs"])
        self.assertEqual(state["output_selected"], "Bluetooth speaker (disconnected)")
        self.assertIn("Speaker (usb1)", state["outputs"])
        self.assertIn("Speaker (usb2)", state["outputs"])
        self.radio.select_output("Speaker (usb2)")
        self.assertEqual(self.radio.output, "usb2")
        with self.assertRaises(engine.BadRequest): self.radio.select_output("arbitrary-sink")

    def test_choose_output_off_does_not_start_playback(self):
        self.radio.select_output("USB speaker")
        self.popen.assert_not_called()
        self.assertEqual(self.radio.snapshot()["state"], "off")

    def test_pause_resume(self):
        self.radio.play()
        self.radio.pause()
        self.ipc.assert_called_with(["set_property", "pause", True])
        self.assertEqual(self.radio.snapshot()["state"], "paused")
        self.radio._started -= 100
        self.assertEqual(self.radio.snapshot()["state"], "paused")
        self.radio.play()
        self.ipc.assert_called_with(["set_property", "pause", False])
        self.assertEqual(self.radio.snapshot()["state"], "playing")

    def test_paused_output_change_remains_paused(self):
        self.radio.play()
        self.radio.pause()
        self.radio.select_output("USB speaker")
        self.assertIn("--pause=yes", self.popen.call_args.args[0])
        self.assertEqual(self.radio.snapshot()["state"], "paused")

    def test_metadata_changes_and_fallback(self):
        self.radio.play()
        self.ipc.side_effect = lambda command, *a: {"icy-title": "Artist - Track"} if command == ["get_property", "metadata"] else False
        state = self.radio.snapshot()
        self.assertEqual(state["artist"], "Artist")
        self.assertEqual(state["title"], "Track")
        self.assertEqual(state["now_playing"], "Artist — Track")
        self.ipc.side_effect = lambda command, *a: {"ARTIST":"Different", "TITLE":"Song"} if command == ["get_property", "metadata"] else False
        self.assertEqual(self.radio.snapshot()["now_playing"], "Different — Song")
        self.ipc.side_effect = None
        self.ipc.return_value = False
        self.assertEqual(self.radio.snapshot()["now_playing"], "A")
        self.assertEqual(engine.format_track({"icy-name":"Station", "title":"Station"}, "Station"), (None, None))
        self.assertEqual(engine.format_track({"StreamTitle":"Only Title"}, "Station"), (None, "Only Title"))
        self.radio.stop()
        self.assertEqual(self.radio.snapshot()["now_playing"], "A")

    def test_api_end_to_end(self):
        server = engine.ThreadingHTTPServer(("127.0.0.1", 0), engine.make_handler(self.radio, KEY))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def call(method, path, data=None, auth=True):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            headers = {"Content-Type": "application/json"}
            if auth: headers["Authorization"] = "Bearer " + KEY
            conn.request(method, path, json.dumps(data) if data is not None else None, headers)
            response = conn.getresponse()
            body = json.loads(response.read())
            result = response.status, body
            conn.close()
            return result
        try:
            self.assertEqual(call("GET", "/health", auth=False)[0], 200)
            self.assertEqual(call("GET", "/v1/state", auth=False)[0], 401)
            self.assertEqual(call("GET", "/v1/bluetooth")[0], 404)
            self.assertEqual(call("POST", "/v1/bluetooth/scan")[0], 404)
            self.assertEqual(call("POST", "/v1/bluetooth/connect")[0], 404)
            self.assertEqual(call("POST", "/v1/play", auth=False)[0], 401)
            self.assertEqual(call("POST", "/v1/select", {"station": "https://unapproved.example"})[0], 400)
            self.assertEqual(call("POST", "/v1/select", {"station": "B"})[1]["station"], "B")
            self.assertEqual(call("POST", "/v1/play")[1]["state"], "playing")
            self.assertEqual(call("POST", "/v1/pause")[1]["state"], "paused")
            self.assertEqual(call("POST", "/v1/play")[1]["state"], "playing")
            self.assertEqual(call("POST", "/v1/output", {"output": "USB speaker"})[1]["output_selected"], "USB speaker")
            self.assertEqual(call("POST", "/v1/output", {"output": "not listed"})[0], 400)
            self.assertEqual(call("POST", "/v1/volume", {"volume": 27})[1]["volume"], .27)
            self.assertEqual(call("POST", "/v1/volume", {"volume": 101})[0], 400)
            self.assertEqual(call("POST", "/v1/stop")[1]["state"], "off")
            self.assertEqual(call("POST", "/v1/play_station", {"station": "B"}, auth=False)[0], 401)
            self.assertEqual(call("POST", "/v1/play_station", {"station": "https://unapproved.example"})[0], 400)
            self.assertEqual(call("POST", "/v1/play_station", {"station": "B"})[1]["station"], "B")
            self.assertEqual(call("POST", "/v1/stop_station", {"station": "A"})[1]["state"], "playing")
            self.assertEqual(call("POST", "/v1/stop_station", {"station": "B"})[1]["state"], "off")
            self.assertEqual(call("POST", "/v1/run", {"command": "arbitrary"})[0], 404)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_parse_invalid(self):
        for rows in ([], [{"name":"A","url":"file:///tmp/a"}], [{"name":"A","url":"https://example.com"},{"name":"a","url":"https://example.org"}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                engine.parse_stations(rows)


if __name__ == "__main__": unittest.main()
