"""Direct WSGI calls. No browser, sockets or external services."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from cortexmemory import Fact, Store
from cortexmemory.obsidian import Projection
from cortexmemory.phone_web import PhoneWeb
from cortexmemory.service import Device, Policy, Service, SimulatedPhone

HOST = "127.0.0.1:41234"


def call(app, path, token="", nonce="", status=200, **changes):
    env = {
        "SERVER_PORT": "41234",
        "HTTP_HOST": HOST,
        "REMOTE_ADDR": "127.0.0.1",
        "HTTP_ORIGIN": "http://" + HOST,
        "REQUEST_METHOD": "POST",
        "PATH_INFO": path,
        "HTTP_AUTHORIZATION": "Bearer " + token,
        "HTTP_X_REVIEW": nonce,
        **changes,
    }

    def start(line, headers):
        assert int(line.split()[0]) == status
        values = dict(headers)
        assert values["Cache-Control"] == "no-store"
        assert "frame-ancestors 'none'" in values["Content-Security-Policy"]
        assert "Access-Control-Allow-Origin" not in values
        assert "Set-Cookie" not in values

    body = b"".join(app(env, start))
    if status != 200:
        assert body == b"{}"
    if path == "/" and status == 200:
        return body.decode()
    return json.loads(body)


@pytest.fixture(params=[("BE", "home"), ("PL", "home"), ("BE", "shared")])
def lab(tmp_path, request):
    site, scope = request.param
    with Store(tmp_path / "lab.db") as db:
        service = Service(db)
        service.configure(
            Policy(
                person="demo",
                homes={site},
                recording=True,
                writable_homes={site},
                correctable_homes={site},
                common=True,
                common_write=True,
                common_correct=True,
                obsidian_homes={site},
                obsidian_shared={site},
            )
        )
        key = service.provision(Device(name=site, site=site, room="test"))
        phone = SimulatedPhone(service, "demo")
        public = service.start(site, key, site)
        phone.pair(site, service.pairing_code(public))
        session = service.exchange(public)
        phone.create(
            site, Fact(text="PRIVATE_CANARY", source="test"), uuid4(), confirmed=True
        )
        item = service.create(
            session,
            Fact(text="Original", source="test"),
            uuid4(),
            scope=scope,
            confirmed=True,
        )
        with Projection(service, session, tmp_path / "view", scope=scope) as view:
            app = PhoneWeb(phone, view, (item.id,))
            note = next(view.root.rglob("Memory-*.md"))
            note.write_text(
                note.read_text().replace("Original", "<script>alert(1)</script>")
            )
            yield app, note, item


def test_browser_boundary(lab):
    app, _, _ = lab
    launch = app._launch
    page = call(app, "/", REQUEST_METHOD="GET")
    assert launch not in page and "Original" not in page and "__NONCE__" not in page
    assert "innerHTML" not in page and "textContent" in page
    for changes in [
        {"HTTP_HOST": "other.test:41234"},
        {"HTTP_ORIGIN": "null"},
        {"HTTP_ORIGIN": ""},
        {"HTTP_SEC_FETCH_SITE": "cross-site"},
        {"REMOTE_ADDR": "192.168.0.1"},
        {"QUERY_STRING": "user=demo"},
        {"HTTP_TRANSFER_ENCODING": "chunked"},
        {"CONTENT_LENGTH": "1"},
        {"REQUEST_METHOD": "GET"},
    ]:
        call(app, "/connect", launch, status=403, **changes)
    call(app, "/next", launch, status=403)
    token = call(app, "/connect", launch)["token"]
    call(app, "/connect", launch, status=403)
    call(app, "/next", status=403)
    call(app, "/memories", token, status=403)
    call(app, "/next", token, status=403, HTTP_ORIGIN="https://other.test")
    call(app, "/close", token)
    assert app.closed and not list(app.view.root.rglob("*.md"))
    call(app, "/next", token, status=403)


def test_browser_decisions(lab):
    app, note, item = lab
    token = call(app, "/connect", app._launch)["token"]
    review = call(app, "/next", token)
    assert review["site"] == item.site and review["scope"] == item.scope
    assert (
        review["before"] == "Original"
        and review["after"] == "<script>alert(1)</script>"
    )
    assert "PRIVATE_CANARY" not in str(review) and str(item.id) not in str(review)
    nonce = review["nonce"]
    call(app, "/check", token, nonce)
    call(app, "/approve", token, status=403)
    call(app, "/reject", token, nonce)
    assert "Original" in note.read_text()
    assert call(app, "/next", token) == {}
    call(app, "/approve", token, nonce, status=403)
    note.write_text(note.read_text().replace("Original", "Revised"))
    current = call(app, "/next", token)["nonce"]
    assert call(app, "/approve", token, current) == {"version": 2}
    assert "Revised" in note.read_text()
    call(app, "/approve", token, current, status=403)
    assert call(app, "/next", token) == {}


@pytest.mark.parametrize(
    "event", ["edit", "expiry", "revoke", "private", "disconnect", "unpaired"]
)
def test_browser_invalidation(lab, event):
    app, note, item = lab
    token = call(app, "/connect", app._launch)["token"]
    nonce = call(app, "/next", token)["nonce"]
    service = app.phone._service
    if event == "edit":
        note.write_text(note.read_text().replace("alert", "other"))
    elif event == "expiry":
        app._ticket = replace(app._ticket, expires=datetime.now(UTC))
    elif event == "revoke":
        service.revoke_person("demo")
    elif event == "private":
        service.set_private(item.site, True)
    elif event == "disconnect":
        service.disconnect(item.site)
    else:
        app.phone = SimulatedPhone(service, "demo")
    for route in ["/check", "/approve", "/reject"]:
        call(app, route, token, nonce, status=403)
    if event in ("revoke", "private", "disconnect"):
        assert not note.exists()
        call(app, "/next", token, status=403)
    else:
        assert service.current(app.view._request, item.id) == item


def test_launch_expiry(lab):
    app, _, _ = lab
    app._deadline = datetime.now(UTC)
    call(app, "/connect", app._launch, status=403)
    assert not app._session


def test_new_review_replaces_previous(lab):
    app, note, _ = lab
    connection = call(app, "/connect", app._launch)
    assert connection["folder"] == str(app.view.root)
    token = connection["token"]
    first = call(app, "/next", token)["nonce"]
    second = call(app, "/next", token)["nonce"]
    assert first != second
    call(app, "/approve", token, first, status=403)
    assert "Original" not in note.read_text()
    assert app.phone._service.current(app.view._request, app.keys[0]).version == 1
