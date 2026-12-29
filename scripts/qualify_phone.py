"""One physical iPhone, synthetic data only. Run with uv run --extra phone."""

import argparse
import io
import ipaddress
import json
import os
import secrets
import select
import socket
import ssl
import subprocess
import tempfile
import time
import webbrowser
from contextlib import ExitStack
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from uuid import uuid4

import qrcode
from qrcode.image.svg import SvgPathImage
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from cortexmemory import Fact, Store, Unavailable
from cortexmemory.keychain import mac_vault
from cortexmemory.obsidian import Projection
from cortexmemory.personal import Passkey
from cortexmemory.service import (
    Device,
    PersonalProfile,
    Policy,
    Service,
    SimulatedPhone,
)

PORT = 9443


def require(condition):
    if not condition:
        raise Unavailable


def ts(*args):
    return json.loads(
        subprocess.check_output(
            ["tailscale", *args], stderr=subprocess.DEVNULL, timeout=4
        )
    )


def allowed(ip, peer):
    if ip not in peer["TailscaleIPs"]:
        return False
    node = ts("whois", "--json", ip)["Node"]
    return bool(peer["ID"]) and node["StableID"] == peer["ID"]


class Trial:
    def __init__(self, host, stack, root, extended=False):
        self.steps = (
            [
                ("Poland", "home", "Kupić kawę.", "Kupić kawę i mleko.", "reject"),
                ("Shared", "shared", "Soirée jeux.", "Soirée jeux samedi.", "approve"),
                (
                    "Shared",
                    "shared",
                    "Repas dimanche.",
                    "Repas dimanche à midi.",
                    "revoke",
                ),
            ]
            if extended
            else [
                (
                    "Belgium",
                    "home",
                    "Prévoir du café.",
                    "Prévoir du café et du lait.",
                    "choice",
                )
            ]
        )
        self.index = 0
        self.revoke_at = None
        site = "PL" if extended else "BE"
        self.device = "demo" + site
        self.host = host
        self.origin = f"https://{host}:{PORT}"
        self.stack = stack
        self.root = root
        self.service = Service(stack.enter_context(Store(root / "test.sqlite")))
        self.service.configure(
            Policy(
                person="demo",
                homes={site},
                recording=True,
                writable_homes={site},
                correctable_homes={site},
                obsidian_homes={site},
                common=extended,
                common_write=extended,
                common_correct=extended,
                obsidian_shared={site} if extended else set(),
            )
        )
        key = self.service.provision(Device(name=self.device, site=site, room="test"))
        self.public = self.service.start(self.device, key, site)
        self.phone = SimulatedPhone(self.service, "demo")
        self.secret = secrets.token_urlsafe(32)
        self.stage = "start"
        self.end = time.monotonic() + 295
        self.deadline = self.end

    def challenge(self, stage, options):
        self.stage = stage
        self.expected = options.challenge
        self.deadline = min(self.end, time.monotonic() + 60)
        return {"options": json.loads(options_to_json(options))}

    def assertion(self):
        return generate_authentication_options(
            rp_id=self.host,
            allow_credentials=[
                PublicKeyCredentialDescriptor(id=self.credential.credential_id)
            ],
            user_verification=UserVerificationRequirement.REQUIRED,
            timeout=60000,
        )

    def act(self, action, auth, data):
        require(
            self.stage != "done"
            and action == self.stage
            and time.monotonic() < self.deadline
            and secrets.compare_digest(auth, "Bearer " + self.secret)
        )
        self.stage = "done"
        if action == "start":
            self.code = self.service.pairing_code(self.public)
            self.secret = secrets.token_urlsafe(32)
            options = generate_registration_options(
                rp_id=self.host,
                rp_name="CortexMemory test",
                user_name="demo-" + secrets.token_hex(3),
                user_id=secrets.token_bytes(32),
                timeout=60000,
                authenticator_selection=AuthenticatorSelectionCriteria(
                    authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
            )
            return dict(self.challenge("register", options), token=self.secret)
        params = {
            "credential": data,
            "expected_challenge": self.expected,
            "expected_rp_id": self.host,
            "expected_origin": self.origin,
            "require_user_verification": True,
        }
        if action == "register":
            self.credential = verify_registration_response(**params)
            self.phone.pair(self.device, self.code)
            self.session = self.service.exchange(self.public)
            self.counter = self.credential.sign_count
            return self.challenge("read", self.assertion())
        result = verify_authentication_response(
            **params,
            credential_public_key=self.credential.credential_public_key,
            credential_current_sign_count=self.counter,
        )
        require(
            result.credential_id == self.credential.credential_id
            and time.monotonic() < self.deadline
        )
        self.counter = result.new_sign_count
        title, scope, before, after, goal = self.steps[self.index]
        if action == "read":
            item = self.service.create(
                self.session,
                Fact(text=before, source="demo"),
                uuid4(),
                scope=scope,
                confirmed=True,
            )
            self.view = self.stack.enter_context(
                Projection(
                    self.service,
                    self.session,
                    self.root / f"{title}-{self.index}",
                    scope=scope,
                )
            )
            note = next(self.view.root.rglob(f"Memory-{item.id}.md"))
            note.write_text(note.read_text().replace(before, after))
            self.review = self.phone.review_correction(self.view, item.id)
            require(self.review is not None)
            self.choices = {name: self.assertion() for name in ("approve", "reject")}
            self.stage = "decide"
            self.deadline = min(self.end, time.monotonic() + 59)
            return {
                "title": title,
                "goal": goal,
                "before": item.fact.text,
                "after": self.review.proposal.fact.text,
                "choices": {
                    k: json.loads(options_to_json(v)) for k, v in self.choices.items()
                },
                "seconds": int(self.deadline - time.monotonic()),
            }
        require(goal != "revoke")
        if action == "approve":
            self.phone.approve_correction(self.view, self.review, confirmed=True)
        else:
            require(action == "reject")
            self.phone.reject_correction(self.view, self.review)
        current = self.service.current(self.session, self.review.original.id)
        expected = (2, after) if action == "approve" else (1, before)
        require((current.version, current.fact.text) == expected)
        print(title, action, "SQLite OK", flush=True)
        self.view.close()
        require(not list(self.view.root.rglob("*.md")))
        self.review = None
        if self.index + 1 < len(self.steps):
            self.index += 1
            return {"decision": action, **self.challenge("read", self.assertion())}
        self.service.revoke_device(self.device)
        return {"decision": action}

    def tick(self):
        if (
            self.stage != "decide"
            or self.revoke_at is None
            or time.monotonic() < self.revoke_at
        ):
            return
        self.stage = "done"
        self.service.revoke_device(self.device)
        require(not list(self.root.rglob("*.md")))
        for operation in (self.phone.approve_correction, self.phone.reject_correction):
            try:
                if operation == self.phone.approve_correction:
                    operation(self.view, self.review, confirmed=True)
                else:
                    operation(self.view, self.review)
            except Unavailable:
                continue
            raise RuntimeError("Late decision accepted")
        self.review = None
        self.choices = {}
        self.stage = "revoked"
        print("Shared revoked, purge OK, both late decisions blocked", flush=True)

    def dispatch(self, action, auth, data):
        require(
            secrets.compare_digest(auth, "Bearer " + self.secret)
            and time.monotonic() < self.deadline
        )
        self.tick()
        if action == "status":
            if self.stage == "revoked":
                return {"revoked": True}
            require(self.stage == "decide")
            self.phone._check_view(self.view)
            self.view._access()
            if self.steps[self.index][-1] == "revoke" and self.revoke_at is None:
                self.revoke_at = time.monotonic() + 6
            return {"revoked": False}
        if action == "cleared":
            require(self.stage == "revoked")
            self.stage = "done"
            return {}
        require(action in ("start", "register", "read", "approve", "reject"))
        if self.stage == "decide":
            require(self.steps[self.index][-1] != "revoke")
        if (
            self.stage == "decide"
            and action in self.choices
            and secrets.compare_digest(auth, "Bearer " + self.secret)
        ):
            self.expected = self.choices[action].challenge
            self.stage = action
        return self.act(action, auth, data)


class Journey:
    """One trusted operator, one fictional account, one active credential."""

    person = "traveller"
    stops = ("Pologne", "Allemagne", "Belgique", "Retour en Pologne")

    def __init__(self, host, stack, peer, boot, mode):
        self.host = host
        self.origin = f"https://{host}:{PORT}"
        self.peer_hash = sha256(peer.encode()).hexdigest()
        self.boot = boot
        self.scope = stack.enter_context(ExitStack())
        self.restart()
        self.mode = mode
        self.secret = secrets.token_urlsafe(32)
        self.stage = "start"
        self.deadline = self.end = time.monotonic() + 295
        self.index = 0
        ids = self.service.registration_ids(self.person)
        if mode == "enroll":
            require(not ids)
        else:
            require(len(ids) == 1)
            self.key = ids[0]
            self.record = self.service.passkey(self.person, self.key)
            require(
                self.record.origin == self.origin
                and self.record.peer_hash == self.peer_hash
            )

    def restart(self):
        self.scope.close()
        self.service = Service(self.scope.enter_context(self.boot()))
        self.service.configure(
            Policy(
                person=self.person,
                recording=True,
                homes={"PL", "BE"},
                writable_homes={"PL", "BE"},
                common=True,
                common_write=True,
            )
        )

    def tick(self):
        pass

    challenge = Trial.challenge

    def assertion(self):
        return generate_authentication_options(
            rp_id=self.host,
            allow_credentials=[
                PublicKeyCredentialDescriptor(
                    id=bytes.fromhex(self.record.credential_id)
                )
            ],
            user_verification=UserVerificationRequirement.REQUIRED,
            timeout=60000,
        )

    def request(self, label):
        return dict(self.challenge("read", self.assertion()), journey=label)

    def dispatch(self, action, auth, data):
        require(
            self.stage != "done"
            and action == self.stage
            and time.monotonic() < self.deadline
            and secrets.compare_digest(auth, "Bearer " + self.secret)
        )
        self.stage = "done"
        if action == "start":
            self.secret = secrets.token_urlsafe(32)
            if self.mode == "corrections":
                return dict(self.next_read(), token=self.secret)
            if self.mode == "enroll":
                self.handle = secrets.token_bytes(32)
                opts = generate_registration_options(
                    rp_id=self.host,
                    rp_name="CortexMemory",
                    user_name="traveller-" + secrets.token_hex(4),
                    user_id=self.handle,
                    timeout=60000,
                    authenticator_selection=AuthenticatorSelectionCriteria(
                        authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                        resident_key=ResidentKeyRequirement.REQUIRED,
                        user_verification=UserVerificationRequirement.REQUIRED,
                    ),
                )
                return dict(
                    self.challenge("register", opts),
                    token=self.secret,
                    journey="Créer une clé durable pour le profil fictif Traveller",
                )
            return dict(
                self.request("Pologne · Initialiser ou consulter le profil fictif"),
                token=self.secret,
            )
        params = {
            "credential": data,
            "expected_challenge": self.expected,
            "expected_rp_id": self.host,
            "expected_origin": self.origin,
            "require_user_verification": True,
        }
        if action == "register":
            result = verify_registration_response(**params)
            require(time.monotonic() < self.deadline)
            self.record = Passkey(
                person=self.person,
                origin=self.origin,
                peer_hash=self.peer_hash,
                credential_id=result.credential_id.hex(),
                public_key=result.credential_public_key.hex(),
                counter=result.sign_count,
                handle=self.handle.hex(),
            )
            return self.request("Confirmer l’inscription permanente")
        result = verify_authentication_response(
            **params,
            credential_public_key=bytes.fromhex(self.record.public_key),
            credential_current_sign_count=self.record.counter,
        )
        handle = data["response"].get("userHandle")
        require(
            result.credential_id.hex() == self.record.credential_id
            and (
                handle is None or base64url_to_bytes(handle).hex() == self.record.handle
            )
            and time.monotonic() < self.deadline
        )
        counter = result.new_sign_count
        if self.mode == "enroll":
            self.record = self.record.model_copy(update={"counter": counter})
            self.key = self.service.enroll_passkey(self.record, confirmed=True)
            self.restart()
            require(self.service.passkey(self.person, self.key) == self.record)
            print("Inscription durable relue", flush=True)
            self.mode = "travel"
            return self.request("Pologne · Initialiser ou consulter le profil fictif")
        if self.mode == "revoke" and self.index == 5:
            denied(self.service._accept_assertion, self.key, self.record, counter)
            require(not self.service.registration_ids(self.person))
            print(
                "Signature valide refusée après révocation et redémarrage", flush=True
            )
            return {"journey": "Clé révoquée. Accès refusé après redémarrage."}
        phone = self.service._accept_assertion(self.key, self.record, counter)
        self.record = self.service.passkey(self.person, self.key)
        if self.mode == "corrections":
            return self.correction(action)
        if self.mode == "revoke" and self.index == 4:
            self.service.revoke_phone(phone)
            denied(self.service.search, self.session)
            self.restart()
            denied(self.service.passkey, self.person, self.key)
            self.index += 1
            return self.request("Tester le refus de la clé révoquée")
        self.visit(phone)
        print(self.stops[self.index], "OK", flush=True)
        self.index += 1
        if self.index == 4:
            if self.mode == "revoke":
                return self.request("Révoquer définitivement cette clé de test")
            return {"journey": "Voyage réussi. Clé permanente active."}
        self.restart()
        denied(self.service.search, self.session)
        return self.request(self.stops[self.index])

    def visit(self, phone):
        service = self.service
        profile = phone.profile(service.authorize_personal(phone, self.person))
        if self.index == 0:
            if profile.version == 0:
                change = PersonalProfile(language="pl", preferred_name="Demo Traveller")
                profile = phone.update_profile(
                    service.authorize_personal(phone, self.person, change),
                    confirmed=True,
                )
            self.profile = profile
        require(profile == self.profile)
        if self.index == 1:
            denied(
                phone.personal_memory,
                service.authorize_personal(phone, self.person, self.polish.id),
            )
            return
        site = "BE" if self.index == 2 else "PL"
        key = service.provision(Device(name=site, site=site, room="test"))
        public = service.start(site, key, site)
        phone.pair(site, service.pairing_code(public))
        self.session = service.exchange(public)
        require(service.session_binding(self.session).person == self.person)

        def create(text, scope="home"):
            return service.create(
                self.session,
                Fact(text=text, source="demo"),
                uuid4(),
                scope=scope,
                confirmed=True,
            )

        if self.index == 0:
            self.polish = create("Garage PL")
            self.shared = create("Soirée jeux", "shared")
        elif self.index == 2:
            denied(service.current, self.session, self.polish.id)
            self.belgian = create("Garage BE")
        else:
            denied(service.current, self.session, self.belgian.id)
            require(service.current(self.session, self.polish.id) == self.polish)
        require(service.current(self.session, self.shared.id) == self.shared)


COOKIE = "__Host-CortexMemory"
COOKIE_FLAGS = "; Path=/; Secure; HttpOnly; SameSite=Strict"


def cookie_header(value):
    return COOKIE + "=" + (value or "; Max-Age=0") + COOKIE_FLAGS


def check_origin(headers, origin):
    require(
        headers.get_all("Host") == [origin.split("//")[1]]
        and headers.get_all("Origin") == [origin]
        and headers.get_all("Content-Type") == ["application/json"]
        and len(headers.get_all("Authorization", [])) == 1
        and headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
        and "Transfer-Encoding" not in headers
    )


def session_limits(duration, idle):
    if not (
        type(duration) is int and type(idle) is int and 10 <= idle <= duration <= 295
    ):
        raise ValueError(
            "Durées en secondes attendues entre 10 et 295, inactivité au plus égale à la durée totale."
        )


class Corrections(Journey):
    """Authenticate against the Mac vault, keep all exercise data disposable."""

    steps = (
        ("Belgium", "BE", "home", "Prévoir du café.", "Prévoir du café et du lait."),
        ("Poland", "PL", "home", "Kupić chleb.", "Kupić chleb i masło."),
        ("Shared", "PL", "shared", "Soirée jeux.", "Soirée jeux samedi."),
    )

    def __init__(self, host, stack, peer, boot, root, *, duration=295, idle=90):
        session_limits(duration, idle)
        self.duration = duration
        self.idle = idle
        super().__init__(host, stack, peer, boot, "corrections")
        self.root = root
        self.stack = stack
        self.reset_demo("corrections.sqlite")

    def reset_demo(self, name):
        self.index = 0
        self.demo = Service(self.stack.enter_context(Store(self.root / name)))
        self.views = {}
        self.sessions = {}
        self.items = {}
        self.results = []
        self.cookie = None
        self.demo.configure(
            Policy(
                person=self.person,
                recording=True,
                homes={"BE", "PL"},
                writable_homes={"BE", "PL"},
                correctable_homes={"BE", "PL"},
                obsidian_homes={"BE", "PL"},
                common=True,
                common_write=True,
                common_correct=True,
                obsidian_shared={"PL"},
            )
        )
        self.phone = SimulatedPhone(self.demo, self.person)

    test_reload = False

    def label(self):
        title = self.steps[self.index // 2][0]
        return f"{title} · Lire la proposition {self.index + 1}/6"

    def next_read(self):
        label = self.label()
        if not self.cookie:
            return dict(self.request(label), corrections=True)
        self.stage = "next"
        self.deadline = min(self.end, time.monotonic() + self.idle)
        return self.next_page(label)

    def next_page(self, label):
        return {
            "journey": label,
            "corrections": True,
            "session": True,
            "seconds": int(self.deadline - time.monotonic()),
        }

    def logout(self):
        self.cookie = None
        self.stage = "done"
        for view in self.views.values():
            view.close()
        for device in self.sessions:
            self.demo.revoke_device(device)
        self.choices = {}
        self.review = None

    def dispatch(self, action, auth, data, cookies=()):
        require(
            self.stage != "done"
            and time.monotonic() < self.deadline
            and secrets.compare_digest(auth, "Bearer " + self.secret)
        )
        if self.cookie:
            values = [
                value
                for line in cookies
                for part in line.split(";")
                for name, _, value in [part.strip().partition("=")]
                if name == COOKIE
            ]
            require(len(values) == 1 and secrets.compare_digest(values[0], self.cookie))
            if action == "logout":
                self.logout()
                return {"journey": "Session fermée. Clé permanente conservée."}
            if self.stage == "next":
                require(action in ("read", "resume") and data == {})
            try:
                require(self.service.passkey(self.person, self.key) == self.record)
                if action == "resume":
                    require(data == {})
                    return self.resume()
                if self.stage == "next":
                    self.stage = "done"
                    print("Lecture par session", flush=True)
                    return self.correction("read")
                require(self.stage == "decide")
                self.phone._check_view(self.view)
                self.view._access()
                if action == "status":
                    return {"revoked": False}
                require(action in self.choices)
                self.expected = self.choices[action].challenge
                self.stage = action
                result = super().dispatch(action, auth, data)
                if self.test_reload and self.index == 1:
                    result["reload"] = True
                if self.stage == "done":
                    self.logout()
                return result
            except Exception:
                self.logout()
                raise
        response = super().dispatch(action, auth, data)
        if action == "read":
            self.cookie = secrets.token_urlsafe(32)
            if self.test_reload:
                response["reload"] = True
            print("Session ouverte par WebAuthn", flush=True)
        return response

    def resume(self):
        for view in self.views.values():
            self.phone._check_view(view)
            view._access()
        if self.stage == "next":
            page = self.next_page(self.label())
        else:
            require(self.stage == "decide")
            item = self.review.original
            require(
                self.demo.current(self.session, item.id) == item
                and self.view.proposal(item.id) == self.review.proposal
            )
            page = self.review_page()
        require(time.monotonic() < self.deadline)
        self.secret = secrets.token_urlsafe(32)
        print("Reprise", self.stage, self.index + 1, flush=True)
        return dict(page, token=self.secret, resumed=True)

    def review_page(self):
        self.choices = {name: self.assertion() for name in ("approve", "reject")}
        self.stage = "decide"
        return {
            "session": True,
            "title": f"{self.steps[self.index // 2][0]} · {self.index + 1}/6",
            "before": self.review.original.fact.text,
            "after": self.review.proposal.fact.text,
            "goal": "reject" if self.index % 2 else "approve",
            "choices": {
                k: json.loads(options_to_json(v)) for k, v in self.choices.items()
            },
            "seconds": int(self.deadline - time.monotonic()),
        }

    def check_views(self):
        for title, view in self.views.items():
            view.sync()
            files = {p.name for p in view.root.rglob("Memory-*.md")}
            require(
                files
                == {
                    f"Memory-{key}.md"
                    for key, owner in self.items.items()
                    if title == owner
                }
            )
            for key, owner in self.items.items():
                if title != owner:
                    require(str(key) not in (view.root / "Index.md").read_text())

    def correction(self, action):
        title, site, scope, before, after = self.steps[self.index // 2]
        if action == "read":
            if site not in self.sessions:
                key = self.demo.provision(Device(name=site, site=site, room="test"))
                public = self.demo.start(site, key, site)
                self.phone.pair(site, self.demo.pairing_code(public))
                self.sessions[site] = self.demo.exchange(public)
            self.session = self.sessions[site]
            if title not in self.views:
                self.views[title] = self.stack.enter_context(
                    Projection(self.demo, self.session, self.root / title, scope=scope)
                )
            self.view = self.views[title]
            if self.index % 2:
                before, after = {
                    "Belgium": ("Arroser mardi.", "Arroser jeudi."),
                    "Poland": ("Spacer rano.", "Spacer wieczorem."),
                    "Shared": ("Repas dimanche.", "Repas lundi."),
                }[title]
            item = self.demo.create(
                self.session,
                Fact(text=before, source="demo"),
                uuid4(),
                scope=scope,
                confirmed=True,
            )
            self.items[item.id] = title
            for other, session in self.sessions.items():
                if other != site and scope == "home":
                    denied(self.demo.current, session, item.id)
                if scope == "shared":
                    require(self.demo.current(session, item.id) == item)
            if site == "PL":
                for key, owner in self.items.items():
                    if owner == "Belgium":
                        denied(self.demo.current, self.session, key)
            self.check_views()
            self.note = next(self.view.root.rglob(f"Memory-{item.id}.md"))
            self.note.write_text(self.note.read_text().replace(before, after))
            self.review = self.phone.review_correction(self.view, item.id)
            require(self.review and self.review.proposal.fact.text == after)
            now = time.monotonic()
            if not self.cookie:
                self.end = min(self.end, now + self.duration)
            self.deadline = min(self.end, now + self.idle, now + 59)
            return self.review_page()
        require(action in ("approve", "reject"))
        if action == "approve":
            self.phone.approve_correction(self.view, self.review, confirmed=True)
            expected = 2, self.review.proposal.fact.text
        else:
            self.phone.reject_correction(self.view, self.review)
            expected = 1, self.review.original.fact.text
        item = self.demo.current(self.session, self.review.original.id)
        self.check_views()
        require(
            (item.version, item.fact.text) == expected
            and self.note.read_text().endswith(item.fact.text + "\n")
            and self.view.proposal(item.id) is None
        )
        print(title, action, "SQLite et Markdown OK", flush=True)
        self.results.append(action)
        self.review = None
        self.choices = {}
        self.index += 1
        if self.index < 6:
            return dict(self.next_read(), decision=action)
        for view in self.views.values():
            view.close()
        require(
            not list(self.root.rglob("*.md"))
            and self.service.passkey(self.person, self.key) == self.record
        )
        complete = all(
            set(self.results[i : i + 2]) == {"approve", "reject"}
            for i in range(0, 6, 2)
        )
        print(
            "Six décisions, séparation et purge OK"
            if complete
            else "Couverture incomplète",
            flush=True,
        )
        return {
            "journey": (
                "Trois coffres vérifiés."
                if complete
                else "Décisions enregistrées, couverture incomplète."
            )
            + " Clé permanente conservée."
        }


class Expiry(Corrections):
    """Two controlled expirations, followed by the normal six decisions."""

    def __init__(self, host, stack, peer, boot, root):
        super().__init__(host, stack, peer, boot, root, duration=90, idle=10)
        self.workspace = self.root
        self.window = self.end
        self.phase = 0

    def tick(self):
        if self.phase >= 2 or not self.cookie or time.monotonic() < self.deadline:
            return
        absolute = self.deadline == self.end
        valid = (self.phase == 0 and not absolute and self.stage == "decide") or (
            self.phase == 1 and absolute and self.stage == "next" and self.index == 1
        )
        self.expired_cookie = self.cookie
        self.logout()
        if not valid or time.monotonic() >= self.window:
            return
        require(not list(self.root.rglob("*.md")))
        self.stage = "expired"
        self.deadline = min(self.window, time.monotonic() + 30)
        print(
            "Expiration", "totale" if absolute else "inactivité", "purge OK", flush=True
        )

    def dispatch(self, action, auth, data, cookies=()):
        self.tick()
        if self.stage in ("expired", "blocked"):
            require(
                time.monotonic() < self.deadline
                and data == {}
                and secrets.compare_digest(auth, "Bearer " + self.secret)
            )
            if self.stage == "expired":
                require(
                    action == "resume"
                    and any(
                        secrets.compare_digest(
                            part.strip(), COOKIE + "=" + self.expired_cookie
                        )
                        for line in cookies
                        for part in line.split(";")
                    )
                )
                denied(super().dispatch, action, auth, data, cookies)
                self.stage = "blocked"
                print("Reprise expirée refusée", flush=True)
                raise Unavailable
            require(
                action == "reauth"
                and self.service.passkey(self.person, self.key) == self.record
            )
            self.phase += 1
            self.root = self.workspace / f"round-{self.phase}"
            self.root.mkdir(mode=0o700)
            self.reset_demo("corrections.sqlite")
            self.end = self.window
            self.duration, self.idle = (25, 25) if self.phase == 1 else (295, 90)
            self.secret = secrets.token_urlsafe(32)
            self.expired_cookie = None
            return dict(
                self.request("Session expirée · Se réauthentifier"),
                token=self.secret,
                corrections=True,
            )
        page = super().dispatch(action, auth, data, cookies)
        if (
            self.phase == 0
            and action == "read"
            or self.phase == 1
            and action in ("approve", "reject")
        ):
            require(self.window - self.deadline > 3)
            return {
                "wait": self.phase + 1,
                "milliseconds": int((self.deadline - time.monotonic()) * 1000),
            }
        return page


def denied(operation, *args):
    try:
        operation(*args)
    except Unavailable:
        return
    raise RuntimeError("Unexpected access")


def mac_store(*, migrate=False):
    folder = Path.home() / "Library/Application Support/CortexMemory/PhoneTrial"
    create = not folder.exists() or not any(folder.iterdir())
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(
        not folder.is_symlink()
        and folder.stat().st_uid == os.getuid()
        and not folder.stat().st_mode & 0o077
    )
    journal = folder / "journal.sqlite"
    path = folder / "trial-v2.sqlite"
    legacy = folder / "trial.sqlite"
    if migrate:
        require(
            not create and journal.is_file() and legacy.is_file() and not path.exists()
        )
    else:
        require(create or (journal.is_file() and path.is_file()))
    vault = mac_vault("PhoneTrialV1", journal, create=create)
    if migrate:
        vault.migrate_memories(legacy, path)
    return Store(path, vault=vault)


def handler(trial):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, mime="application/json", nonce=""):
            self.send_response(status)
            if getattr(self, "session_header", None):
                self.send_header("Set-Cookie", self.session_header)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if (
                self.path != "/"
                or self.headers.get("Host") != trial.origin.split("//")[1]
            ):
                return self.reply(403, b"{}")
            nonce = secrets.token_urlsafe(24)
            self.reply(
                200,
                Path(__file__)
                .with_name("qualify_phone.html")
                .read_bytes()
                .replace(b"NONCE", nonce.encode()),
                "text/html",
                nonce,
            )
            print("Page HTTPS demandée", flush=True)

        def do_POST(self):
            try:
                check_origin(self.headers, trial.origin)
                size = int(self.headers["Content-Length"])
                require(0 < size <= 32768)
                action = self.path[1:]
                args = (
                    action,
                    self.headers["Authorization"],
                    json.loads(self.rfile.read(size)),
                )
                if isinstance(trial, Corrections):
                    previous = trial.cookie
                    try:
                        response = trial.dispatch(
                            *args, cookies=self.headers.get_all("Cookie", [])
                        )
                    finally:
                        if previous != trial.cookie or action == "reauth":
                            self.session_header = cookie_header(trial.cookie)
                else:
                    response = trial.dispatch(*args)
            except Exception as exc:  # noqa: BLE001 - Ne jamais exposer les détails au client.
                print("Refus", type(exc).__name__, flush=True)
                return self.reply(403, b"{}")
            print("OK", action, flush=True)
            self.reply(200, json.dumps(response).encode())

    return Handler


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--passkey", choices=["enroll", "travel", "revoke", "corrections"]
    )
    group.add_argument("--extended", action="store_true")
    group.add_argument("--migrate-memories", action="store_true")
    parser.add_argument("--session-seconds", type=int)
    parser.add_argument("--idle-seconds", type=int)
    parser.add_argument("--test-reload", action="store_true")
    parser.add_argument("--test-expiry", action="store_true")
    args = parser.parse_args()
    if args.test_expiry and (
        args.passkey != "corrections"
        or args.test_reload
        or args.session_seconds is not None
        or args.idle_seconds is not None
    ):
        parser.error("--test-expiry exige --passkey corrections sans autres options")
    if args.test_reload and args.passkey != "corrections":
        parser.error("--test-reload exige --passkey corrections")
    if args.passkey != "corrections" and (
        args.session_seconds is not None or args.idle_seconds is not None
    ):
        parser.error("Durées réservées au mode corrections.")
    duration = 295 if args.session_seconds is None else args.session_seconds
    idle = min(90, duration) if args.idle_seconds is None else args.idle_seconds
    try:
        session_limits(duration, idle)
    except ValueError as exc:
        parser.error(str(exc))
    os.umask(0o077)
    if args.migrate_memories:
        with mac_store(migrate=True):
            pass
        with mac_store():
            print("Migration et réouverture du coffre chiffré réussies.")
        return
    status = ts("status", "--json")
    (peer,) = [p for p in status["Peer"].values() if p["Online"] and p["OS"] == "iOS"]
    host = status["Self"]["DNSName"].rstrip(".")
    require(
        host.endswith(".ts.net")
        and host in status["CertDomains"]
        and allowed(peer["TailscaleIPs"][0], peer)
    )
    with tempfile.TemporaryDirectory() as work, ExitStack() as stack:
        root = Path(work).resolve()
        subprocess.run(
            [
                "tailscale",
                "cert",
                "--cert-file",
                "cert.pem",
                "--key-file",
                "key.pem",
                host,
            ],
            cwd=root,
            capture_output=True,
            check=True,
            timeout=45,
        )
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_3
        tls.load_cert_chain(root / "cert.pem", root / "key.pem")
        (root / "key.pem").unlink()
        trial = (
            Expiry(host, stack, peer["ID"], mac_store, root)
            if args.test_expiry
            else Corrections(
                host, stack, peer["ID"], mac_store, root, duration=duration, idle=idle
            )
            if args.passkey == "corrections"
            else Journey(host, stack, peer["ID"], mac_store, args.passkey)
            if args.passkey
            else Trial(host, stack, root, args.extended)
        )

        if args.test_reload:
            trial.test_reload = True

        class Private(HTTPServer):
            def get_request(self):
                conn, addr = self.socket.accept()
                try:
                    conn.settimeout(4)
                    require(allowed(addr[0], peer))
                    return tls.wrap_socket(conn, server_side=True), addr
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    Unavailable,
                    subprocess.SubprocessError,
                ):
                    conn.close()
                    raise OSError from None

            def handle_error(self, *args):
                pass

        class Private6(Private):
            address_family = socket.AF_INET6

        servers = []
        for ip in status["TailscaleIPs"]:
            addr = ipaddress.ip_address(ip)
            require(
                addr in ipaddress.ip_network("100.64.0.0/10")
                or addr in ipaddress.ip_network("fd7a:115c:a1e0::/48")
            )
            cls = Private if addr.version == 4 else Private6
            servers.append(stack.enter_context(cls((ip, PORT), handler(trial))))
        buf = io.BytesIO()
        qrcode.make(
            trial.origin + "/#" + trial.secret, image_factory=SvgPathImage
        ).save(buf)
        page = root / "pair.html"
        page.write_text(
            '<meta charset=utf-8><title>CortexMemory</title><body style="font:20px system-ui;text-align:center"><h2>CortexMemory · Test iPhone</h2>Scannez avec l’iPhone connecté à Tailscale. Ne partagez pas ce QR.<br><style>svg{width: min(80vw,65vh);height:auto}</style>'
            + buf.getvalue().decode().split("?>")[-1]
        )
        require(webbrowser.open(page.as_uri()))
        print("QR prêt · 5 minutes maximum", flush=True)
        while trial.stage != "done":
            trial.tick()
            if trial.stage == "done" or time.monotonic() >= trial.deadline:
                break
            for server in select.select(servers, [], [], 0.4)[0]:
                server.handle_request()
                if trial.stage != "start":
                    page.unlink(missing_ok=True)
        if isinstance(trial, Corrections):
            trial.logout()
        print("Fin du test", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - Ne jamais exposer les détails au client.
        raise SystemExit("Arrêt privé · " + type(exc).__name__) from None
