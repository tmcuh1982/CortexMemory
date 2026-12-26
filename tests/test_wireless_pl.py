"""Rehearsal must detect failures without touching any device or network."""

import importlib.util
import json
from pathlib import Path

import pytest

from cortexmemory import Unavailable

spec = importlib.util.spec_from_file_location(
    "qualify_wireless_pl", Path(__file__).parents[1] / "scripts/qualify_wireless_pl.py"
)
pl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pl)


def test_offline_pl(capsys):
    assert pl.main() == 0
    raw = capsys.readouterr().out
    result = json.loads(raw)
    assert result["mode"] == "offline_simulation"
    assert result["software"] == "passed" and result["physical_qualified"] is False
    assert result["local_search"]["samples"] == 100
    assert result["local_search"]["p95_ms"] >= 0
    assert all(value is None for value in result["physical_ms"].values())
    assert "PRIVATE_CANARY" not in raw and "SECOND_FRAGMENT" not in raw


@pytest.mark.parametrize(
    "operation,expected", [("search", "public_search"), ("speak", "interrupt_voice")]
)
def test_unexpected_access_fails(monkeypatch, capsys, operation, expected):
    original = getattr(pl.Service, operation)

    def incorrect(self, *args, **kwargs):
        try:
            return original(self, *args, **kwargs)
        except Unavailable:
            return "SHOULD_NEVER_APPEAR"

    monkeypatch.setattr(pl.Service, operation, incorrect)
    assert pl.main() == 1
    raw = capsys.readouterr().out
    assert json.loads(raw)["check"] == expected
    assert "SHOULD_NEVER_APPEAR" not in raw


def test_unknown_failure_is_not_approval(monkeypatch, capsys):
    def failure():
        raise OSError("DO_NOT_LOG")

    monkeypatch.setattr(pl, "rehearse", failure)
    assert pl.main() == 1
    raw = capsys.readouterr().out
    assert "DO_NOT_LOG" not in raw
    assert json.loads(raw)["physical_qualified"] is False
