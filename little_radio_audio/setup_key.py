"""Generate a private key once and save it to the app's own Configuration."""
from http.client import HTTPConnection
import json
import logging
import os
import secrets
import re
import socket

LOG = logging.getLogger("little_radio")


class SupervisorSocketConnection(HTTPConnection):
    """Connect to the Supervisor socket provided to this app."""

    def __init__(self, path):
        super().__init__("supervisor", timeout=10)
        self.path = path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect(self.path)
        except OSError:
            sock.close()
            raise
        self.sock = sock


def valid_key(key):
    return isinstance(key, str) and 24 <= len(key) <= 128 and all(33 <= ord(c) <= 126 for c in key)


def supervisor_request(path, method="GET", data=None):
    headers = {"Content-Type": "application/json"}
    if socket_path := os.environ.get("SUPERVISOR_SOCKET"):
        connection = SupervisorSocketConnection(socket_path)
    else:
        token = os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HASSIO_TOKEN")
        if not token:
            raise RuntimeError("Supervisor credentials unavailable")
        headers["Authorization"] = f"Bearer {token}"
        connection = HTTPConnection("supervisor", timeout=10)

    body = json.dumps(data).encode() if data is not None else None
    try:
        connection.request(method, path, body=body, headers=headers)
        with connection.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"Supervisor returned HTTP {response.status}")
            payload = json.load(response)
    finally:
        connection.close()
    if payload.get("result") != "ok":
        raise RuntimeError("Supervisor request rejected")
    return payload.get("data")


def ensure_api_key(options, request=supervisor_request):
    configured = options.get("api_key") or ""
    if configured:
        if not valid_key(configured):
            raise RuntimeError("Set a key of 24–128 printable ASCII characters with no spaces, or clear the field to generate one.")
        return configured
    # Preserve the app's actual stored options (including !secret references) instead
    # of writing back resolved /data/options.json values. Scope is /addons/self only.
    try:
        info = request("/addons/self/info")
        current = info.get("options") if isinstance(info, dict) else None
        if not isinstance(current, dict):
            raise RuntimeError("Could not read own options")
        if current.get("api_key"):
            raise RuntimeError("The key was changed while starting; restart the app")
        key = secrets.token_urlsafe(32)
        request("/addons/self/options", "POST", {"options": {**current, "api_key": key}})
    except Exception as exc:
        # Do not print raw Supervisor responses: they may include credentials.
        raise RuntimeError("Automatic key setup failed. Restart once; if it still fails, paste a random key of at least 24 characters directly into the app Configuration and restart.") from exc
    LOG.info("Generated a private API key. Home Assistant discovery will provide it to the integration; it is also in app Configuration.")
    return key


def announce_to_home_assistant(key, request=supervisor_request, hostname=socket.gethostname):
    """Send credentials only via the authenticated Supervisor discovery API (Core-only reads)."""
    host = hostname().replace("_", "-").lower()
    if not re.fullmatch(r"(?:local|[0-9a-f]{8})-little-radio-audio", host):
        info = request("/addons/self/info")
        host = str(info.get("slug", "")).replace("_", "-").lower()
    if not re.fullmatch(r"(?:local|[0-9a-f]{8})-little-radio-audio", host):
        raise RuntimeError("Unable to identify the Little Radio app's internal host")
    result = request("/discovery", "POST", {"service": "little_radio", "config": {"host": host, "port": 8099, "api_key": key}})
    LOG.info("Supervisor registered Little Radio discovery (%s). Open Devices & services and select Configure.", host)
    return result


def register_discovery(key, stopping, announce=announce_to_home_assistant):
    """Retry transient startup failures without delaying the audio API."""
    delay = 5
    while not stopping.is_set():
        try:
            announce(key)
        except Exception as exc:
            # Only report the error type because response bodies may include credentials.
            LOG.warning("Little Radio discovery request failed (%s). Retrying in %s seconds.",
                        type(exc).__name__, delay)
        else:
            return
        if stopping.wait(delay):
            return
        delay = min(delay * 2, 60)
