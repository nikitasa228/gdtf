"""Shared helpers of the browser tests and the screenshot script: a built site with accounts served by the mock API,
and a Playwright Chromium.

Playwright is optional (pip install playwright); set PLAYWRIGHT_BROWSERS_PATH to a folder with a Chromium build, or
CANDELA_CHROMIUM to a chromium/chrome executable.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

TESTS = Path(__file__).resolve().parent
WEBSITE = TESTS.parent
sys.path.insert(0, str(TESTS))

from mock_api import make_server  # noqa: E402  (the folder is put on the path just above)

try:
    from playwright.sync_api import sync_playwright

    HAVE_PLAYWRIGHT = True
except ImportError:  # pragma: no cover - depends on the machine
    sync_playwright = None
    HAVE_PLAYWRIGHT = False


def chromium_path() -> str | None:
    """A Chromium executable: CANDELA_CHROMIUM, else the newest chrome in PLAYWRIGHT_BROWSERS_PATH, else Playwright's own."""
    explicit = os.environ.get("CANDELA_CHROMIUM")
    if explicit and Path(explicit).is_file():
        return explicit
    browsers = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if browsers:
        candidates = sorted(Path(browsers).glob("chromium-*/chrome-linux*/chrome"))
        if candidates:
            return str(candidates[-1])
    return None


def build_site(out: Path, *extra: str) -> None:
    """Builds the site into `out` (quietly); raises with the build's output on failure."""
    result = subprocess.run(
        [sys.executable, str(WEBSITE / "build.py"), "--out", str(out), "--quiet", *extra],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"build failed:\n{result.stdout}\n{result.stderr}")


@contextmanager
def served_site(*extra: str) -> Iterator[str]:
    """Builds the site with accounts into a temporary folder and serves it with the mock API; yields the base URL."""
    folder = Path(tempfile.mkdtemp(prefix="candela-browser-"))
    try:
        dist = folder / "dist"
        build_site(dist, "--api", *extra)
        server = make_server(dist, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}/"
        finally:
            server.shutdown()
            server.server_close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@contextmanager
def browser() -> Iterator[object]:
    """A headless Chromium (Playwright Browser)."""
    if not HAVE_PLAYWRIGHT:
        raise RuntimeError("Playwright is not installed (pip install playwright)")
    with sync_playwright() as playwright:
        path = chromium_path()
        launched = playwright.chromium.launch(executable_path=path) if path else playwright.chromium.launch()
        try:
            yield launched
        finally:
            launched.close()
