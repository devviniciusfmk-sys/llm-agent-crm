from fastapi.testclient import TestClient

from app import wiring
from app.main import create_app
from contracts.interfaces import Turn


def test_health_is_503_without_a_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = TestClient(create_app()).get("/health")
    assert response.status_code == 503
    assert response.json()["fake_parts"] == wiring.fake_parts()


def test_health_is_200_with_the_contract_schema(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    assert TestClient(create_app()).get("/health").status_code == 200


def test_missing_block_is_none_and_broken_block_raises():
    assert wiring.optional("app.nothing.routes", "router") is None
    try:
        wiring.optional("app.wiring", "not_there")
    except AttributeError:
        return
    raise AssertionError("a block without the agreed attribute must fail loudly")


def test_fakes_answer_like_the_contract(monkeypatch):
    if "agent" not in wiring.fake_parts() or "search" not in wiring.fake_parts():
        return  # the real blocks have their own tests
    search = wiring.build_search()
    result = wiring.build_agent().answer([Turn(1, "customer", "hi")], None, search)
    assert search.find("warranty") == []
    assert result.intent == "other" and result.changes == ()
