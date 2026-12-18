"""A small HTTP client for staging APIs (API setup cooks now, the `api` layer later).

    client = HttpClient("https://api.stg.example.com", auth=BearerAuth(login))
    order = client.post("/orders", json={...}, expect=HTTPStatus.CREATED).json()

- **Staging only:** every request AND every redirect is checked against the allowed hosts
  (SafetyViolationError, the run stops).
- **Auth:** an `Auth` adds headers; on a 401 it may `refresh()` once and the call is repeated.
  Login itself is given by the caller (the core knows no product endpoints).
- **Capture:** the last calls are kept as `HttpExchange` (method, path, status, time, bodies):
  redacted (secrets from .env; password / token / session / cookie / api key / otp fields at any
  depth and of any type) and cut short. Headers are never kept.
- `allowed_hosts=` may narrow the allowed hosts (root.yaml), never widen them (SafetyViolationError).
- **Strict status (checklist 3-4):** every call names the status(es) it expects, as `HTTPStatus`
  (`expect=`, required). Any other status is `UnexpectedStatusError`: the APP is wrong (failed,
  recorded in the bug register), with method, endpoint, expected and actual; so is a body that
  is not JSON (`UnexpectedBodyError`). No answer at all (no connection, timeout) or a staging
  gateway answer (502 / 503 / 504, the app is down) is `HttpError` (infra, "the test broke").
"""

from __future__ import annotations

import json as jsonlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from http import HTTPStatus
from http.client import HTTPMessage
from typing import IO, Any, Protocol, override

from sgauto.core.config.loader import settings
from sgauto.core.constants import ms, seconds
from sgauto.core.errors import (
    ConfigError,
    HttpError,
    SafetyViolationError,
    SessionExpiredError,
    UnexpectedBodyError,
    UnexpectedStatusError,
)
from sgauto.core.guards import assert_allowed_host
from sgauto.core.guards.guards import _host_matches
from sgauto.core.observe import add_secret, redact

_KEEP_BODY = 2000
_ERROR_BODY = 300  # how much of the answer an UnexpectedStatusError shows
# answered by the staging gateway / load balancer when the app is down: infra, not an app bug
_GATEWAY = frozenset({HTTPStatus.BAD_GATEWAY, HTTPStatus.SERVICE_UNAVAILABLE, HTTPStatus.GATEWAY_TIMEOUT})
# Field names whose values are never kept (any type, any depth). Names are compared lower-case
# with "-", "_" and "." removed: "X-Api-Key", "refresh_token", "session.id" all match.
_SECRET_PARTS = ("password", "passwd", "passcode", "token", "secret", "apikey", "accesskey", "session",
                 "cookie", "jwt", "credential", "privatekey", "authorization")  # fmt: skip
# a JSON Web Token anywhere in a body, whatever the field (or none: a bare string answer)
_JWT = re.compile(r"\beyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]*")
_SECRET_NAMES = frozenset({"sid", "auth", "signature"})  # the whole name only ("author" is not)
# secret as a word of the name: otpCode, login_pin, cardCvc. "pin" followed by "code" is the
# Indian postal code (pin_code, pinCode) and stays readable, like "pincode" (one word).
_SECRET_WORDS = frozenset(
    {"otp", "mpin", "pin", "cvv", "cvc", "pwd", "pw", "pword", "pass"}
)  # "passport" not
_SAFE_ON_REDIRECT = frozenset({"accept", "accept-language", "user-agent"})
_KEY = r"[\w.-]+"
# fallback for bodies that are not JSON: "name": "value" / 123, and form fields name=value
_JSON_FIELD = re.compile(rf'(?P<lead>"(?P<name>{_KEY})"\s*:\s*)("(?:\\.|[^"\\])*"|[^,}}\]\s]+)')
_FORM_FIELD = re.compile(rf"(?<![\w.-])({_KEY})=([^&\s]*)")


class Auth(Protocol):
    """Adds credentials to a request. `refresh` is called once after a 401; return False when it
    cannot help (the 401 is then returned / raised as usual)."""

    def headers(self, client: HttpClient) -> dict[str, str]: ...

    def refresh(self, client: HttpClient) -> bool: ...


class BearerAuth:
    """`Authorization: Bearer <token>`; the token comes from `login(client)` (called lazily, and
    again after a 401). The token is never logged or kept in captures."""

    def __init__(self, login: Callable[[HttpClient], str]):
        self._login = login
        self._token: str | None = None

    def headers(self, client: HttpClient) -> dict[str, str]:
        if self._token is None:
            self._token = self._new_token(client)
        return {"Authorization": f"Bearer {self._token}"}

    def refresh(self, client: HttpClient) -> bool:
        self._token = self._new_token(client)
        return True

    def _new_token(self, client: HttpClient) -> str:
        token = self._login(client)
        client.forget_secret(token)  # whatever field the login answer used, it is never kept
        return token


@dataclass(frozen=True)
class HttpResponse:
    status: int
    url: str
    headers: Mapping[str, str]
    body: bytes
    elapsed_ms: int
    redirected: bool = False  # answered from another URL than the one called

    @property
    def ok(self) -> bool:
        return HTTPStatus.OK <= self.status < HTTPStatus.MULTIPLE_CHOICES

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        try:
            return jsonlib.loads(self.body)
        except ValueError as exc:
            if self.redirected:  # an API sent to a (login) page: our session ended, not the app
                raise SessionExpiredError(
                    f"{_path(self.url)} {self.status}: the API call was redirected to a page that is "
                    "not JSON (session over?)"
                ) from exc
            raise UnexpectedBodyError(
                f"{_path(self.url)} {self.status}: body is not JSON: {_clean(self.text)[:_ERROR_BODY]}"
            ) from exc


@dataclass(frozen=True)
class HttpExchange:
    """One call as kept for reports and the agent: no headers, bodies redacted and cut short."""

    method: str
    path: str  # host + path, no query string (it may hold personal data)
    status: int | None  # None = no answer (network error / timeout)
    elapsed_ms: int
    request_body: str
    response_body: str


class _GuardedRedirects(urllib.request.HTTPRedirectHandler):
    """Follows redirects only to allowed hosts, and carries the login (Authorization, Cookie)
    only to the same scheme, host and port: never to another service, never over plain http."""

    def __init__(self, allowed: tuple[str, ...]):
        self.allowed = allowed

    @override  # signature fixed by urllib
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        assert_allowed_host(newurl, self.allowed)  # SafetyViolationError: never follow off staging
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        here, there = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if new is not None and (here.scheme, here.netloc) != (there.scheme, there.netloc):
            # another place: keep only plain headers; any login (Authorization, Cookie, X-Api-Key,
            # whatever an Auth or the caller added) stays with the origin it was meant for
            for name in [*new.headers, *new.unredirected_hdrs]:
                if name.lower() not in _SAFE_ON_REDIRECT:
                    new.remove_header(name)
        return new


class HttpClient:
    def __init__(
        self,
        base_url: str,
        *,
        auth: Auth | None = None,
        headers: Mapping[str, str] | None = None,
        timeout_s: float | None = None,
        allowed_hosts: Iterable[str] | None = None,
        keep: int = 50,
    ):
        if keep < 0:
            raise ConfigError("keep must be 0 or more")
        self.allowed = _narrowed(allowed_hosts)
        assert_allowed_host(base_url, self.allowed)
        self.base_url = base_url.rstrip("/")
        self.auth = auth
        self.headers = {"Accept": "application/json", **(headers or {})}
        self.timeout_s = timeout_s or seconds(settings().root.defaults.timeouts_ms.navigation)
        self.exchanges: deque[HttpExchange] = deque(maxlen=keep)
        self._opener = urllib.request.build_opener(_GuardedRedirects(self.allowed))

    def forget_secret(self, value: str) -> None:
        """Redact `value` from now on (add_secret) AND from the calls already kept (the login
        answer that carried it was captured before anyone knew it was a secret)."""
        if not add_secret(value):
            return
        value = value.strip()
        kept = list(self.exchanges)
        self.exchanges.clear()
        self.exchanges.extend(
            replace(
                e,
                path=redact(e.path),
                request_body=_forget(e.request_body, value),
                response_body=_forget(e.response_body, value),
            )
            for e in kept
        )

    # --- verbs --------------------------------------------------------------------------------
    def get(self, path: str, **kw: Any) -> HttpResponse:
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw: Any) -> HttpResponse:
        return self.request("POST", path, **kw)

    def put(self, path: str, **kw: Any) -> HttpResponse:
        return self.request("PUT", path, **kw)

    def patch(self, path: str, **kw: Any) -> HttpResponse:
        return self.request("PATCH", path, **kw)

    def delete(self, path: str, **kw: Any) -> HttpResponse:
        return self.request("DELETE", path, **kw)

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
        expect: HTTPStatus | Iterable[HTTPStatus],
        auth: bool = True,
    ) -> HttpResponse:
        """Send one request. `expect`: the status(es) this call must get, else
        UnexpectedStatusError. `auth=False` for the login call itself."""
        wanted = _expected(expect)
        url = self._url(path, params)
        body = None if json is None else jsonlib.dumps(json).encode("utf-8")
        response = self._send(method, url, body, headers, auth=auth)
        # a 401 the call expects IS the answer (a negative test): never log in again for it
        unauthorized = response.status == HTTPStatus.UNAUTHORIZED and HTTPStatus.UNAUTHORIZED not in wanted
        if unauthorized and auth and self.auth is not None and self.auth.refresh(self):
            response = self._send(method, url, body, headers, auth=auth)
        if response.status not in wanted and response.status in _GATEWAY:
            raise HttpError(  # the staging gateway answered, not the app: never a recorded app bug
                f"{method} {_path(url)}: staging not reachable ({_named(response.status)}), "
                f"expected {' or '.join(_named(s) for s in wanted)}"
            )
        if response.status not in wanted:
            raise UnexpectedStatusError(
                f"{method} {_path(url)}: expected {' or '.join(_named(s) for s in wanted)}, "
                f"got {_named(response.status)}: {_clean(response.text)[:_ERROR_BODY]}"
            )
        return response

    # --- internals ----------------------------------------------------------------------------
    def _url(self, path: str, params: Mapping[str, str | int] | None) -> str:
        if not path.startswith("/") or path.startswith("//"):
            raise ConfigError(f"HTTP paths are relative to the base URL and start with '/', got '{path}'")
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        return f"{self.base_url}{path}{query}"

    def _send(
        self, method: str, url: str, body: bytes | None, extra: Mapping[str, str] | None, *, auth: bool
    ) -> HttpResponse:
        assert_allowed_host(url, self.allowed)
        headers = dict(self.headers)
        if body is not None:
            headers["Content-Type"] = "application/json"
        if auth and self.auth is not None:
            headers.update(self.auth.headers(self))
        headers.update(extra or {})
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        started = time.monotonic()
        status: int | None = None
        payload = b""
        try:
            try:
                with self._opener.open(req, timeout=self.timeout_s) as raw:
                    status, payload, final_url = raw.status, raw.read(), raw.url
                    answer_headers = dict(raw.headers.items())
            except urllib.error.HTTPError as err:  # 4xx / 5xx still are answers
                status, payload, final_url = err.code, err.read(), err.url or url
                answer_headers = dict(err.headers.items()) if err.headers else {}
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise HttpError(f"{method} {_path(url)}: no answer ({_clean(str(reason))})") from exc
        finally:
            elapsed_ms = int(ms(time.monotonic() - started))
            self.exchanges.append(  # keep=0 keeps none: never read the result back from here
                HttpExchange(
                    method=method,
                    path=_path(url),
                    status=status,
                    elapsed_ms=elapsed_ms,
                    request_body=_clean(body.decode("utf-8", errors="replace")) if body else "",
                    response_body=_clean(payload.decode("utf-8", errors="replace")),
                )
            )
        return HttpResponse(status, final_url, answer_headers, payload, elapsed_ms, final_url != url)


def _expected(expect: HTTPStatus | Iterable[HTTPStatus]) -> tuple[HTTPStatus, ...]:
    """The expected statuses, as HTTPStatus only (checklist 10: no bare numbers), at least one."""
    given = (expect,) if isinstance(expect, int) else tuple(expect)
    if not given:
        raise ConfigError("expect= needs at least one HTTPStatus")
    if bad := [s for s in given if not isinstance(s, HTTPStatus)]:
        raise ConfigError(f"expect= takes HTTPStatus values (e.g. HTTPStatus.OK), not {bad}")
    return given


def _named(status: int) -> str:
    """200 OK, 500 Internal Server Error; an unknown code as itself."""
    try:
        return f"{status} {HTTPStatus(status).phrase}"
    except ValueError:
        return str(status)


def _path(url: str) -> str:
    """Host + path, redacted (a path may hold an account name or a token)."""
    parts = urllib.parse.urlsplit(url)
    return redact(f"{parts.hostname or ''}{parts.path}")


def _narrowed(hosts: Iterable[str] | None) -> tuple[str, ...]:
    """The allowed hosts, or fewer of them: a caller may narrow the staging guard, never widen it."""
    allowed = settings().allowed_hosts
    if hosts is None:
        return allowed
    chosen = tuple(h.strip().lower() for h in hosts if h.strip())
    if not chosen:
        raise SafetyViolationError("allowed_hosts is empty: refusing to open any host")
    if extra := [h for h in chosen if not any(_host_matches(h, pattern) for pattern in allowed)]:
        raise SafetyViolationError(f"hosts not allowed: {', '.join(extra)} (config/root.yaml, staging only)")
    return chosen


def is_secret_field(name: str) -> bool:
    key = re.sub(r"[-_.\s]", "", name.lower())
    if key in _SECRET_NAMES or any(part in key for part in _SECRET_PARTS):
        return True
    if key.startswith("otp") or key.endswith("otp"):  # otpcode, otpValue, userotp ("footprint" not)
        return True
    # words: camelCase, ACRONYMCase (OTPCode -> otp code, PINCode -> pin code) and separators
    split = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", name)
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", split).lower().replace("-", " ").replace("_", " ")
    parts = words.replace(".", " ").split()
    return any(
        word in _SECRET_WORDS and not (word == "pin" and parts[i + 1 :][:1] == ["code"])
        for i, word in enumerate(parts)
    )


def _hide(value: Any) -> Any:
    """A JSON value with every secret field's value replaced, at any depth."""
    if isinstance(value, dict):
        return {k: "[secret]" if is_secret_field(str(k)) else _hide(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_hide(v) for v in value]
    return value


def _forget(body: str, secret: str) -> str:
    """A kept body cleaned again now that `secret` is known. A body cut at _KEEP_BODY may end
    inside the secret: that leftover piece (a start of the secret) goes too."""
    was_cut = len(body) >= _KEEP_BODY
    cleaned = _clean(body)
    if was_cut:
        for size in range(min(len(secret) - 1, len(cleaned)), 0, -1):
            if cleaned.endswith(secret[:size]):
                return cleaned[:-size] + "[secret]"
    return cleaned


def _clean(text: str) -> str:
    """Redacted and short: never a secret, password or token in a capture or an error.
    JSON is parsed and walked; anything else is cleaned field by field (JSON-like and form)."""
    try:
        text = jsonlib.dumps(_hide(jsonlib.loads(text)), ensure_ascii=False)
    except ValueError:
        text = _JSON_FIELD.sub(
            lambda m: m["lead"] + '"[secret]"' if is_secret_field(m["name"]) else m[0], text
        )
        text = _FORM_FIELD.sub(lambda m: f"{m[1]}=[secret]" if is_secret_field(m[1]) else m[0], text)
    return redact(_JWT.sub("[secret]", text))[:_KEEP_BODY]
