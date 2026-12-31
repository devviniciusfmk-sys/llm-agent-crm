"""The daily scheduler's hour. No database: run and sleep are replaced."""

from __future__ import annotations

import pytest

from demo.seed import seed


class Scheduled(Exception):
    pass


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    def sleep(seconds: float) -> None:
        seen.append("sleep")
        raise Scheduled

    monkeypatch.setenv("DATABASE_URL", "postgresql://not-used.invalid/none")
    monkeypatch.setattr(seed, "run", lambda *args, **kwargs: seen.append("run"))
    monkeypatch.setattr(seed.time, "sleep", sleep)
    return seen


@pytest.mark.parametrize("text", ["24", "-1", "06h31", "", " ", "6.5", "+6", "1_0", "²", "six"])
def test_a_bad_hour_stops_before_scheduling(
    monkeypatch: pytest.MonkeyPatch, calls: list[str], text: str
) -> None:
    monkeypatch.setenv("RESET_HOUR_UTC", text)
    with pytest.raises(SystemExit, match="RESET_HOUR_UTC must be a whole hour from 0 to 23"):
        seed.main(["--daily"])
    assert calls == []


@pytest.mark.parametrize("hour", range(24))
def test_every_hour_of_the_day_is_accepted(hour: int) -> None:
    assert seed.reset_hour(str(hour)) == hour
    assert seed.reset_hour(f"{hour:02d}") == hour


@pytest.mark.parametrize(("text", "hour"), [(None, 6), ("0", 0), ("23", 23)])
def test_the_scheduler_uses_the_hour(
    monkeypatch: pytest.MonkeyPatch, calls: list[str], text: str | None, hour: int
) -> None:
    if text is None:
        monkeypatch.delenv("RESET_HOUR_UTC", raising=False)
    else:
        monkeypatch.setenv("RESET_HOUR_UTC", text)
    used: list[int] = []
    real = seed.next_reset
    monkeypatch.setattr(seed, "next_reset", lambda now, h: used.append(h) or real(now, h))
    with pytest.raises(Scheduled):
        seed.main(["--daily"])
    assert used == [hour]
    assert calls == ["sleep"]


def test_a_huge_bad_hour_is_refused_without_being_echoed(
    monkeypatch: pytest.MonkeyPatch, calls: list[str]
) -> None:
    monkeypatch.setenv("RESET_HOUR_UTC", "9" * 5000)
    with pytest.raises(SystemExit) as refused:
        seed.main(["--daily"])
    assert str(refused.value) == (
        "RESET_HOUR_UTC must be a whole hour from 0 to 23, got 5000 characters"
    )
    assert calls == []


def test_leading_zeros_do_not_count_towards_the_limit() -> None:
    assert seed.reset_hour("0" * 5000 + "6") == 6
    assert seed.reset_hour("0" * 5000) == 0
