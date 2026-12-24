"""Exercise the WSGI contract directly, without sockets."""

import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import UUID, uuid4

import pytest

from cortexmemory import Fact, Store, Unavailable
from cortexmemory.api import LocalAPI
from cortexmemory.service import DISCREET, Device, Policy, Service, SimulatedPhone
from cortexmemory.simulation import Event, FakeCalendar

marker = "MARQUEUR_PRIVE_948"
secret = Fact(text=marker, source="simulation")
note = {"text": "Lait", "source": "test"}


class Robot:
    def __init__(self, service, api, site):
        self.api = api
        self.site = site
        self.key = service.provision(Device(name=site, site=site, room="test"))
        self.session = ""

    def call(self, method, path, body=None, status=200):
        raw = json.dumps({} if body is None else body).encode()
        env = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "CONTENT_LENGTH": str(len(raw)),
            "CONTENT_TYPE": "application/json",
            "HTTP_AUTHORIZATION": "Bearer " + self.key,
            "HTTP_X_DEVICE": self.site,
            "HTTP_X_SESSION": self.session,
        }
        env["wsgi.input"] = BytesIO(raw)

        def response(line, headers):
            assert int(line.split()[0]) == status
            assert dict(headers)["Cache-Control"] == "no-store"
            UUID(dict(headers)["X-Request-ID"])

        payload = b"".join(self.api(env, response))
        assert marker.encode() not in payload and self.key.encode() not in payload
        return json.loads(payload)

    def start(self):
        self.session = ""
        result = self.call("POST", "/sessions", {"site": self.site})
        self.session = result["session"]
        return result["pairing"]

    def login(self, phone):
        phone.pair(self.site, self.start())
        self.session = self.call("POST", "/sessions/exchange")["session"]

    def create(self, scope="home", status=200):
        return self.call(
            "POST",
            "/memories",
            {
                "scope": scope,
                "fact": note,
                "operation": str(uuid4()),
                "confirmed": True,
            },
            status,
        )


@pytest.fixture
def calendar():
    return FakeCalendar(
        "owner", (Event(starts=datetime.now(UTC) + timedelta(days=1), title=marker),)
    )


@pytest.fixture
def lab(tmp_path, calendar):
    with Store(tmp_path / "lab.db") as db:
        service = Service(db, calendar=calendar)
        service.configure(
            Policy(
                person="owner",
                inbox=True,
                message_send={"PL", "BE"},
                message_receive={"PL", "BE"},
                message_receipt={"PL", "BE"},
                homes={"PL", "BE"},
                writable_homes={"PL", "BE"},
                common=True,
                common_write=True,
                common_correct=True,
                common_delete=True,
                recording=True,
            )
        )
        service.configure(
            Policy(
                person="resident",
                homes={"PL"},
                recording=False,
                inbox=True,
                message_receive={"PL"},
                message_receipt={"PL"},
                guest_deposit={"PL"},
            )
        )
        api = LocalAPI(service)
        yield (
            service,
            SimulatedPhone(service, "owner"),
            Robot(service, api, "PL"),
            Robot(service, api, "BE"),
        )


def test_pairing(lab):
    _service, phone, pl, be = lab
    assert pl.call("GET", "/health") == {"status": "ok"}
    key = pl.key
    pl.key = be.key
    pl.call("POST", "/sessions", {"site": "PL"}, 404)
    pl.key = key
    code = pl.start()
    be.start()
    public = pl.session
    pl.call("POST", "/sessions/exchange", status=404)
    pl.create(status=404)
    with pytest.raises(Unavailable):
        phone.pair("BE", code)
    phone.pair("PL", code)
    with pytest.raises(Unavailable):
        phone.pair("PL", code)
    token = pl.call("POST", "/sessions/exchange")["session"]
    pl.call("POST", "/sessions/exchange", status=404)
    assert token != public
    be.session = token
    be.call("POST", "/memories/search", status=404)
    pl.session = token
    pl.create()
    pl.key = be.key
    pl.call("POST", "/memories/search", status=404)


def test_scopes_and_history(lab):
    service, phone, pl, be = lab
    pl.login(phone)
    be.login(phone)
    home = pl.create()
    shared = pl.create("shared")
    assert be.call("POST", "/memories/search") == [shared]
    search = "/memories/search"
    assert pl.call("POST", search, {"scope": "home", "limit": 1}) == [home]
    assert be.call("POST", search, {"scope": "home", "origin": "PL"}) == []
    assert be.call("POST", search, {"scope": "shared", "origin": "PL"}) == [shared]
    assert be.call("POST", search, {"scope": "shared", "origin": "BE"}) == []
    be.call("POST", search, {"scope": "unknown"}, 400)
    path = "/memories/" + shared["id"]
    edit = {"expected": 1, "confirmed": True, "fact": {"text": "Thé", "source": "test"}}
    updated = be.call("PATCH", path, edit)
    be.call("PATCH", path, edit, 409)
    assert pl.call("GET", path + "/history") == [updated, shared]
    be.call("DELETE", path, {"expected": 2, "confirmed": True})
    pl.call("GET", path + "/history", status=404)
    assert pl.call("POST", "/memories/search") == [home]
    assert be.call("POST", "/memories/search") == []
    resident = SimulatedPhone(service, "resident")
    pl.login(resident)
    assert pl.call("POST", "/memories/search") == [home]
    pl.create(status=404)
    with pytest.raises(Unavailable):
        resident.create("PL", secret, uuid4(), confirmed=True)


def test_private_isolation(lab, capsys):
    service, phone, pl, be = lab
    pl.login(phone)
    be.login(phone)
    with pytest.raises(Unavailable):
        phone.create("PL", secret, uuid4())
    item = phone.create("PL", secret, uuid4(), confirmed=True)
    code = phone.approve_read("BE", item.id)
    with pytest.raises(Unavailable):
        phone.read("PL", code, item.id)
    assert phone.read("BE", code, item.id) == item
    with pytest.raises(Unavailable):
        phone.read("BE", code, item.id)
    for robot in [pl, be]:
        assert robot.call("POST", "/memories/search") == []
        assert robot.call("POST", "/memories/search", {"scope": "private"}) == []

        def history(key, robot=robot):
            return robot.call("GET", f"/memories/{key}/history", status=404)

        assert history(item.id) == history(uuid4())
        robot.create("private", 404)
        robot.call(
            "POST",
            "/memories/search",
            {"private_channel": True, "person": "owner", "query": marker},
            400,
        )
        robot.call(
            "POST",
            "/memories",
            {
                "fact": note,
                "operation": str(uuid4()),
                "scope": "shared",
                "confirmed": "true",
            },
            400,
        )
        robot.call("POST", "/phone/read", {"code": code}, 404)
    resident = SimulatedPhone(service, "resident")
    pl.login(resident)
    with pytest.raises(Unavailable):
        resident.read("PL", resident.approve_read("PL", item.id), item.id)
    output = capsys.readouterr()
    assert not output.out and not output.err


@pytest.mark.parametrize("event", ["end", "restart", "device", "person", "policy"])
def test_pending_release_revoked(lab, event):
    service, phone, pl, be = lab
    pl.login(phone)
    be.login(phone)
    item = phone.create("PL", secret, uuid4(), confirmed=True)
    code = phone.approve_read("PL", item.id)
    previous = pl.session
    if event == "end":
        pl.call("DELETE", "/sessions")
    elif event == "restart":
        pl.start()
    elif event == "device":
        service.revoke_device("PL")
    elif event == "person":
        service.revoke_person("owner")
    else:
        service.configure(Policy(person="owner"))
    with pytest.raises(Unavailable):
        phone.read("PL", code, item.id)
    pl.session = previous
    pl.call("POST", "/memories/search", status=404)
    be.call(
        "POST", "/memories/search", status=404 if event in {"person", "policy"} else 200
    )


def test_pending_pairing(lab, monkeypatch):
    service, phone, pl, be = lab
    now = datetime.now(UTC)

    class Clock:
        @staticmethod
        def now(tz):
            return now

    monkeypatch.setattr("cortexmemory.service.datetime", Clock)
    code = pl.start()
    phone.pair("BE", be.start())
    now += timedelta(seconds=60)
    with pytest.raises(Unavailable):
        phone.pair("PL", code)
    be.call("POST", "/sessions/exchange", status=404)
    phone.pair("PL", pl.start())
    service.configure(Policy(person="owner"))
    pl.call("POST", "/sessions/exchange", status=404)


def test_model_input_and_interruption(lab):
    _, phone, pl, be = lab
    pl.login(phone)
    be.login(phone)
    phone.create("PL", secret, uuid4(), confirmed=True)
    pl.create()
    shared = pl.create("shared")
    path = "/memories/" + shared["id"]
    model_inputs = []
    model_inputs.append(be.call("POST", "/memories/search"))
    assert model_inputs == [[shared]]
    assert be.call("GET", path) == shared
    be.start()
    assert be.call("GET", path, status=404) == {"error": "unavailable"}
    assert pl.call("GET", path) == shared
    pl.call("DELETE", path, {"expected": 1, "confirmed": True})
    pl.call("GET", path, status=404)


def test_revoke_during_read(lab, monkeypatch):
    service, phone, pl, _ = lab
    pl.login(phone)
    item = phone.create("PL", secret, uuid4(), confirmed=True)
    code = phone.approve_read("PL", item.id)
    original = Store.current

    def revoked(store, *args):
        row = original(store, *args)
        service.revoke_device("PL")
        return row

    monkeypatch.setattr(Store, "current", revoked)
    with pytest.raises(Unavailable):
        phone.read("PL", code, item.id)


def test_calendar_discretion(lab, calendar):
    service, phone, pl, be = lab
    pl.start()
    reply = {"reply": DISCREET}
    assert pl.call("POST", "/calendar/query") == reply
    resident = SimulatedPhone(service, "resident")
    pl.login(resident)
    be.login(phone)
    assert pl.call("POST", "/calendar/query") == reply
    assert be.call("POST", "/calendar/query") == reply
    with pytest.raises(Unavailable):
        resident.approve_calendar("PL")
    code = phone.approve_calendar("BE")
    pl.login(phone)
    with pytest.raises(Unavailable):
        phone.next_event("PL", code)
    with pytest.raises(Unavailable):
        phone.read("BE", code, uuid4())
    assert calendar.calls == 0
    assert phone.next_event("BE", code).title == marker
    with pytest.raises(Unavailable):
        phone.next_event("BE", code)
    assert calendar.calls == 1
    calendar.events = ()
    assert pl.call("POST", "/calendar/query") == reply
    assert calendar.calls == 1
    assert phone.next_event("BE", phone.approve_calendar("BE")) is None
    assert be.call("POST", "/voice/next") == {"fragment": None}


def test_calendar_expiry_and_revocation(lab, calendar, monkeypatch):
    service, phone, pl, _ = lab
    now = datetime.now(UTC)

    class Clock:
        @staticmethod
        def now(tz):
            return now

    monkeypatch.setattr("cortexmemory.service.datetime", Clock)
    pl.login(phone)
    code = phone.approve_calendar("PL")
    now += timedelta(seconds=60)
    with pytest.raises(Unavailable):
        phone.next_event("PL", code)
    assert calendar.calls == 0
    code = phone.approve_calendar("PL")

    def interrupt(now):
        service.revoke_person("owner")
        return calendar.events[0]

    monkeypatch.setattr(calendar, "upcoming", interrupt)
    with pytest.raises(Unavailable):
        phone.next_event("PL", code)


def message():
    return {
        "recipient": "resident",
        "destination": "PL",
        "operation": str(uuid4()),
        "text": marker,
        "confirmed": True,
    }


def test_private_delivery(lab):
    service, phone, pl, be = lab
    be.login(phone)
    pl.login(phone)
    data = message()
    be.call("POST", "/messages", {**data, "confirmed": False}, 404)
    be.call("POST", "/messages", {**data, "destination": "BE"}, 404)
    receipt = be.call("POST", "/messages", data)
    assert be.call("POST", "/messages", data) == receipt
    key = UUID(receipt["id"])
    assert phone.receive("PL") is None
    assert not phone.acknowledged("PL", key)
    resident = SimulatedPhone(service, "resident")
    be.login(resident)
    with pytest.raises(Unavailable):
        resident.receive("BE")
    pl.login(resident)
    assert pl.call("POST", "/memories/search") == []
    assert pl.call("POST", "/voice/next") == {"fragment": None}
    assert not resident.acknowledged("PL", key)
    delivery = resident.receive("PL")
    assert (delivery.id, delivery.text, delivery.origin, delivery.sender) == (
        key,
        marker,
        "BE",
        "owner",
    )
    assert resident.acknowledged("PL", key)
    be.login(phone)
    assert be.call("POST", "/messages", data) == receipt
    be.call("POST", "/messages", {**data, "text": "autre"}, 409)
    assert resident.receive("PL") is None
    pl.call("POST", "/messages", message(), 404)
    service.revoke_device("PL")
    with pytest.raises(Unavailable):
        resident.acknowledged("PL", key)


def test_limited_guest(lab):
    service, _, pl, be = lab
    be.start()
    be.call("POST", "/messages", {**message(), "text": "a" * 161}, 404)
    be.call("POST", "/messages", message())
    be.start()
    be.call("POST", "/messages", message(), 404)
    resident = SimulatedPhone(service, "resident")
    pl.login(resident)
    assert resident.receive("PL").sender is None
    assert resident.receive("PL") is None


@pytest.mark.parametrize(
    "event", ["end", "restart", "person", "device", "edit", "forget"]
)
def test_voice_interruption(lab, event):
    service, phone, pl, be = lab
    pl.login(phone)
    be.login(phone)
    private = phone.create("PL", secret, uuid4(), confirmed=True)
    pl.call("POST", "/voice/queue", {"id": str(private.id)}, 404)
    local = pl.create()
    be.call("POST", "/voice/queue", {"id": local["id"]}, 404)
    item = pl.create("shared")
    path = "/memories/" + item["id"]
    pl.call(
        "PATCH",
        path,
        {
            "expected": 1,
            "confirmed": True,
            "fact": {"text": "a" * 40 + "suite", "source": "test"},
        },
    )
    pl.call("POST", "/voice/queue", {"id": item["id"]})
    pl.call("POST", "/voice/queue", {"id": local["id"]})
    assert pl.call("POST", "/voice/next") == {"fragment": "a" * 40}
    if event == "end":
        pl.call("DELETE", "/sessions")
    elif event == "restart":
        old = pl.session
        pl.login(phone)
        assert pl.call("POST", "/voice/next") == {"fragment": None}
        pl.session = old
    elif event == "person":
        service.revoke_person("owner")
    elif event == "device":
        service.revoke_device("PL")
    elif event == "edit":
        be.call("PATCH", path, {"expected": 2, "confirmed": True, "fact": note})
    else:
        be.call("DELETE", path, {"expected": 2, "confirmed": True})
    pl.call("POST", "/voice/next", status=404)
    if event in {"edit", "forget"}:
        assert pl.call("POST", "/voice/next") == {"fragment": None}


def test_delivery_to_belgium_and_retention(lab, monkeypatch):
    _, phone, pl, be = lab
    now = datetime.now(UTC)

    class Clock:
        @staticmethod
        def now(tz):
            return now

    monkeypatch.setattr("cortexmemory.service.datetime", Clock)
    pl.login(phone)
    be.login(phone)
    for _ in range(2):
        pl.call(
            "POST",
            "/messages",
            {**message(), "recipient": "owner", "destination": "BE"},
        )
    assert phone.receive("PL") is None
    delivery = phone.receive("BE")
    assert delivery.origin == "PL"
    assert phone.acknowledged("BE", delivery.id)
    now += timedelta(days=7)
    be.login(phone)
    assert not phone.acknowledged("BE", delivery.id)
    now += timedelta(days=23)
    be.login(phone)
    assert phone.receive("BE") is None


def test_voice_expired_and_complete(lab, monkeypatch):
    _, phone, pl, _ = lab
    now = datetime.now(UTC)

    class Clock:
        @staticmethod
        def now(tz):
            return now

    monkeypatch.setattr("cortexmemory.service.datetime", Clock)
    pl.login(phone)
    item = pl.create()
    pl.call("POST", "/voice/queue", {"id": item["id"]})
    assert pl.call("POST", "/voice/next") == {"fragment": "Lait"}
    assert pl.call("POST", "/voice/next") == {"fragment": None}
    pl.call("POST", "/voice/queue", {"id": item["id"]})
    now += timedelta(minutes=5)
    pl.call("POST", "/voice/next", status=404)


def test_t14_gateway_boundary(lab):
    service, phone, pl, be = lab
    pl.login(phone)
    be.login(phone)
    assert pl.call("POST", "/memories/search") == []
    for route in ["/admin", "/services/other", "/profile/publish", "/keys", "/backup"]:
        assert pl.call("POST", route, status=404) == {"error": "unavailable"}
    service.revoke_device("PL")
    pl.call("POST", "/memories/search", status=404)
    pl.session = ""
    pl.call("POST", "/sessions", {"site": "PL"}, 404)
    assert be.call("POST", "/memories/search") == []


def test_message_permissions_are_independent(lab):
    service, phone, pl, be = lab
    service.configure(
        Policy(person="resident", homes={"PL"}, inbox=True, message_receive={"PL"})
    )
    be.start()
    be.call("POST", "/messages", message(), 404)
    service.configure(Policy(person="owner", homes={"BE"}, recording=True))
    be.login(phone)
    be.call("POST", "/messages", message(), 404)
    service.configure(
        Policy(person="owner", homes={"BE"}, recording=True, message_send={"BE"})
    )
    be.login(phone)
    key = UUID(be.call("POST", "/messages", message())["id"])
    receiver = SimulatedPhone(service, "resident")
    pl.login(receiver)
    assert receiver.receive("PL").id == key
    with pytest.raises(Unavailable):
        receiver.acknowledged("PL", key)
    service.configure(
        Policy(person="resident", homes={"PL"}, inbox=True, message_receipt={"PL"})
    )
    pl.login(receiver)
    assert receiver.acknowledged("PL", key)
    with pytest.raises(Unavailable):
        receiver.receive("PL")
