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
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from cortexmemory import Fact, Store, Unavailable
from cortexmemory.obsidian import Projection
from cortexmemory.service import Device, Policy, Service, SimulatedPhone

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


def handler(trial):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, mime="application/json", nonce=""):
            self.send_response(status)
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
                require(
                    self.headers.get("Host") == trial.origin.split("//")[1]
                    and self.headers.get("Origin") == trial.origin
                    and self.headers.get("Content-Type") == "application/json"
                    and "Transfer-Encoding" not in self.headers
                )
                size = int(self.headers["Content-Length"])
                require(0 < size <= 32768)
                action = self.path[1:]
                response = trial.dispatch(
                    action,
                    self.headers.get("Authorization", ""),
                    json.loads(self.rfile.read(size)),
                )
            except Exception as exc:  # noqa: BLE001 - Ne jamais exposer les détails au client.
                print("Refus", type(exc).__name__, flush=True)
                return self.reply(403, b"{}")
            print("OK", action, flush=True)
            self.reply(200, json.dumps(response).encode())

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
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
        trial = Trial(host, stack, root, args.extended)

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
        while trial.stage != "done" and time.monotonic() < trial.deadline:
            trial.tick()
            for server in select.select(servers, [], [], 0.4)[0]:
                server.handle_request()
                if trial.stage != "start":
                    page.unlink(missing_ok=True)
        print("Fin du test", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - Ne jamais exposer les détails au client.
        raise SystemExit("Arrêt privé · " + type(exc).__name__) from None
