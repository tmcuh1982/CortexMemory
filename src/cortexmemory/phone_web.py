"""One loopback browser, one paired phone and one synthetic projection."""

import json
import re
import sqlite3
import webbrowser
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from uuid import UUID
from wsgiref.simple_server import make_server
from wsgiref.types import StartResponse, WSGIEnvironment

from . import Conflict, Unavailable
from .api import _QuietHandler
from .obsidian import CorrectionReview, Projection
from .service import SimulatedPhone

_PAGE = Path(__file__).with_name("phone.html").read_bytes()


@dataclass(frozen=True, repr=False)
class _Ticket:
    key: UUID
    nonce: str
    expires: datetime
    digest: bytes


class PhoneWeb:
    def __init__(self, phone: SimulatedPhone, view: Projection, keys: tuple[UUID, ...]):
        self.phone = phone
        self.view = view
        self.keys = keys
        self._launch = token_urlsafe(32)
        self._deadline = datetime.now(UTC) + timedelta(seconds=60)
        self._session = ""
        self._ticket: _Ticket | None = None
        self.closed = False

    def _live(self) -> None:
        if self.closed:
            raise Unavailable
        self.phone._check_view(self.view)
        self.view._access()

    def _current(self, nonce: str) -> CorrectionReview:
        ticket = self._ticket
        if (
            not ticket
            or not compare_digest(nonce, ticket.nonce)
            or datetime.now(UTC) >= ticket.expires
        ):
            raise Unavailable
        draft = self.view.proposal(ticket.key)
        if draft is None:
            raise Unavailable
        review = CorrectionReview(
            original=self.phone._service.current(self.view._request, ticket.key),
            proposal=draft,
            nonce=ticket.nonce,
            expires=ticket.expires,
        )
        if review.digest() != ticket.digest:
            raise Unavailable
        return review

    def _action(self, env: WSGIEnvironment, host: str) -> dict[str, object]:
        if (
            env["REQUEST_METHOD"] != "POST"
            or env.get("HTTP_ORIGIN") != "http://" + host
            or env.get("HTTP_SEC_FETCH_SITE", "same-origin") != "same-origin"
        ):
            raise Unavailable
        auth = re.fullmatch(
            r"Bearer ([a-zA-Z0-9_-]{43})", env.get("HTTP_AUTHORIZATION", "")
        )
        if not auth:
            raise Unavailable
        self._live()
        path = env["PATH_INFO"]
        if path == "/connect":
            if datetime.now(UTC) >= self._deadline or not compare_digest(
                auth[1], self._launch
            ):
                raise Unavailable
            self._launch = ""
            self._session = token_urlsafe(32)
            return {"token": self._session, "folder": str(self.view.root)}
        if not compare_digest(auth[1], self._session):
            raise Unavailable
        if path == "/close":
            self.closed = True
            self._ticket = None
            self._session = ""
            self.view.close()
            return {}
        if path == "/next":
            self._ticket = None
            self.view.sync()
            for key in self.keys:
                review = self.phone.review_correction(self.view, key)
                if review:
                    self._ticket = _Ticket(
                        key, review.nonce, review.expires, review.digest()
                    )
                    item = review.original
                    return {
                        "nonce": review.nonce,
                        "expires": review.expires.isoformat(),
                        "before": item.fact.text,
                        "after": review.proposal.fact.text,
                        "scope": item.scope,
                        "site": item.site,
                        "version": item.version,
                    }
            return {}
        if path not in ("/check", "/approve", "/reject"):
            raise Unavailable
        nonce = env.get("HTTP_X_REVIEW", "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", nonce):
            raise Unavailable
        try:
            current = self._current(nonce)
        except (Unavailable, Conflict):
            self._ticket = None
            raise
        if path == "/check":
            return {}
        self._ticket = None
        if path == "/reject":
            self.phone.reject_correction(self.view, current)
            return {}
        result = self.phone.approve_correction(self.view, current, confirmed=True)
        self.view.sync()
        return {"version": result.version}

    def __call__(
        self, env: WSGIEnvironment, start_response: StartResponse
    ) -> list[bytes]:
        status = "200 OK"
        mime = "application/json"
        nonce = token_urlsafe(24)
        try:
            host = "127.0.0.1:" + env["SERVER_PORT"]
            if (
                env.get("REMOTE_ADDR") != "127.0.0.1"
                or env.get("HTTP_HOST") != host
                or env.get("QUERY_STRING")
                or env.get("HTTP_TRANSFER_ENCODING")
                or env.get("CONTENT_LENGTH") not in (None, "", "0")
            ):
                raise Unavailable
            if (env["REQUEST_METHOD"], env["PATH_INFO"]) == ("GET", "/"):
                mime = "text/html"
                body = _PAGE.replace(b"__NONCE__", nonce.encode())
            else:
                body = json.dumps(self._action(env, host)).encode()
        except (Unavailable, Conflict, ValueError, OSError, sqlite3.Error):
            status, body = "403 Forbidden", b"{}"
        start_response(
            status,
            [
                ("Content-Type", mime + "; charset=utf-8"),
                ("Content-Length", str(len(body))),
                ("Cache-Control", "no-store"),
                ("Referrer-Policy", "no-referrer"),
                ("X-Content-Type-Options", "nosniff"),
                ("X-Frame-Options", "DENY"),
                ("Cross-Origin-Resource-Policy", "same-origin"),
                (
                    "Content-Security-Policy",
                    f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                ),
            ],
        )
        return [body]


class _PhoneHandler(_QuietHandler):
    # Bound idle connections, including speculative browser connections.
    timeout = 2


def run_phone(phone: SimulatedPhone, view: Projection, keys: tuple[UUID, ...]) -> None:
    app = PhoneWeb(phone, view, keys)
    with make_server("127.0.0.1", 0, app, handler_class=_PhoneHandler) as server:
        server.timeout = 1
        if not webbrowser.open(f"http://127.0.0.1:{server.server_port}/#{app._launch}"):
            raise Unavailable
        while not app.closed and (app._session or datetime.now(UTC) < app._deadline):
            try:
                app._live()
            except Unavailable:
                break
            server.handle_request()
