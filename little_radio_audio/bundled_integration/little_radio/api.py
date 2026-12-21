"""Limited API client for the local audio app."""
import re
import aiohttp

from .const import API_URL


class RadioAPIError(Exception):
    """The audio app is not reachable or rejected a command."""


class RadioAuthError(RadioAPIError):
    """Invalid local API key."""


def normalize_host(value):
    if not isinstance(value, str):
        raise ValueError("Enter the Little Radio app hostname")
    host = value.strip().lower().replace("_", "-")
    if not re.fullmatch(r"(?:local|[0-9a-f]{8})-little-radio-audio", host):
        raise ValueError("Enter the Little Radio app hostname, not a URL or IP address")
    return host


class RadioAPI:
    def __init__(self, session, key, host=None):
        self.session = session
        self.url = API_URL if host is None else f"http://{normalize_host(host)}:8099"
        self.headers = {"Authorization": f"Bearer {key}"}

    async def request(self, method, command, data=None):
        try:
            async with self.session.request(method, f"{self.url}/v1/{command}",
                                            json=data, headers=self.headers,
                                            timeout=aiohttp.ClientTimeout(total=12),
                                            allow_redirects=False) as response:
                if response.status == 401:
                    raise RadioAuthError("The Little Radio API key is incorrect")
                payload = await response.json()
                if response.status != 200:
                    message = payload.get("error", "Audio app rejected the command") if isinstance(payload, dict) else "Audio app rejected the command"
                    raise RadioAPIError(message)
                if (not isinstance(payload, dict) or payload.get("state") not in {"off", "playing", "buffering", "paused"}
                        or not isinstance(payload.get("stations"), list) or not payload["stations"]
                        or not all(isinstance(s, str) for s in payload["stations"])
                        or payload.get("station") not in payload["stations"]
                        or not isinstance(payload.get("volume"), (int, float)) or not 0 <= payload["volume"] <= 1
                        or not isinstance(payload.get("muted"), bool)
                        or not isinstance(payload.get("outputs"), list) or not payload["outputs"]
                        or not all(isinstance(o, str) for o in payload["outputs"])
                        or payload.get("output_selected") not in payload["outputs"]):
                    raise RadioAPIError("Audio app sent an invalid state")
                return payload
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            raise RadioAPIError("Cannot reach Little Radio Audio. Check that the app is running.") from exc

    async def state(self):
        return await self.request("GET", "state")

    async def command(self, command, data=None):
        return await self.request("POST", command, data or {})
