"""Exercise the actual HA-side HTTP client against a local authenticated API."""
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import threading
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import aiohttp

root = Path(__file__).parents[1] / "little_radio_audio/bundled_integration/little_radio"
pkg = types.ModuleType("little_radio")
pkg.__path__ = [str(root)]
sys.modules["little_radio"] = pkg
client = importlib.import_module("little_radio.api")

KEY = "test-secret-only-for-local-tests"
PAYLOAD = {"state": "off", "station": "A", "stations": ["A", "B"], "volume": .7,
           "muted": False, "output": "test", "output_available": True, "error": None,
           "outputs": ["System default", "Test speaker"], "output_selected": "Test speaker",
           "artist": None, "title": None, "now_playing": "A"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def answer(self, method):
        code = 200 if self.headers.get("Authorization") == "Bearer " + KEY else 401
        body = dict(PAYLOAD) if code == 200 else {"error": "Unauthorized"}
        if method == "POST" and code == 200:
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.loads(raw or b"{}")
            if self.path == "/v1/select": body["station"] = data["station"]
        encoded = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)
    def do_GET(self): self.answer("GET")
    def do_POST(self): self.answer("POST")


class TestClient(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.patch = patch.object(client, "API_URL", f"http://127.0.0.1:{self.server.server_port}")
        self.patch.start()
        self.session = aiohttp.ClientSession()
    async def asyncTearDown(self):
        await self.session.close()
        import asyncio
        await asyncio.to_thread(self.server.shutdown)
        self.server.server_close()
        self.thread.join()
        self.patch.stop()
    async def test_authenticated_state_and_command(self):
        api = client.RadioAPI(self.session, KEY)
        self.assertEqual((await api.state())["station"], "A")
        self.assertEqual((await api.command("select", {"station":"B"}))["station"], "B")
    async def test_allowed_hosts(self):
        self.assertEqual(client.normalize_host("abc12345_little_radio_audio"), "abc12345-little-radio-audio")
        for host in ("http://example.com", "192.168.1.1", "evil-little-radio-audio", "abc12345-little-radio-audio.evil.com"):
            with self.subTest(host=host), self.assertRaises(ValueError): client.normalize_host(host)
    async def test_wrong_key(self):
        api = client.RadioAPI(self.session, "wrong")
        with self.assertRaises(client.RadioAuthError): await api.state()

if __name__ == "__main__": unittest.main()
