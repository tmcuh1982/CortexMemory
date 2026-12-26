"""No sockets or physical credentials. Run with the phone extra."""

import importlib.util
import time
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

import pytest

from cortexmemory import Unavailable

pytest.importorskip("webauthn")
pytest.importorskip("qrcode")
spec = importlib.util.spec_from_file_location(
    "qualify_phone", Path(__file__).parents[1] / "scripts/qualify_phone.py"
)
phone = importlib.util.module_from_spec(spec)
spec.loader.exec_module(phone)


def test_peer(monkeypatch):
    peer = {"ID": "fake", "TailscaleIPs": ["100.64.1.1"]}
    monkeypatch.setattr(phone, "ts", lambda *_: {"Node": {"StableID": "fake"}})
    assert phone.allowed("100.64.1.1", peer)
    assert not phone.allowed("100.64.1.2", peer)
    assert not phone.allowed("100.64.1.1", dict(peer, ID="different"))


@pytest.fixture
def trial(tmp_path):
    with ExitStack() as stack:
        yield phone.Trial("demo.example", stack, tmp_path)


def test_wrong_or_expired_bootstrap(trial):
    with pytest.raises(Unavailable):
        trial.dispatch("start", "Bearer wrong", {})
    trial.deadline = time.monotonic() - 1
    with pytest.raises(Unavailable):
        trial.dispatch("start", "Bearer " + trial.secret, {})


def register(trial, monkeypatch):
    def verify(**params):
        assert params["require_user_verification"]
        assert params["expected_origin"] == "https://demo.example:9443"
        assert params["expected_rp_id"] == "demo.example"
        assert params["expected_challenge"] == params["credential"]["proof"]
        return SimpleNamespace(
            credential_id=b"demo",
            credential_public_key=b"synthetic",
            sign_count=0,
            new_sign_count=1,
        )

    monkeypatch.setattr(phone, "verify_registration_response", verify)
    monkeypatch.setattr(phone, "verify_authentication_response", verify)
    launch = "Bearer " + trial.secret
    response = trial.dispatch("start", launch, {})
    auth = "Bearer " + response["token"]
    with pytest.raises(Unavailable):
        trial.dispatch("register", launch, {})
    trial.dispatch("register", auth, {"proof": trial.expected})
    return auth


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_scoped_decision(trial, monkeypatch, decision):
    auth = register(trial, monkeypatch)
    data = trial.dispatch("read", auth, {"proof": trial.expected})
    assert data["before"] != data["after"]
    assert trial.choices["approve"].challenge != trial.choices["reject"].challenge
    proof = {"proof": trial.choices[decision].challenge}
    assert trial.dispatch(decision, auth, proof) == {"decision": decision}
    assert not list(trial.view.root.rglob("*.md"))
    with pytest.raises(Unavailable):
        trial.dispatch(decision, auth, proof)


def test_invalid_registration_consumes_attempt(trial):
    auth = "Bearer " + trial.dispatch("start", "Bearer " + trial.secret, {})["token"]
    from webauthn.helpers.exceptions import WebAuthnException

    with pytest.raises(WebAuthnException):
        trial.dispatch("register", auth, {})
    with pytest.raises(Unavailable):
        trial.dispatch("register", auth, {})


def test_extended_revocation(tmp_path, monkeypatch):
    with ExitStack() as stack:
        trial = phone.Trial("demo.example", stack, tmp_path, extended=True)
        auth = register(trial, monkeypatch)
        for title, goal in [
            ("Poland", "reject"),
            ("Shared", "approve"),
            ("Shared", "revoke"),
        ]:
            data = trial.dispatch("read", auth, {"proof": trial.expected})
            assert (data["title"], data["goal"]) == (title, goal)
            assert trial.review.original.site == "PL"
            assert trial.review.original.scope == (
                "home" if title == "Poland" else "shared"
            )
            assert trial.dispatch("status", auth, {}) == {"revoked": False}
            with pytest.raises(Unavailable):
                trial.dispatch("cleared", auth, {})
            if goal != "revoke":
                proof = {"proof": trial.choices[goal].challenge}
                assert trial.dispatch(goal, auth, proof)["decision"] == goal
                assert not list(tmp_path.rglob("*.md"))
                with pytest.raises(Unavailable):
                    trial.dispatch(goal, auth, proof)
        assert trial.revoke_at
        late = {"proof": trial.choices["approve"].challenge}
        trial.revoke_at = time.monotonic() - 1
        trial.tick()
        assert trial.review is None and not list(tmp_path.rglob("*.md"))
        assert trial.dispatch("status", auth, {}) == {"revoked": True}
        for action in ("read", "approve", "reject"):
            with pytest.raises(Unavailable):
                trial.dispatch(action, auth, late)
        trial.dispatch("cleared", auth, {})
        assert trial.stage == "done"
