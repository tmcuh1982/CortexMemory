"""Fresh directories only, no Obsidian process, service or network."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from cortexmemory import Fact, Store, Unavailable
from cortexmemory.obsidian import Projection
from cortexmemory.pilot import Pilot, Profile
from cortexmemory.service import Device, Policy, Service, SimulatedPhone


def policy(**changes):
    return Policy(
        **{
            "person": "demo",
            "recording": True,
            "homes": {"BE", "PL"},
            "obsidian_homes": {"BE", "PL"},
            "obsidian_shared": {"BE", "PL"},
            "writable_homes": {"BE", "PL"},
            "correctable_homes": {"BE", "PL"},
            "deletable_homes": {"BE", "PL"},
            "common": True,
            "common_write": True,
            "common_correct": True,
            "common_delete": True,
            **changes,
        }
    )


def login(service, site, person="demo"):
    key = service.provision(Device(name=site, site=site, room="test"))
    phone = SimulatedPhone(service, person)
    public = service.start(site, key, site)
    phone.pair(site, service.pairing_code(public))
    return phone, service.exchange(public)


@pytest.fixture
def lab(tmp_path):
    with Store(tmp_path / "lab.db") as db:
        service = Service(db)
        service.configure(policy())
        phone, pl = login(service, "PL")
        _, be = login(service, "BE")
        phone.create(
            "PL", Fact(text="PRIVATE_CANARY", source="secret"), uuid4(), confirmed=True
        )
        yield service, pl, be


def create(service, session, text, scope="home", kind="reported"):
    return service.create(
        session,
        Fact(text=text, source="simulation", kind=kind),
        uuid4(),
        scope=scope,
        confirmed=True,
    )


def content(root):
    return "\n".join(f.read_text() for f in root.rglob("*.md"))


def test_obsidian_scopes(lab, tmp_path):
    service, pl, be = lab
    milk = create(service, pl, "Mleko")
    create(service, be, "Lait")
    shared = create(service, pl, "Café", "shared")
    create(service, pl, "Décision", "shared", "decision")
    pilot = Pilot(service, Profile(name="Demo", tone="calme", voice="v1"))
    root = tmp_path / "CortexMemory"
    with (
        Projection(service, pl, root, scope="home", pilot=pilot),
        Projection(service, be, tmp_path / "BE", scope="home"),
        Projection(service, be, tmp_path / "common", scope="shared"),
    ):
        assert {
            ".obsidian",
            "Companion",
            "Households",
            "Shared",
            "People",
            "Projects",
            "Decisions",
            "Reminders",
            "Messages",
            "Journal",
            "Archive",
            "Templates",
        } == {p.name for p in root.iterdir() if p.is_dir()}
        assert (root / "Households/Belgium").is_dir()
        note = root / f"Households/Poland/Memory-{milk.id}.md"
        assert note.stat().st_mode & 0o077 == 0
        assert 'site: "PL"' in note.read_text()
        assert 'scope: "home"' in note.read_text()
        assert "Demo" in (root / "Companion/Personality.md").read_text()
        assert "[[Households/Poland/Memory-" in (root / "Index.md").read_text()
        for folder, allowed, blocked in [
            (root, "Mleko", ["Lait", "Café"]),
            (tmp_path / "BE", "Lait", ["Mleko", "Café"]),
            (tmp_path / "common", "Café", ["Lait", "Mleko"]),
        ]:
            data = content(folder)
            assert allowed in data
            assert not any(word in data for word in [*blocked, "PRIVATE_CANARY"])
        assert (tmp_path / f"common/Shared/Memory-{shared.id}.md").exists()
        assert "Décision" in content(tmp_path / "common/Decisions")
    assert not list(root.rglob("*.md"))


@pytest.mark.parametrize(
    ("changes", "scope"),
    [
        ({"obsidian_homes": set()}, "home"),
        ({"readable_homes": set()}, "home"),
        ({"obsidian_shared": {"BE"}}, "shared"),
        ({"common_read": False}, "shared"),
        ({"recording": False}, "home"),
        ({}, "private"),
    ],
)
def test_export_denied(lab, tmp_path, changes, scope):
    service, _, _ = lab
    service.configure(policy(**changes))
    _, pl = login(service, "PL")
    with (
        pytest.raises(Unavailable),
        Projection(service, pl, tmp_path / "view", scope=scope),
    ):
        pytest.fail()
    assert not (tmp_path / "view").exists()


def test_proposal_and_forgery(lab, tmp_path):
    service, pl, _ = lab
    phone, pl = login(service, "PL")
    item = create(service, pl, "Café\n---\n![[private]]\n~~~")
    root = tmp_path / "view"
    with Projection(service, pl, root, scope="home") as view:
        note = root / f"Households/Poland/Memory-{item.id}.md"
        original = note.read_text()
        assert "\n    ![[private]]\n    ~~~" in original
        assert view.proposal(item.id) is None
        note.write_text(original.replace('"home"', '"shared"'))
        with pytest.raises(Unavailable):
            view.proposal(item.id)
        note.write_text(original.replace("Café", "Thé"))
        proposal = view.proposal(item.id)
        assert proposal.fact.text.startswith("Thé")
        with pytest.raises(Unavailable):
            phone.approve_correction(view, phone.review_correction(view, item.id))
        review = phone.review_correction(view, item.id)
        note.write_text(original.replace("Café", "Eau"))
        with pytest.raises(Unavailable):
            phone.approve_correction(view, review, confirmed=True)
        assert service.current(pl, item.id) == item
        revised = phone.approve_correction(
            view, phone.review_correction(view, item.id), confirmed=True
        )
        assert revised.version == 2 and revised.fact.source == "Obsidian"
        assert not note.exists()
        view.sync()
        assert "Eau" in note.read_text() and "Café" not in note.read_text()
        assert service.history(pl, item.id) == [revised, item]


def test_projection_forget_and_revoke(lab, tmp_path):
    service, pl, be = lab
    one = create(service, pl, "A_DELETE", "shared")
    create(service, pl, "B_KEEP", "shared")
    left, right = tmp_path / "left", tmp_path / "right"
    with (
        Projection(service, pl, left, scope="shared"),
        Projection(service, be, right, scope="shared") as view,
    ):
        service.forget(pl, one.id, 1, confirmed=True)
        for folder in (left, right):
            assert "A_DELETE" not in content(folder) and "B_KEEP" in content(folder)
            assert str(one.id) not in content(folder)
        view.sync()
        service.revoke_device("BE")
        assert not content(right) and "B_KEEP" in content(left)
        service.revoke_person("demo")
        assert not content(left)


def test_projection_filesystem(lab, tmp_path):
    service, pl, _ = lab
    item = create(service, pl, "Essai")
    safe = tmp_path / "other.md"
    safe.write_text("untouched")
    root = tmp_path / "view"
    root.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(FileExistsError), Projection(service, pl, root, scope="home"):
        pytest.fail()
    root.unlink()
    with Projection(service, pl, root, scope="home") as view:
        note = root / f"Households/Poland/Memory-{item.id}.md"
        note.unlink()
        note.symlink_to(safe)
        with pytest.raises(Unavailable):
            view.proposal(item.id)
        (root / "unmanaged.md").write_text("outside")
    assert safe.read_text() == "untouched"
    assert (root / "unmanaged.md").read_text() == "outside"


@pytest.mark.parametrize("event", ["expire", "private", "disconnect", "new", "policy"])
def test_projection_lifecycle(lab, tmp_path, event):
    service, pl, _ = lab
    create(service, pl, "Test")
    root = tmp_path / "view"
    with Projection(service, pl, root, scope="home") as view:
        if event == "expire":
            service._sessions["PL"] = replace(
                service._sessions["PL"], expires=datetime.now(UTC)
            )
        elif event == "private":
            service.set_private("PL", True)
        elif event == "disconnect":
            service.disconnect("PL")
        elif event == "new":
            service.start("PL", pl.key, "PL")
        else:
            service.configure(policy(obsidian_homes=set()))
        with pytest.raises(Unavailable):
            view.sync()
        assert not content(root)


def test_large_projection_readonly(lab, tmp_path):
    service, pl, _ = lab
    items = [create(service, pl, str(n)) for n in range(101)]
    service.configure(policy(correctable_homes=set()))
    _, pl = login(service, "PL")
    with Projection(service, pl, tmp_path / "view", scope="home") as view:
        assert len(list(view.root.rglob("Memory-*.md"))) == 101
        with pytest.raises(Unavailable):
            view.proposal(items[0].id)


def test_projection_restoration(tmp_path):
    from secrets import token_bytes

    from cortexmemory.vault import Vault

    vault = Vault(token_bytes(32), tmp_path / "recovery.db")
    archive = tmp_path / "demo.cmbackup"
    with Store(tmp_path / "live.db", vault=vault) as db:
        service = Service(db)
        service.configure(policy())
        _, pl = login(service, "PL")
        item = create(service, pl, "FORGOTTEN")
        create(service, pl, "RETAINED")
        db.backup(archive)
        with Projection(service, pl, tmp_path / "original", scope="home") as view:
            assert "FORGOTTEN" in content(view.root)
            service.forget(pl, item.id, 1, confirmed=True)
            assert "FORGOTTEN" not in content(view.root)
    vault.restore(archive, tmp_path / "new.db")
    with Store(tmp_path / "new.db", vault=vault) as db:
        service = Service(db)
        service.configure(policy())
        _, pl = login(service, "PL")
        with Projection(service, pl, tmp_path / "new", scope="home") as view:
            data = content(view.root)
            assert (
                "RETAINED" in data
                and "FORGOTTEN" not in data
                and str(item.id) not in data
            )


def test_stale_proposal(lab, tmp_path):
    service, pl, be = lab
    phone, be = login(service, "BE")
    item = create(service, pl, "Avant", "shared")
    with Projection(service, be, tmp_path / "view", scope="shared") as view:
        note = view.root / f"Shared/Memory-{item.id}.md"
        note.write_text(note.read_text().replace("Avant", "Proposition"))
        draft = phone.review_correction(view, item.id)
        service.correct(
            pl, item.id, 1, Fact(text="Concurrent", source="test"), confirmed=True
        )
        assert not note.exists()
        with pytest.raises(Unavailable):
            phone.approve_correction(view, draft, confirmed=True)
        view.sync()
        assert "Concurrent" in note.read_text()


def test_expiry_without_requests(lab, tmp_path, monkeypatch):
    from cortexmemory import obsidian

    service, pl, _ = lab
    create(service, pl, "Test")
    callbacks = []

    class Clock:
        def __init__(self, delay, expire):
            assert 0 < delay <= 300
            callbacks.append(expire)

        def start(self):
            pass

        def cancel(self):
            pass

    monkeypatch.setattr(obsidian, "Timer", Clock)
    with Projection(service, pl, tmp_path / "view", scope="home") as view:
        assert content(view.root)
        callbacks[0]()
        assert not content(view.root)
        with pytest.raises(Unavailable):
            view.sync()


def test_regenerate_missing_without_mixing_scopes(lab, tmp_path):
    service, pl, _ = lab
    item = create(service, pl, "Test")
    with Projection(service, pl, tmp_path / "view", scope="home") as view:
        note = view.root / f"Households/Poland/Memory-{item.id}.md"
        note.unlink()
        view.sync()
        assert "Test" in note.read_text()
        with (
            pytest.raises(Unavailable),
            Projection(service, pl, view.root / "other", scope="shared"),
        ):
            pytest.fail()


def test_other_author(lab, tmp_path):
    service, pl, _ = lab
    item = create(service, pl, "Test", "shared")
    service.configure(policy(person="resident"))
    _, resident = login(service, "BE", "resident")
    with Projection(service, resident, tmp_path / "view", scope="shared") as view:
        assert "Test" in content(view.root)
        with pytest.raises(Unavailable):
            view.proposal(item.id)


def test_reading_view_uses_trusted_titles(lab, tmp_path):
    service, pl, be = lab
    item = create(service, pl, "unsafe|]] [[other]]", kind="decision")
    create(service, be, "Foreign")
    root = tmp_path / "view"
    with Projection(service, pl, root, scope="home") as view:
        settings = root / ".obsidian/app.json"
        assert json.loads(settings.read_text()) == {
            "showInlineTitle": False,
            "propertiesInDocument": "hidden",
            "defaultViewMode": "preview",
        }
        index = (root / "Index.md").read_text()
        title = f"Decision · Poland · {item.captured:%Y-%m-%d %H:%M:%S} UTC"
        assert f"[[Decisions/Memory-{item.id}|{title}]]" in index
        assert "[[Companion/Personality|Personality]]" in index
        assert "unsafe" not in index and "Belgium" not in index
        note = root / f"Decisions/Memory-{item.id}.md"
        raw = note.read_text()
        assert f"# {title}\n" in raw
        note.write_text(raw.replace(title, "Forged"))
        with pytest.raises(Unavailable):
            view.proposal(item.id)
        settings.write_text("{}")
    assert settings.read_text() == "{}"


def edit(view, item, text):
    note = next(view.root.rglob(f"Memory-{item.id}.md"))
    note.write_text(note.read_text().replace(item.fact.text, text))
    return note


@pytest.mark.parametrize(
    "site,scope", [("BE", "home"), ("PL", "home"), ("BE", "shared")]
)
def test_phone_correction(lab, tmp_path, site, scope):
    service, _, _ = lab
    phone, session = login(service, site)
    item = create(service, session, "Original", scope)
    with Projection(service, session, tmp_path / "view", scope=scope) as view:
        note = edit(view, item, "Revised")
        with pytest.raises(Unavailable):
            SimulatedPhone(service, "demo").review_correction(view, item.id)
        review = phone.review_correction(view, item.id)
        assert review.original == item and review.proposal.fact.text == "Revised"
        assert "Revised" not in repr(review) and "Original" not in repr(review)
        assert service.current(session, item.id) == item
        phone.reject_correction(view, review)
        assert (
            "Revised" not in note.read_text()
            and service.current(session, item.id) == item
        )
        edit(view, item, "Revised")
        with pytest.raises(Unavailable):
            phone.approve_correction(view, review, confirmed=True)
        fresh = phone.review_correction(view, item.id)
        updated = phone.approve_correction(view, fresh, confirmed=True)
        assert updated.version == 2 and updated.fact.text == "Revised"
        assert updated.site == site and updated.scope == scope
        assert updated.fact.source == "Obsidian"
        with pytest.raises(Unavailable):
            phone.approve_correction(view, fresh, confirmed=True)
        view.sync()
        assert "Revised" in note.read_text()


@pytest.mark.parametrize("revoked", ["BE", "PL", "person"])
def test_three_vaults_revoked_during_review(lab, tmp_path, revoked):
    from contextlib import ExitStack

    service, _, _ = lab
    be_phone, be = login(service, "BE")
    pl_phone, pl = login(service, "PL")
    with ExitStack() as stack:
        pending = []
        for name, phone, session, scope in [
            ("Belgium", be_phone, be, "home"),
            ("Poland", pl_phone, pl, "home"),
            ("Shared", be_phone, be, "shared"),
        ]:
            item = create(service, session, name + " original", scope)
            view = stack.enter_context(
                Projection(service, session, tmp_path / name, scope=scope)
            )
            edit(view, item, name + " proposed")
            pending.append((phone, view, item, phone.review_correction(view, item.id)))
        if revoked == "person":
            service.revoke_person("demo")
        else:
            service.revoke_device(revoked)
        for phone, view, item, review in pending:
            if revoked in ("person", view.device):
                assert not list(view.root.rglob("*.md"))
                with pytest.raises(Unavailable):
                    phone.approve_correction(view, review, confirmed=True)
                with pytest.raises(Unavailable):
                    phone.review_correction(view, item.id)
                with pytest.raises(Unavailable):
                    phone.reject_correction(view, review)
            else:
                assert "proposed" in content(view.root)
                assert (
                    phone.approve_correction(view, review, confirmed=True).version == 2
                )
    service.configure(policy())
    for _, view, item, _ in pending:
        _, session = login(service, view.device)
        assert service.current(session, item.id).version == (
            1 if revoked in ("person", view.device) else 2
        )


def test_review_expiry_and_binding(lab, tmp_path, monkeypatch):
    from cortexmemory import obsidian

    service, _, _ = lab
    phone, session = login(service, "PL")
    item = create(service, session, "Original")
    with (
        Projection(service, session, tmp_path / "one", scope="home") as view,
        Projection(service, session, tmp_path / "two", scope="home") as other,
    ):
        for vault in (view, other):
            edit(vault, item, "Change")
        review = phone.review_correction(view, item.id)
        phone.review_correction(other, item.id)
        with pytest.raises(Unavailable):
            phone.approve_correction(other, review, confirmed=True)
        with pytest.raises(Unavailable):
            phone.reject_correction(
                view, review.model_copy(update={"nonce": "different"})
            )
        review = phone.review_correction(view, item.id)

        class Clock:
            @staticmethod
            def now(tz):
                return review.expires

        monkeypatch.setattr(obsidian, "datetime", Clock)
        with pytest.raises(Unavailable):
            phone.approve_correction(view, review, confirmed=True)
        assert service.current(session, item.id) == item


@pytest.mark.parametrize("scope", ["home", "shared"])
def test_withdraw_correction_only(lab, tmp_path, scope):
    service, _, _ = lab
    phone, session = login(service, "BE")
    item = create(service, session, "Original", scope)
    with Projection(service, session, tmp_path / "before", scope=scope) as view:
        edit(view, item, "Change")
        review = phone.review_correction(view, item.id)
        service.configure(
            policy(correctable_homes={"PL"})
            if scope == "home"
            else policy(common_correct=False)
        )
        assert not content(view.root)
        with pytest.raises(Unavailable):
            phone.approve_correction(view, review, confirmed=True)
    paired, session = login(service, "BE")
    with Projection(service, session, tmp_path / "after", scope=scope) as readonly:
        assert "Original" in content(readonly.root)
        edit(readonly, item, "Change")
        with pytest.raises(Unavailable):
            paired.review_correction(readonly, item.id)
        assert service.current(session, item.id) == item
