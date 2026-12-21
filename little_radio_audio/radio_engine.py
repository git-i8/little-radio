"""Local, preset-only internet radio engine for HAOS. No VLC or external Python packages."""
import hmac
import re
from collections import Counter
from setup_key import ensure_api_key, announce_to_home_assistant
import json
import logging
import os
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

LOG = logging.getLogger("little_radio")
PORT = 8099
OPTIONS_PATH = Path("/data/options.json")
STATE_PATH = Path("/data/radio-state.json")
SOCKET_PATH = Path("/tmp/little-radio-mpv.sock")
DEFAULT_OUTPUT_LABEL = "System default"


class RadioError(Exception):
    pass


class BadRequest(RadioError):
    pass


def parse_stations(rows):
    result = {}
    for item in rows:
        name, url = item["name"].strip(), item["url"].strip()
        parts = urlsplit(url)
        if (not name or len(name) > 100 or name.casefold() in {n.casefold() for n in result}
                or parts.scheme not in {"http", "https"} or not parts.hostname
                or parts.username or parts.password or parts.fragment or any(c.isspace() for c in url)):
            raise ValueError("Each station needs a unique name and a direct HTTP(S) URL")
        result[name] = url
    if not result:
        raise ValueError("Configure at least one station")
    return result


def format_track(metadata, station):
    """Normalize ICY StreamTitle and conventional tags without inventing artist names."""
    if not isinstance(metadata, dict):
        return None, None
    tags = {str(k).casefold().replace("_", "-"): v for k, v in metadata.items()}
    def clean(value):
        if not isinstance(value, str):
            return None
        text = " ".join("".join(c if c.isprintable() else " " for c in value).split())[:300]
        return text or None
    artist = clean(tags.get("artist")) or clean(tags.get("album-artist"))
    title = clean(tags.get("title"))
    combined = clean(tags.get("icy-title")) or clean(tags.get("streamtitle")) or clean(tags.get("stream-title"))
    # Some servers set title to the station name and put song data in ICY title.
    if combined:
        match = re.split(r"\s[-–—]\s", combined, maxsplit=1)
        if len(match) == 2 and all(x.strip() for x in match):
            artist, title = match[0].strip(), match[1].strip()
        elif title is None or title.casefold() in {station.casefold(), str(tags.get("icy-name", "")).casefold()}:
            title = combined
    elif title and not artist:
        match = re.split(r"\s[-–—]\s", title, maxsplit=1)
        if len(match) == 2 and all(x.strip() for x in match):
            artist, title = match[0].strip(), match[1].strip()
    if not title or title.casefold() in {station.casefold(), str(tags.get("icy-name", "")).casefold(), "unknown", "n/a"}:
        return None, None
    return artist, title


class MPVRadio:
    def __init__(self, options, state_path=STATE_PATH, socket_path=SOCKET_PATH):
        self.stations = parse_stations(options["stations"])
        self.configured_output = options.get("audio_output", "default").strip() or "default"
        self.output = self.configured_output
        self.output_label = DEFAULT_OUTPUT_LABEL if self.output == "default" else self.output
        self.state_path = Path(state_path)
        self.socket_path = Path(socket_path)
        self.selected = next(iter(self.stations))
        self.volume = max(0, min(100, int(options.get("initial_volume", 70))))
        self.muted = False
        self._lock = threading.RLock()
        self._proc = None
        self._started = 0.0
        self._error = None
        self._paused = False
        self._restore()

    def _restore(self):
        try:
            saved = json.loads(self.state_path.read_text())
            if saved.get("station") in self.stations:
                self.selected = saved["station"]
            self.volume = max(0, min(100, int(saved.get("volume", self.volume))))
            self.muted = saved.get("muted") is True
            if saved.get("configured_output") == self.configured_output:
                if isinstance(saved.get("output"), str) and saved["output"]:
                    self.output = saved["output"]
                    self.output_label = saved.get("output_label") or self.output
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save(self):
        try:
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"station": self.selected, "volume": self.volume, "muted": self.muted,
                                       "output": self.output, "output_label": self.output_label,
                                       "configured_output": self.configured_output}))
            os.replace(tmp, self.state_path)
        except OSError:
            LOG.warning("Could not save radio preferences")

    def _list_outputs(self):
        """Return connected PulseAudio sinks as stable identifiers -> display names."""
        try:
            result = subprocess.run(["pactl", "--format=json", "list", "sinks"], capture_output=True,
                                    text=True, timeout=2, check=True)
            rows = json.loads(result.stdout)
            return {row["name"]: str(row.get("description") or row["name"])
                    for row in rows if isinstance(row, dict) and isinstance(row.get("name"), str)}
        except (OSError, TypeError, ValueError, subprocess.SubprocessError):
            # Older PulseAudio releases may not support JSON. Names are still selectable.
            try:
                result = subprocess.run(["pactl", "list", "short", "sinks"], capture_output=True,
                                        text=True, timeout=2, check=True)
                return {line.split()[1]: line.split()[1] for line in result.stdout.splitlines() if len(line.split()) >= 2}
            except (OSError, subprocess.SubprocessError):
                return {}

    def _output_available(self, sinks=None):
        sinks = self._list_outputs() if sinks is None else sinks
        return bool(sinks) if self.output == "default" else self.output in sinks

    def _output_choices(self, sinks):
        # Disambiguate equal descriptions and avoid collisions with the default option.
        counts = Counter(sinks.values())
        choices = {DEFAULT_OUTPUT_LABEL: "default"}
        selected_label = DEFAULT_OUTPUT_LABEL if self.output == "default" else None
        for sink, description in sorted(sinks.items(), key=lambda item: item[1].casefold()):
            base = description if counts[description] == 1 and description != DEFAULT_OUTPUT_LABEL else f"{description} ({sink})"
            label = base
            suffix = 2
            while label in choices:
                label = f"{base} [{suffix}]"
                suffix += 1
            choices[label] = sink
            if sink == self.output:
                selected_label = label
                if self.output_label != label:
                    self.output_label = label
                    self._save()
        if selected_label is None:
            selected_label = f"{self.output_label} (disconnected)"
            while selected_label in choices:
                selected_label += "*"
            choices[selected_label] = self.output
        return choices, selected_label

    def select_output(self, label):
        with self._lock:
            sinks = self._list_outputs()
            choices, current = self._output_choices(sinks)
            if not isinstance(label, str) or label not in choices:
                raise BadRequest("Choose a listed audio output")
            target = choices[label]
            if target == self.output:
                return
            if target != "default" and target not in sinks:
                raise BadRequest("Audio output is disconnected")
            was_on, paused = self._playing_process(), self._paused
            self.output = target
            self.output_label = label
            self._save()
            if was_on:
                self._start(paused=paused)

    def _ipc(self, command, timeout=0.7):
        # The raw mpv IPC socket never leaves this container; the HTTP API exposes only fixed commands.
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(timeout)
            conn.connect(str(self.socket_path))
            conn.sendall((json.dumps({"command": command, "request_id": 1}) + "\n").encode())
            with conn.makefile("rb") as stream:
                while True:
                    line = stream.readline(65536)
                    if not line:
                        raise RadioError("Audio engine disconnected")
                    message = json.loads(line)
                    if message.get("request_id") == 1:
                        if message.get("error") != "success":
                            raise RadioError("Audio engine rejected a command")
                        return message.get("data")

    def _get(self, prop):
        try:
            return self._ipc(["get_property", prop])
        except (OSError, ValueError, RadioError):
            return None

    def _stop_process(self):
        if self._proc is not None:
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(1.5)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait()
            self._proc = None
        self.socket_path.unlink(missing_ok=True)
        self._paused = False

    def _playing_process(self):
        if self._proc is None:
            return False
        if self._proc.poll() is None:
            return True
        LOG.warning("Radio stream ended (mpv exit code %s)", self._proc.returncode)
        self._error = "Stream ended or could not be played. Try another station or check the app log."
        self._stop_process()
        return False

    def _start(self, paused=False):
        if not self._output_available():
            self._stop_process()
            self._error = "Audio output unavailable. Turn on and reconnect the speaker."
            raise RadioError(self._error)
        self._stop_process()
        self._error = None
        audio_flag = "--ao=pulse" if self.output == "default" else f"--audio-device=pulse/{self.output}"
        args = ["mpv", "--no-config", "--no-input-terminal", "--load-scripts=no", "--ytdl=no",
                "--vid=no", "--audio-display=no", "--msg-level=all=warn", "--network-timeout=10",
                audio_flag, "--volume-max=100", f"--volume={self.volume}",
                f"--mute={'yes' if self.muted else 'no'}", f"--pause={'yes' if paused else 'no'}", f"--input-ipc-server={self.socket_path}",
                "--", self.stations[self.selected]]
        try:
            self._proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, start_new_session=True)
            self._started = time.monotonic()
            self._paused = paused
        except OSError as exc:
            self._error = "Audio engine could not start; check the app log."
            LOG.error("mpv start failed: %s", exc)
            raise RadioError(self._error) from exc
        LOG.info("Starting %s on %s", self.selected, self.output)

    def play(self):
        with self._lock:
            if not self._playing_process():
                self._start()
            elif self._paused:
                self._set_live_property("pause", False)
                self._paused = False
                self._started = time.monotonic()

    def pause(self):
        with self._lock:
            if self._playing_process() and not self._paused:
                self._set_live_property("pause", True)
                self._paused = True

    def stop(self):
        with self._lock:
            self._stop_process()
            self._error = None

    def select(self, station):
        with self._lock:
            if not isinstance(station, str) or station not in self.stations:
                raise BadRequest("Choose a configured station")
            if station == self.selected:
                return
            was_on, paused = self._playing_process(), self._paused
            self.selected = station
            self._save()
            if was_on:
                self._start(paused=paused)

    def play_station(self, station):
        """Select a configured station and start it in one locked operation."""
        with self._lock:
            if not isinstance(station, str) or station not in self.stations:
                raise BadRequest("Choose a configured station")
            if station == self.selected:
                self.play()
            else:
                self.selected = station
                self._save()
                self._start()

    def stop_station(self, station):
        """Stop only the requested preset; never interrupt another station."""
        with self._lock:
            if not isinstance(station, str) or station not in self.stations:
                raise BadRequest("Choose a configured station")
            if self.selected == station:
                self.stop()

    def _set_live_property(self, name, value):
        if not self._playing_process():
            return
        # If mpv is still launching, give its IPC socket a short time to appear.
        deadline = time.monotonic() + 1.5
        while True:
            try:
                self._ipc(["set_property", name, value])
                return
            except (OSError, ValueError, RadioError) as exc:
                if time.monotonic() >= deadline or not self._playing_process():
                    raise RadioError("Could not update the audio engine; try again") from exc
                time.sleep(0.06)

    def set_volume(self, level):
        if type(level) not in (int, float) or not 0 <= level <= 100:
            raise BadRequest("Volume must be 0–100")
        with self._lock:
            new = int(round(level))
            self._set_live_property("volume", new)
            self.volume = new
            self._save()

    def set_mute(self, muted):
        if type(muted) is not bool:
            raise BadRequest("Muted must be a boolean")
        with self._lock:
            self._set_live_property("mute", muted)
            self.muted = muted
            self._save()

    def snapshot(self):
        with self._lock:
            sinks = self._list_outputs()
            output_ok = self._output_available(sinks)
            choices, selected_label = self._output_choices(sinks)
            state, artist, title = "off", None, None
            if self._playing_process():
                if not output_ok:
                    self._stop_process()
                    self._error = "Audio output disconnected; reconnect or choose an available speaker and press Play."
                else:
                    idle = self._get("core-idle")
                    state = "paused" if self._paused else ("playing" if idle is False else "buffering")
                    if state == "buffering" and time.monotonic() - self._started > 40:
                        self._stop_process()
                        self._error = "No audio received; try another station or check the speaker."
                        state = "off"
                    elif state == "playing":
                        self._started = time.monotonic()
                    if state in {"playing", "paused"}:
                        artist, title = format_track(self._get("metadata"), self.selected)
            now_playing = f"{artist} — {title}" if artist and title else (title or self.selected)
            return {"state": state, "station": self.selected, "stations": list(self.stations),
                    "volume": self.volume / 100, "muted": self.muted, "output": self.output,
                    "outputs": list(choices), "output_selected": selected_label, "output_available": output_ok,
                    "artist": artist, "title": title, "now_playing": now_playing, "error": self._error}


def make_handler(radio, api_key):
    key = api_key.encode()

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *_args):
            pass  # Never write request headers or credentials to the log.

        def send_json(self, status, body):
            payload = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def authorized(self):
            received = self.headers.get("Authorization", "").encode()
            if hmac.compare_digest(received, b"Bearer " + key):
                return True
            self.send_json(401, {"error": "Unauthorized"})
            return False

        def do_GET(self):
            if self.path == "/health":
                self.send_json(200, {"status": "ok"})
            elif self.authorized():
                if self.path == "/v1/state":
                    self.send_json(200, radio.snapshot())
                else:
                    self.send_json(404, {"error": "Not found"})

        def do_POST(self):
            if not self.authorized():
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 4096:
                    raise ValueError
                body = json.loads(self.rfile.read(length)) if length else {}
                if not isinstance(body, dict):
                    raise ValueError
                actions = {
                    "/v1/play": (radio.play, ()), "/v1/pause": (radio.pause, ()), "/v1/stop": (radio.stop, ()),
                    "/v1/select": (radio.select, (body.get("station"),)),
                    "/v1/play_station": (radio.play_station, (body.get("station"),)),
                    "/v1/stop_station": (radio.stop_station, (body.get("station"),)),
                    "/v1/output": (radio.select_output, (body.get("output"),)),
                    "/v1/volume": (radio.set_volume, (body.get("volume"),)),
                    "/v1/mute": (radio.set_mute, (body.get("muted"),)),
                }
                if self.path not in actions:
                    self.send_json(404, {"error": "Not found"})
                    return
                action, args = actions[self.path]
                action(*args)
                self.send_json(200, radio.snapshot())
            except (ValueError, TypeError, BadRequest):
                self.send_json(400, {"error": "Invalid command or preset"})
            except RadioError as exc:
                self.send_json(503, {"error": str(exc)})

    return Handler


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    options = json.loads(OPTIONS_PATH.read_text())
    try:
        api_key = ensure_api_key(options)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    radio = MPVRadio(options)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(radio, api_key))
    server.daemon_threads = True
    stopping = threading.Event()

    def monitor():
        while not stopping.wait(3):
            try:
                if radio._proc is not None:
                    radio.snapshot()  # Stop when output disappears, even without dashboard polling.
            except Exception:
                LOG.exception("Audio monitor failed")

    def terminate(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGINT, terminate)
    threading.Thread(target=monitor, daemon=True).start()
    def discover():
        try:
            announce_to_home_assistant(api_key)
        except Exception:
            # Keep playback/API working if discovery is unavailable, and never log the key.
            LOG.warning("Discovery unavailable. Add Little Radio manually using the app host and key from Configuration.")
    threading.Thread(target=discover, daemon=True).start()
    LOG.info("Little Radio ready. Output: %s. Private API port: %s.", radio.output, PORT)
    try:
        server.serve_forever()
    finally:
        stopping.set()
        server.server_close()
        radio.stop()


if __name__ == "__main__":
    main()
