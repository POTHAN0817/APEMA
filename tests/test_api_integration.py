"""
Phase 10 HTTP Routing, ASGI Integration, and Live WebSocket Tests.
Verifies actual FastAPI/Starlette URL routing (including route precedence for
GET /results/comparison vs GET /results/{mode}), HTTP error responses,
and live WebSocket telemetry streaming without external test dependencies.
"""

import asyncio
import json
import socket
import threading
import time
import urllib.request
import urllib.error
from pathlib import Path
import sys
import pytest
import uvicorn
import websockets

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.main import app


async def _asgi_request(method: str, path: str, body: bytes = b"", headers=None):
    """Invoke the FastAPI ASGI app directly to test actual URL routing & HTTP responses."""
    raw_headers = []
    if headers:
        raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]

    clean_path, _, query_str = path.partition("?")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": clean_path,
        "raw_path": clean_path.encode("ascii"),
        "query_string": query_str.encode("ascii"),
        "headers": raw_headers,
        "server": ("127.0.0.1", 8000),
        "client": ("127.0.0.1", 12345),
    }

    request_sent = False
    done_event = asyncio.Event()

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await done_event.wait()
        return {"type": "http.disconnect"}

    response_status = None
    response_headers = {}
    response_body = bytearray()

    async def send(message):
        nonlocal response_status, response_headers
        if message["type"] == "http.response.start":
            response_status = message["status"]
            response_headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in message.get("headers", [])
            }
        elif message["type"] == "http.response.body":
            response_body.extend(message.get("body", b""))
            if not message.get("more_body", False):
                done_event.set()

    await app(scope, receive, send)
    return response_status, response_headers, bytes(response_body)


def test_asgi_route_precedence_results_comparison():
    """
    Regression test for Phase 9 defect:
    Verify GET /results/comparison resolves to comparison endpoint (HTTP 200),
    NOT captured by GET /results/{mode} returning HTTP 404.
    """
    status, headers, body = asyncio.run(_asgi_request("GET", "/results/comparison"))
    assert status == 200, f"Expected 200 for /results/comparison, got {status}: {body.decode()}"
    assert "text/csv" in headers.get("content-type", "")
    text = body.decode("utf-8")
    assert "strategy" in text and "mpc_balanced" in text


def test_asgi_all_core_http_routes():
    """Verify HTTP routing, payload validation, and error codes across all endpoints."""
    async def _run():
        # 1. Health check
        st, _, body = await _asgi_request("GET", "/")
        assert st == 200
        data = json.loads(body)
        assert data["status"] == "running"
        assert data["available_modes_count"] == 5

        # 2. Operating modes
        st, _, body = await _asgi_request("GET", "/modes")
        assert st == 200
        modes_data = json.loads(body)
        assert len(modes_data["available_modes"]) == 5

        # 3. Static optimize (balanced) & results download
        st, _, body = await _asgi_request("GET", "/optimize/balanced")
        assert st == 200
        opt_data = json.loads(body)
        assert opt_data["mode"] == "balanced"

        st, headers, _ = await _asgi_request("GET", "/results/balanced")
        assert st == 200
        assert "text/csv" in headers.get("content-type", "")

        # 4. Rolling results CSV download
        st, headers, _ = await _asgi_request("GET", "/results/rolling/balanced")
        assert st == 200
        assert "text/csv" in headers.get("content-type", "")

        # 5. Monitoring REST endpoints
        st, _, body = await _asgi_request("GET", "/monitoring/status")
        assert st == 200
        assert json.loads(body)["is_simulated"] is True

        st, _, body = await _asgi_request("GET", "/monitoring/latest")
        assert st == 200
        reading = json.loads(body)
        assert reading["is_simulated"] is True
        assert reading["grid_import_kw"] >= 0

        st, _, body = await _asgi_request("GET", "/monitoring/history")
        assert st == 200
        assert json.loads(body)["count"] >= 1

        # 6. Error & validation paths
        st, _, _ = await _asgi_request("GET", "/optimize/invalid_mode")
        assert st == 400

        st, _, _ = await _asgi_request("GET", "/results/invalid_mode")
        assert st == 404

        st, _, _ = await _asgi_request("GET", "/results/rolling/invalid_mode")
        assert st == 404

        # Invalid Pydantic payload (initial_soc out of bounds 0.20..0.90)
        bad_payload = json.dumps({"mode": "balanced", "initial_soc": 0.05}).encode("utf-8")
        st, _, _ = await _asgi_request(
            "POST",
            "/rolling-optimize",
            body=bad_payload,
            headers={"Content-Type": "application/json"},
        )
        assert st == 422

    asyncio.run(_run())


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_live_uvicorn_http_and_websocket():
    """
    End-to-end integration test starting real Uvicorn server on an ephemeral localhost port,
    verifying live HTTP REST routes and WebSocket streaming + ping/pong heartbeat.
    """
    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait until server binds and reports healthy
    base_url = f"http://127.0.0.1:{port}"
    started = False
    for _ in range(50):
        try:
            with urllib.request.urlopen(f"{base_url}/", timeout=1) as resp:
                if resp.status == 200:
                    started = True
                    break
        except Exception:
            time.sleep(0.1)

    assert started, "Ephemeral Uvicorn server failed to start in time"

    try:
        # 1. Verify /results/comparison over real HTTP socket
        with urllib.request.urlopen(f"{base_url}/results/comparison", timeout=2) as resp:
            assert resp.status == 200
            csv_text = resp.read().decode("utf-8")
            assert "mpc_balanced" in csv_text

        # 2. Verify /monitoring/status shows active service
        with urllib.request.urlopen(f"{base_url}/monitoring/status", timeout=2) as resp:
            status_json = json.loads(resp.read().decode("utf-8"))
            assert status_json["status"] == "active"
            assert status_json["is_simulated"] is True

        # 3. Verify live WebSocket connection, initial frame, and ping/pong heartbeat
        async def _ws_test():
            ws_url = f"ws://127.0.0.1:{port}/ws/monitoring"
            async with websockets.connect(ws_url) as ws:
                first_msg = await asyncio.wait_for(ws.recv(), timeout=5)
                frame = json.loads(first_msg)
                assert frame["is_simulated"] is True
                assert "demand_kw" in frame
                assert "battery_soc_percent" in frame

                await ws.send("ping")
                pong_msg = await asyncio.wait_for(ws.recv(), timeout=5)
                assert json.loads(pong_msg) == {"type": "pong"}

        asyncio.run(_ws_test())

    finally:
        server.should_exit = True
        thread.join(timeout=5)
