import importlib.abc
import importlib.util
import logging
import sys
import types

import pytest

from app.worker.__main__ import neighbours


class _BrokenWiring(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path, target=None):
        if fullname != "app.wiring":
            return None
        return importlib.util.spec_from_loader(fullname, self)

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raise ImportError("langgraph missing")


def test_absent_wiring_uses_the_standalone_agent(monkeypatch, caplog):
    """A present wiring module must not run when the lookup says the file is missing."""
    real_find_spec = importlib.util.find_spec
    loaded = types.ModuleType("app.wiring")

    def build_agent():
        raise KeyError("DATABASE_URL")

    loaded.build_agent = build_agent
    loaded.build_search = lambda: None
    loaded.__spec__ = importlib.util.spec_from_loader("app.wiring", loader=None)

    def hide_wiring(name, *args, **kwargs):
        if name == "app.wiring":
            return None
        return real_find_spec(name, *args, **kwargs)

    monkeypatch.setitem(sys.modules, "app.wiring", loaded)
    monkeypatch.setattr(importlib.util, "find_spec", hide_wiring)
    caplog.set_level(logging.WARNING, logger="app.worker")
    agent, search = neighbours()
    assert agent.answer((), None, search).intent == "other"
    assert search.find("plano") == []
    assert "app.wiring is absent" in caplog.text


def test_a_broken_wiring_import_is_not_hidden():
    finder = _BrokenWiring()
    sys.meta_path.insert(0, finder)
    sys.modules.pop("app.wiring", None)
    try:
        with pytest.raises(ImportError, match="langgraph missing"):
            neighbours()
    finally:
        if finder in sys.meta_path:
            sys.meta_path.remove(finder)
        sys.modules.pop("app.wiring", None)
