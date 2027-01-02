import re
from pathlib import Path

from fastapi.testclient import TestClient

from app import main

SCREENS = Path(__file__).resolve().parents[2] / "web" / "src" / "screens"


def test_screen_paths_serve_the_app_and_unknown_paths_stay_404(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<div id=root></div>", encoding="utf-8")
    monkeypatch.setattr(main, "WEB_DIST", tmp_path)
    client = TestClient(main.create_app())

    for path in ("/", *main.SCREEN_PATHS, *(path + "/" for path in main.SCREEN_PATHS), "/deal?tab=tasks&id=3", "/deal?id=3"):
        response = client.get(path)
        assert response.status_code == 200 and "id=root" in response.text, path
    for path in ("/nope", "/api/nope"):
        assert client.get(path).status_code == 404, path


def test_every_screen_has_a_server_path():
    declared = set()
    for file in SCREENS.glob("*.tsx"):
        declared.update(re.findall(r'route = \{ path: "([^"]+)"', file.read_text(encoding="utf-8")))
    assert declared == {"/home", "/pipeline", "/conversations", "/agent", "/deal", "/sign-in"}
    assert declared - {"/"} <= set(main.SCREEN_PATHS)
