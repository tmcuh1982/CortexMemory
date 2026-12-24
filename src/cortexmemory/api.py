"""Loopback WSGI adapter, single worker, no request logs."""

import json
import re
import sqlite3
from uuid import UUID, uuid4
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
from wsgiref.types import StartResponse, WSGIEnvironment

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import Conflict, Fact, Scope, Site, Unavailable
from .service import Request, Service
from .simulation import Deposit


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Voice(_Body):
    id: UUID


class _Start(_Body):
    site: Site


class _Search(_Body):
    query: str = Field("", max_length=256)
    scope: Scope | None = None
    origin: Site | None = None
    limit: int = Field(20, ge=1, le=100)


class _Create(_Body):
    fact: Fact
    operation: UUID
    scope: Scope = "private"
    confirmed: bool = False


class _Delete(_Body):
    expected: int = Field(ge=1)
    confirmed: bool = False


class _Edit(_Delete):
    fact: Fact


class LocalAPI:
    def __init__(self, service: Service) -> None:
        self._service = service

    def __call__(
        self, env: WSGIEnvironment, start_response: StartResponse
    ) -> list[bytes]:
        correlation = str(uuid4())
        try:
            result = self._dispatch(env)
            status = "200 OK"
        except (ValidationError, ValueError, OverflowError):
            status, result = "400 Bad Request", {"error": "invalid"}
        except Unavailable:
            status, result = "404 Not Found", {"error": "unavailable"}
        except Conflict:
            status, result = "409 Conflict", {"error": "conflict"}
        except sqlite3.Error:
            status, result = "503 Service Unavailable", {"error": "unavailable"}
        payload = json.dumps(result, ensure_ascii=False).encode()
        start_response(
            status,
            [
                ("Content-Type", "application/json; charset=utf-8"),
                ("Cache-Control", "no-store"),
                ("X-Request-ID", correlation),
                ("Content-Length", str(len(payload))),
            ],
        )
        return [payload]

    def _dispatch(self, env: WSGIEnvironment) -> object:
        method, path = env["REQUEST_METHOD"], env["PATH_INFO"]
        if env.get("QUERY_STRING") or env.get("HTTP_TRANSFER_ENCODING"):
            raise ValueError
        if (method, path) == ("GET", "/health"):
            return {"status": "ok"}
        name = env.get("HTTP_X_DEVICE", "")
        auth = re.fullmatch(
            r"Bearer ([A-Za-z0-9_-]{43})", env.get("HTTP_AUTHORIZATION", "")
        )
        if not auth or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name):
            raise Unavailable
        key = auth[1]
        token = env.get("HTTP_X_SESSION", "")
        if method == "GET":
            raw = b"{}"
        else:
            size = int(env.get("CONTENT_LENGTH") or "0")
            if (
                not 0 < size <= 65536
                or env.get("CONTENT_TYPE", "").split(";")[0] != "application/json"
            ):
                raise ValueError
            raw = env["wsgi.input"].read(size)
            if len(raw) != size:
                raise ValueError
        service = self._service
        if (method, path) == ("POST", "/sessions"):
            if token:
                raise ValueError
            public = service.start(name, key, _Start.model_validate_json(raw).site)
            return {"session": public.token, "pairing": service.pairing_code(public)}
        request = Request(name, key, token)
        if path == "/sessions/exchange" and method == "POST":
            _Body.model_validate_json(raw)
            return {"session": service.exchange(request).token}
        if path == "/sessions" and method == "DELETE":
            _Body.model_validate_json(raw)
            service.end(request)
            return {}
        if method == "POST" and path == "/calendar/query":
            _Body.model_validate_json(raw)
            return {"reply": service.calendar_reply(request)}
        if method == "POST" and path == "/messages":
            return {
                "id": str(
                    service.send(request, Deposit.model_validate_json(raw, strict=True))
                )
            }
        if method == "POST" and path == "/voice/queue":
            service.enqueue(request, _Voice.model_validate_json(raw).id)
            return {}
        if method == "POST" and path == "/voice/next":
            _Body.model_validate_json(raw)
            return {"fragment": service.speak(request)}
        if path == "/memories/search" and method == "POST":
            search = _Search.model_validate_json(raw)
            rows = service.search(
                request,
                search.query,
                scope=search.scope,
                origin=search.origin,
                limit=search.limit,
            )
            return [row.model_dump(mode="json") for row in rows]
        if path == "/memories" and method == "POST":
            data = _Create.model_validate_json(raw)
            return service.create(
                request,
                data.fact,
                data.operation,
                scope=data.scope,
                confirmed=data.confirmed,
            ).model_dump(mode="json")
        match = re.fullmatch(r"/memories/([a-fA-F0-9-]{36})(/history)?", path)
        if match:
            target = UUID(match[1])
            if method == "GET" and match[2]:
                return [
                    row.model_dump(mode="json")
                    for row in service.history(request, target)
                ]
            if method == "GET":
                return service.current(request, target).model_dump(mode="json")
            if method == "PATCH" and not match[2]:
                edit = _Edit.model_validate_json(raw)
                return service.correct(
                    request, target, edit.expected, edit.fact, confirmed=edit.confirmed
                ).model_dump(mode="json")
            if method == "DELETE" and not match[2]:
                deletion = _Delete.model_validate_json(raw)
                service.forget(
                    request, target, deletion.expected, confirmed=deletion.confirmed
                )
                return {}
        raise Unavailable


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def local_server(service: Service, port: int = 0) -> WSGIServer:
    """Bind only IPv4 loopback on explicit invocation by the trusted host."""
    return make_server(
        "127.0.0.1", port, LocalAPI(service), handler_class=_QuietHandler
    )
