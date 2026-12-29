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


def test_signed_journey(tmp_path, monkeypatch):
    import json
    from hashlib import sha256
    from secrets import token_bytes

    import cbor2
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from webauthn.helpers import bytes_to_base64url as encode
    from webauthn.helpers.exceptions import WebAuthnException

    from cortexmemory.vault import Vault

    key = token_bytes(32)
    private = ec.generate_private_key(ec.SECP256R1())
    numbers = private.public_key().public_numbers()
    cose = cbor2.dumps(
        {1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32), -3: numbers.y.to_bytes(32)}
    )
    cid = token_bytes(32)

    def boot():
        return phone.Store(tmp_path / "live", vault=Vault(key, tmp_path / "journal"))

    def launch(mode, peer="fake"):
        trial = phone.Journey("demo.example", stack, peer, boot, mode)
        trial.dispatch("start", "Bearer " + trial.secret, {})
        return trial

    def sign(trial):
        register = trial.stage == "register"
        client = json.dumps(
            {
                "type": "webauthn.create" if register else "webauthn.get",
                "challenge": encode(trial.expected),
                "origin": trial.origin,
            }
        ).encode()
        raw = (
            sha256(trial.host.encode()).digest()
            + bytes([69 if register else 5])
            + bytes(4)
        )
        response = {"clientDataJSON": encode(client)}
        if register:
            raw += bytes(16) + len(cid).to_bytes(2) + cid + cose
            response["attestationObject"] = encode(
                cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": raw})
            )
        else:
            response.update(
                authenticatorData=encode(raw),
                signature=encode(
                    private.sign(
                        raw + sha256(client).digest(), ec.ECDSA(hashes.SHA256())
                    )
                ),
                userHandle=encode(bytes.fromhex(trial.record.handle)),
            )
        return {
            "id": encode(cid),
            "rawId": encode(cid),
            "type": "public-key",
            "response": response,
        }

    def send(trial, data=None):
        return trial.dispatch(
            trial.stage, "Bearer " + trial.secret, data or sign(trial)
        )

    with ExitStack() as stack:
        trial = launch("enroll")
        send(trial)
        assert not trial.service.registration_ids(trial.person)
        proof = sign(trial)
        send(trial, proof)
        for _ in range(4):
            result = send(trial)
        assert "active" in result["journey"]
        stack.close()
        with pytest.raises(Unavailable):
            launch("travel", "other")
        stack.close()
        with pytest.raises(Unavailable):
            launch("enroll")
        stack.close()
        trial = launch("travel")
        with pytest.raises(WebAuthnException):
            send(trial, proof)
        stack.close()

        def corrections(name, **limits):
            root = tmp_path / name
            root.mkdir(mode=0o700)
            app = phone.Corrections("demo.example", stack, "fake", boot, root, **limits)
            app.dispatch("start", "Bearer " + app.secret, {})
            return app

        def jar(app):
            return [phone.COOKIE + "=" + app.cookie]

        for mode in ("logout", "expired", "policy", "unsigned"):
            trial = corrections(mode)
            send(trial)
            auth = "Bearer " + trial.secret
            cookies = jar(trial)
            for bad in ([], ["other=x"], cookies * 2, [phone.COOKIE + "=wrong"]):
                with pytest.raises(Unavailable):
                    trial.dispatch("status", auth, {}, bad)
            with pytest.raises(Unavailable):
                trial.dispatch("status", "Bearer wrong", {}, cookies)
            if mode == "logout":
                trial.dispatch("logout", auth, {}, cookies)
                assert not trial.cookie and not list(trial.root.rglob("*.md"))
            elif mode == "expired":
                trial.deadline = time.monotonic() - 1
            elif mode == "policy":
                trial.demo.revoke_device("BE")
            else:
                with pytest.raises(WebAuthnException):
                    trial.dispatch("approve", auth, {}, cookies)
            with pytest.raises(Unavailable):
                trial.dispatch("resume", auth, {}, cookies)
            stack.close()

        for case in ("changed", "stale"):
            trial = corrections(case, duration=45, idle=20)
            now = time.monotonic()
            send(trial)
            assert now + 44 <= trial.end <= time.monotonic() + 45
            assert now + 19 <= trial.deadline <= time.monotonic() + 20
            auth = "Bearer " + trial.secret
            cookies = jar(trial)
            if case == "changed":
                trial.note.write_text(
                    trial.note.read_text().replace("du lait", "du sucre")
                )
                with pytest.raises(Unavailable):
                    trial.dispatch("resume", auth, {}, cookies)
            else:
                trial.expected = trial.choices["approve"].challenge
                old = sign(trial)
                resumed = trial.dispatch("resume", auth, {}, cookies)
                with pytest.raises(WebAuthnException):
                    trial.dispatch(
                        "approve", "Bearer " + resumed["token"], old, cookies
                    )
            stack.close()

        trial = corrections("wrong")
        send(trial)
        trial.expected = trial.choices["approve"].challenge
        with pytest.raises(WebAuthnException):
            trial.dispatch("reject", "Bearer " + trial.secret, sign(trial), jar(trial))
        stack.close()
        trial = corrections("all")
        trial.test_reload = True
        auth = "Bearer " + trial.secret
        for label in ("Belgium", "Poland", "Shared"):
            for action in ("approve", "reject"):
                if trial.index == 0:
                    page = send(trial)
                    cookies = jar(trial)
                else:
                    with pytest.raises(Unavailable):
                        trial.dispatch("read", auth, {})
                    page = trial.dispatch("read", auth, {}, cookies)
                deadline = trial.deadline
                with pytest.raises(Unavailable):
                    trial.dispatch("resume", auth, {}, [])
                resumed = trial.dispatch("resume", auth, {}, cookies)
                assert bool(page.get("reload")) == (trial.index == 0)
                assert "reload" not in resumed
                assert resumed["resumed"] and trial.deadline == deadline
                assert all(resumed[k] == page[k] for k in ("before", "after", "title"))
                assert resumed["choices"] != page["choices"]
                with pytest.raises(Unavailable):
                    trial.dispatch("resume", auth, {}, cookies)
                auth = "Bearer " + resumed["token"]
                assert page["session"] and trial.cookie not in str(page)
                assert page["title"].startswith(label) and page["goal"] == action
                assert trial.dispatch("status", auth, {}, cookies) == {"revoked": False}
                trial.expected = trial.choices[action].challenge
                signed = sign(trial)
                result = trial.dispatch(action, auth, signed, cookies)
                assert bool(result.get("reload")) == (trial.index == 1)
                if trial.stage == "next":
                    deadline = trial.deadline
                    resumed = trial.dispatch("resume", auth, {}, cookies)
                    assert (
                        resumed["journey"] == result["journey"]
                        and trial.deadline == deadline
                    )
                    auth = "Bearer " + resumed["token"]
                with pytest.raises(Unavailable):
                    trial.dispatch(action, auth, signed, cookies)
        assert "Trois coffres vérifiés" in result["journey"]
        assert not list(trial.root.rglob("*.md"))
        stack.close()
        with monkeypatch.context() as clock:
            now = time.monotonic()
            clock.setattr(phone.time, "monotonic", lambda: now)
            root = tmp_path / "expiry"
            root.mkdir(mode=0o700)
            trial = phone.Expiry("demo.example", stack, "fake", boot, root)
            trial.dispatch("start", "Bearer " + trial.secret, {})
            assert send(trial)["wait"] == 1
            for phase in (0, 1):
                cookies = jar(trial)
                auth = "Bearer " + trial.secret
                if phase:
                    now += 6
                    trial.expected = trial.choices["approve"].challenge
                    wait = trial.dispatch("approve", auth, sign(trial), cookies)
                    assert wait == {"wait": 2, "milliseconds": 19000}
                now = trial.deadline
                trial.tick()
                assert not list(root.rglob("*.md"))
                with pytest.raises(Unavailable):
                    trial.dispatch("read", auth, {}, cookies)
                with pytest.raises(Unavailable):
                    trial.dispatch("resume", auth, {}, cookies)
                assert trial.stage == "blocked"
                new = trial.dispatch("reauth", auth, {}, cookies)
                assert "options" in new and "before" not in new
                with pytest.raises(Unavailable):
                    trial.dispatch("read", auth, {}, cookies)
                assert send(trial)["title"].startswith("Belgium")
                assert cookies != jar(trial)
            stack.close()

        trial = launch("revoke")
        for _ in range(6):
            result = send(trial)
        assert "Accès refusé" in result["journey"]
        stack.close()
        with pytest.raises(Unavailable):
            launch("travel")
        stack.close()

        # A revocation between a signed decision and the next read must win.
        trial = launch("enroll")
        send(trial)
        send(trial)
        stack.close()
        trial = corrections("lost")
        send(trial)
        cookies = jar(trial)
        auth = "Bearer " + trial.secret
        trial.expected = trial.choices["approve"].challenge
        trial.dispatch("approve", auth, sign(trial), cookies)
        trial.service.revoke_registration(trial.person, trial.key)
        with pytest.raises(Unavailable):
            trial.dispatch("resume", auth, {}, cookies)
        assert not trial.cookie and not list(trial.root.rglob("*.md"))


def test_cookie_and_origin():
    from email.message import Message

    headers = Message()
    headers["Host"] = "demo.example:9443"
    headers["Origin"] = "https://demo.example:9443"
    headers["Authorization"] = "Bearer example"
    headers["Content-Type"] = "application/json"
    phone.check_origin(headers, headers["Origin"])
    with pytest.raises(Unavailable):
        phone.check_origin(headers, "https://other.example:9443")
    headers["Sec-Fetch-Site"] = "cross-site"
    with pytest.raises(Unavailable):
        phone.check_origin(headers, headers["Origin"])
    assert (
        phone.cookie_header("opaque")
        == "__Host-CortexMemory=opaque; Path=/; Secure; HttpOnly; SameSite=Strict"
    )
    assert "Max-Age=0" in phone.cookie_header(None)


def test_session_limits():
    phone.session_limits(295, 90)
    phone.session_limits(10, 10)
    for limits in ((296, 10), (10, 11), (20, 0), (20, 9), (30.0, 15)):
        with pytest.raises(ValueError):
            phone.session_limits(*limits)
