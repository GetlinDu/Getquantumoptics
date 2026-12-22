# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["numpy==2.0.2"]
# ///
"""Flowersea — Local HTTP game server for the Gaussian Boson Sampling KOF Fighting Game.

Run from the repository root (or any directory):
    uv run --script flowersea/server.py --open
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine import (
    CLEMENTS_PAIRS,
    DETECTOR_METADATA,
    QUANTUM_PRESETS,
    AdaptiveQuantumController,
    GBSFighterConfig,
    GBSFighterDevice,
    decode_click_mask,
    get_action_table,
)

STATIC_DIR = PROJECT_ROOT / "static"


class ArenaBackendState:
    """Thread-safe container holding P1 and P2 GBS optical benches."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.p1_device = GBSFighterDevice(
            GBSFighterConfig.from_dict(QUANTUM_PRESETS["balanced_kof"]["config"]),
            seed=None,
        )
        self.p2_device = GBSFighterDevice(
            GBSFighterConfig.from_dict(QUANTUM_PRESETS["balanced_kof"]["config"]),
            seed=None,
        )
        self.p2_controller = AdaptiveQuantumController(self.p2_device)

    def get_device(self, fighter: str) -> GBSFighterDevice:
        return self.p1_device if fighter == "p1" else self.p2_device

    def init_payload(self) -> dict[str, Any]:
        with self.lock:
            return {
                "detectors": list(DETECTOR_METADATA),
                "clements_pairs": [list(p) for p in CLEMENTS_PAIRS],
                "presets": QUANTUM_PRESETS,
                "action_table": list(get_action_table()),
                "p1": {
                    "analytics": self.p1_device.analytics(),
                    "queue": self.p1_device.sample_batch(12),
                },
                "p2": {
                    "analytics": self.p2_device.analytics(),
                    "queue": self.p2_device.sample_batch(12),
                },
            }

    def configure_fighter(self, payload: dict[str, Any]) -> dict[str, Any]:
        fighter = "p1" if payload.get("fighter") == "p1" else "p2"
        preset_id = payload.get("preset")
        with self.lock:
            dev = self.get_device(fighter)
            if preset_id and preset_id in QUANTUM_PRESETS:
                cfg_dict = QUANTUM_PRESETS[preset_id]["config"]
                analytics = dev.configure(cfg_dict)
            else:
                cfg_dict = payload.get("config", {})
                analytics = dev.configure(cfg_dict)
            queue = dev.sample_batch(12)
            return {
                "fighter": fighter,
                "preset": preset_id,
                "analytics": analytics,
                "queue": queue,
            }

    def sample_fighter(self, payload: dict[str, Any]) -> dict[str, Any]:
        fighter = "p1" if payload.get("fighter") == "p1" else "p2"
        adaptive = bool(payload.get("adaptive", False))
        context = payload.get("context") or {}
        count = int(payload.get("count", 1))
        with self.lock:
            if fighter == "p2" and adaptive:
                ctx = dict(context)
                ctx["adaptive"] = True
                result = self.p2_controller.adapt_and_sample(ctx)
                result["fighter"] = "p2"
                return result
            dev = self.get_device(fighter)
            if count > 1:
                shots = dev.sample_batch(count)
                return {
                    "fighter": fighter,
                    "shot": shots[0],
                    "queue": shots,
                    "tactic": "manual_circuit",
                    "tactic_label": "自定义量子光路采样",
                    "analytics": dev.analytics(),
                }
            shot = dev.sample_action()
            return {
                "fighter": fighter,
                "shot": shot,
                "tactic": "manual_circuit",
                "tactic_label": "自定义量子光路采样",
                "analytics": dev.analytics(),
            }


BACKEND = ArenaBackendState()


class FlowerseaRequestHandler(BaseHTTPRequestHandler):
    server_version = "FlowerseaGBS/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send_json(self, data: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        ctype, _ = mimetypes.guess_type(str(target))
        if ctype is None:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype = f"{ctype}; charset=utf-8"
        content = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/init":
            self._send_json(BACKEND.init_payload())
            return
        if path == "/api/health":
            self._send_json({"ok": True, "project": "flowersea"})
            return
        if path == "/flowersea.html":
            standalone = (PROJECT_ROOT / "flowersea.html").read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(standalone)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(standalone)
            return
        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", "0"))
        body_bytes = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body_bytes.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/configure":
            self._send_json(BACKEND.configure_fighter(payload))
            return
        if path == "/api/sample":
            self._send_json(BACKEND.sample_fighter(payload))
            return
        if path == "/api/decode":
            if "clicks" in payload and isinstance(payload["clicks"], list):
                mask = sum((1 << i) for i, b in enumerate(payload["clicks"][:8]) if b)
            else:
                mask = int(payload.get("mask", 0)) & 0xFF
            self._send_json({"decoded": decode_click_mask(mask)})
            return

        self._send_json({"error": f"Unknown endpoint {path}"}, status=HTTPStatus.NOT_FOUND)


def run_server(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    httpd = ThreadingHTTPServer((host, port), FlowerseaRequestHandler)
    url = f"http://{host}:{port}"
    print(f"Flowersea (Quantum KOF · GBS Arena) running at {url}", flush=True)
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Flowersea server.", flush=True)
    finally:
        httpd.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Flowersea: Quantum KOF GBS Arena Server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--open", action="store_true", help="Open web browser automatically")
    args = parser.parse_args()
    run_server(host=args.host, port=args.port, open_browser=args.open)


if __name__ == "__main__":
    main()
