import secrets
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.security import generate_api_key
from scripts.demo_http import CurlClient, DemoError, DemoSettings


def settings(**overrides):
    return DemoSettings(
        _env_file=None, customer_api_key=SecretStr(generate_api_key(uuid4())), **overrides
    )


def test_curl_passes_credentials_on_stdin_without_echoing_them(monkeypatch):
    config = settings()
    private = secrets.token_urlsafe(32)

    def run(command, **kwargs):
        assert config.customer_api_key.get_secret_value() not in repr(command)
        assert private not in repr(command)
        assert config.customer_api_key.get_secret_value().encode() in kwargs["input"]
        assert command[:2] == ["curl", "--disable"] and "--location" not in command
        Path(command[command.index("--output") + 1]).write_bytes(b'{"status":"ok"}')
        return subprocess.CompletedProcess(command, 0, stdout=b"200", stderr=b"")

    monkeypatch.setattr(subprocess, "run", run)
    assert CurlClient(config).json("POST", "/analyses", {"input": private}) == {"status": "ok"}


def test_api_failures_use_safe_codes_instead_of_response_text(monkeypatch):
    client = CurlClient(settings())
    private = secrets.token_urlsafe(32)
    monkeypatch.setattr(
        client,
        "request",
        lambda *args: (
            400,
            ('{"error_code":"' + private + '","message":"' + private + '"}').encode(),
        ),
    )
    with pytest.raises(DemoError, match="request_failed") as error:
        client.json("GET", "/me")
    assert private not in str(error.value)


@pytest.mark.parametrize(
    "url", ["http://example.com", "https://user@example.com", "https://example.com/?key=x"]
)
def test_demo_rejects_unsafe_base_urls(url):
    with pytest.raises(ValidationError):
        settings(api_base_url=url)


def test_demo_rejects_header_injection_in_customer_key():
    with pytest.raises(ValidationError):
        DemoSettings(_env_file=None, customer_api_key="bad\r\nX-Extra: value")


def test_real_curl_sends_header_and_json_to_local_api():
    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received["authorization"] = self.headers.get("Authorization")
            received["body"] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(202)
            self.end_headers()
            self.wfile.write(b'{"status":"queued"}')

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        config = settings(api_base_url=f"http://127.0.0.1:{server.server_port}")
        result = CurlClient(config).json("POST", "/analyses", {"demo": True}, expected=202)
        assert result == {"status": "queued"}
        assert received["authorization"] == "Bearer " + config.customer_api_key.get_secret_value()
        assert received["body"] == b'{"demo": true}'
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
