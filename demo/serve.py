"""Serve the interactive payoff page locally (standard library only).

Usage::

    uv run python demo/serve.py            # http://localhost:8000
    uv run python demo/serve.py --port 8080 --no-browser

The page is ``demo/index.html``; requests for ``/di_pricing/...`` are served
from ``src/di_pricing`` so that the browser runs the package's real source.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import webbrowser
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent
PKG_DIR = DEMO_DIR.parent / "src" / "di_pricing"


class DemoHandler(http.server.SimpleHTTPRequestHandler):
    """Static handler mapping ``/di_pricing/`` to the package source."""

    def translate_path(self, path: str) -> str:
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith("/di_pricing/"):
            target = (PKG_DIR / clean.removeprefix("/di_pricing/")).resolve()
            if PKG_DIR in target.parents:
                return str(target)
            return str(PKG_DIR / "__missing__")
        return super().translate_path(path)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the di-pricing payoff page.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    handler = functools.partial(DemoHandler, directory=str(DEMO_DIR))
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        url = f"http://localhost:{args.port}/"
        print(f"di-pricing demo on {url}  (Ctrl+C to stop)")
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
