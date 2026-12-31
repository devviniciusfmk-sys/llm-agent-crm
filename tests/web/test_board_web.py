"""Runs web/tests in headless Chromium (no Node on this server). Skips when no browser exists."""
import functools
import glob
import http.server
import json
import os
import shutil
import subprocess
import threading

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "web")


def _chrome():
    for p in [os.environ.get("CHROME_BIN"), shutil.which("chromium"), shutil.which("google-chrome")]:
        if p:
            return p
    g = glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome"))
    return g[0] if g else None


@pytest.fixture(scope="module")
def server():
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=os.path.abspath(ROOT))
    h.log_message = lambda *a, **k: None
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()


@pytest.mark.parametrize("width", [1280])
def test_board_logic_in_browser(server, width):
    chrome = _chrome()
    if not chrome:
        pytest.skip("no Chromium")
    out = subprocess.run(
        [chrome, "--headless=new", "--no-sandbox", "--disable-gpu", f"--window-size={width},800",
         "--virtual-time-budget=20000", "--dump-dom", f"http://127.0.0.1:{server}/tests/index.html"],
        capture_output=True, text=True, timeout=90)
    dom = out.stdout
    start = dom.index('<pre id="out">') + len('<pre id="out">')
    data = json.loads(dom[start:dom.index("</pre>", start)].replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))
    bad = [r for r in data["results"] if not r["ok"]]
    assert not bad, bad
    assert data["total"] >= 21
