"""The HTTP client against a tiny local server (no staging needed): host guard on requests and
redirects, token refresh, expected statuses, redacted captures."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sgauto.core import BearerAuth, HttpClient, HttpError, SafetyViolationError, init_settings
from sgauto.core.errors import ConfigError

TOKENS = {"current": "tok-1"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_: object) -> None:  # keep test output quiet
        pass

    def _send(self, status: int, body: object, headers: dict[str, str] | None = None) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: PLR0911 (one return per test route)
        if self.path.startswith("/orders"):
            if self.headers.get("Authorization") != f"Bearer {TOKENS['current']}":
                return self._send(401, {"error": "expired"})
            return self._send(200, {"orders": [1, 2], "path": self.path})
        if self.path == "/away":
            port = self.server.server_address[1]
            return self._send(302, {}, {"Location": f"http://localhost:{port}/orders"})
        if self.path == "/echo-auth":
            got = {k.lower(): v for k, v in self.headers.items()}
            keep = {"auth": "authorization", "cookie": "cookie", "key": "x-api-key"}
            return self._send(200, {name: got.get(header) for name, header in keep.items()})
        if self.path.startswith("/hop/"):  # /hop/<host>: redirect to that host, same port
            port = self.server.server_address[1]
            return self._send(302, {}, {"Location": f"http://{self.path[5:]}:{port}/echo-auth"})
        if self.path == "/boom":
            return self._send(500, {"error": "server exploded"})
        return self._send(404, {})

    def do_POST(self) -> None:
        size = int(self.headers.get("Content-Length", 0))
        sent = json.loads(self.rfile.read(size) or b"{}")
        if self.path == "/login":
            return self._send(200, {"token": TOKENS["current"]})
        if self.path == "/login-long":  # the token crosses the cut of kept bodies (2000)
            return self._send(200, {"pad": "x" * 1971, "data": LONG_TOKEN})
        if self.path == "/login-data":  # token under a harmless-looking field name
            return self._send(200, {"data": TOKENS["current"]})
        if self.path == "/session":
            return self._send(200, {"data": {"jwt": "eyJhbGciOi.secret", "user": "ops", "otp": 482913}})
        return self._send(201, {"got": sent})


@pytest.fixture
def server() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(autouse=True)
def _staging(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    init_settings(env_file("ALLOWED_HOSTS=127.0.0.1\nADMIN_PASSWORD=Sup3r-Secret-Pw\n"), root_dir=repo_copy)


def _login(client: HttpClient) -> str:
    token: str = client.post("/login", json={"password": "Sup3r-Secret-Pw"}, auth=False, expect=200).json()[
        "token"
    ]
    return token


def test_json_calls_with_login_and_expected_status(server: str) -> None:
    client = HttpClient(server, auth=BearerAuth(_login))
    assert client.get("/orders", params={"page": 2}, expect=200).json()["path"] == "/orders?page=2"
    assert client.post("/orders", json={"n": 3}, expect=201).json() == {"got": {"n": 3}}


def test_an_expired_token_is_refreshed_once(server: str) -> None:
    logins: list[int] = []

    def login(client: HttpClient) -> str:
        logins.append(1)
        return _login(client)

    client = HttpClient(server, auth=BearerAuth(login))
    client.get("/orders", expect=200)
    TOKENS["current"] = "tok-2"  # the server expired the old token
    try:
        client.get("/orders", expect=200)
    finally:
        TOKENS["current"] = "tok-1"
    assert len(logins) == 2  # first login + one refresh after the 401


def test_an_unexpected_status_is_an_infra_error(server: str) -> None:
    client = HttpClient(server)
    with pytest.raises(HttpError, match=r"expected \[200\], got 500: .*server exploded"):
        client.get("/boom", expect=200)
    assert client.get("/boom").status == 500  # without expect= the caller decides


def test_never_leaves_staging_not_even_by_redirect(server: str) -> None:
    with pytest.raises(SafetyViolationError):
        HttpClient("https://evil.example.com")
    client = HttpClient(server)
    with pytest.raises(SafetyViolationError, match="localhost"):
        client.get("/away")  # 302 to a host that is not allowed
    with pytest.raises(ConfigError):
        client.get("https://evil.example.com/x")  # paths only, never a full URL


def test_captures_keep_no_secrets_and_no_headers(server: str) -> None:
    client = HttpClient(server, auth=BearerAuth(_login))
    client.get("/orders?email=a.person@example.com", expect=200)
    kept = " ".join(f"{e.path} {e.request_body} {e.response_body}" for e in client.exchanges)
    assert "Sup3r-Secret-Pw" not in kept and "tok-1" not in kept  # password and token redacted
    assert "a.person@example.com" not in kept  # query strings are not kept
    assert [e.status for e in client.exchanges] == [200, 200]  # login, then the call


def test_no_answer_is_an_http_error() -> None:
    client = HttpClient("http://127.0.0.1:9", timeout_s=2)  # nothing listens on port 9
    with pytest.raises(HttpError, match="no answer"):
        client.get("/orders")
    assert client.exchanges[-1].status is None


def test_secret_fields_are_never_kept_whatever_their_name_type_or_depth(server: str) -> None:
    client = HttpClient(server)
    client.post(
        "/session",
        json={"user": "ops", "x-api-key": "k-123", "pin": 1234, "nested": [{"refresh_token": "r"}]},
    )
    seen = client.exchanges[-1]
    kept = seen.request_body + seen.response_body
    for secret in ("k-123", "1234", '"r"', "eyJhbGciOi", "482913"):
        assert secret not in kept, secret
    assert '"user": "ops"' in kept  # ordinary fields stay readable


def test_non_json_bodies_are_cleaned_field_by_field() -> None:
    from sgauto.core.http.client import _clean  # noqa: PLC0415 - the private cleaner itself

    assert (
        _clean('{"password":"a\\"b and the rest", "otp": 991') == '{"password":"[secret]", "otp": "[secret]"'
    )
    assert (
        _clean("user=ops&password=p1&refresh-token=zz") == "user=ops&password=[secret]&refresh-token=[secret]"
    )


def test_allowed_hosts_can_narrow_the_guard_never_widen_it(server: str) -> None:
    HttpClient(server, allowed_hosts=["127.0.0.1"])  # one of ALLOWED_HOSTS: fine
    with pytest.raises(SafetyViolationError, match="not in ALLOWED_HOSTS"):
        HttpClient("https://api.prod.example.com", allowed_hosts=["api.prod.example.com"])


def test_narrowing_understands_wildcards_and_case(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    init_settings(env_file("ALLOWED_HOSTS=*.stg.example.com,127.0.0.1\n"), root_dir=repo_copy)
    for base, fine in (
        ("https://api.stg.example.com", ["API.stg.example.com"]),
        ("https://eu.orders.stg.example.com", ["*.orders.stg.example.com"]),
        ("https://api.stg.example.com", ["*.stg.example.com", "127.0.0.1"]),
    ):
        HttpClient(base, allowed_hosts=fine)
    with pytest.raises(SafetyViolationError):  # narrowed: the base itself is now outside
        HttpClient("https://api.stg.example.com", allowed_hosts=["*.orders.stg.example.com"])
    for wider in (["*.example.com"], ["stg.example.com"], ["api.prod.example.com"], []):
        with pytest.raises(SafetyViolationError):
            HttpClient("https://api.stg.example.com", allowed_hosts=wider)


def test_keeping_no_captures_still_returns_answers(server: str) -> None:
    response = HttpClient(server, keep=0).get("/boom")  # 500, no expect=: returned as is
    assert response.status == 500 and response.elapsed_ms >= 0


@pytest.mark.parametrize(
    ("name", "secret"),
    [
        ("otp_code", True),
        ("otpValue", True),
        ("mpin", True),
        ("pin", True),
        ("cvv", True),
        ("cardCvc", True),
        ("loginPin", True),
        ("OTPCode", True),
        ("otpcode", True),
        ("passcode", True),
        ("accessKey", True),
        ("userOTP", True),
        ("PINCode", False),
        ("PINValue", True),  # only the ACRONYM split finds the word "pin" here
        ("pincode", False),
        ("pin_code", False),
        ("pinCode", False),  # Indian postal code: keep it
        ("shipping", False),
        ("footprint", False),
        ("opinion", False),
        ("pass", True),
        ("userPass", True),
        ("user_pass", True),
        ("pw", True),
        ("pword", True),
        ("passport", False),
        ("bypass", False),
        ("passenger_count", False),
        ("orderId", False),
    ],
)
def test_secret_field_names(name: str, secret: bool) -> None:
    from sgauto.core.http.client import is_secret_field  # noqa: PLC0415

    assert is_secret_field(name) is secret


def test_the_login_token_is_never_kept_whatever_its_field_name(server: str) -> None:
    def login(client: HttpClient) -> str:
        token: str = client.post("/login-data", json={}, auth=False, expect=200).json()["data"]
        return token

    client = HttpClient(server, auth=BearerAuth(login))
    client.get("/orders", expect=200)
    kept = "".join(e.request_body + e.response_body for e in client.exchanges)
    assert TOKENS["current"] not in kept  # also not in the login answer captured BEFORE it was known


LONG_TOKEN = "opaque-session-4b7c9e21f0a8d3"


def test_a_token_cut_short_in_a_kept_body_leaves_no_piece(server: str) -> None:
    """The kept body is cut at 2000 characters, inside the token: forgetting the token later
    must also remove the piece of it left at the cut."""
    client = HttpClient(server)
    token = client.post("/login-long", json={}, expect=200).json()["data"]
    assert client.exchanges[-1].response_body.endswith(token[:8])  # the piece is really there
    client.forget_secret(token)
    kept = client.exchanges[-1].response_body
    assert token[:6] not in kept, kept[-40:]
    assert kept.startswith('{"pad": "xxx')  # the rest of the body is kept


def test_jwt_shaped_values_are_hidden_anywhere() -> None:
    from sgauto.core.http.client import _clean  # noqa: PLC0415

    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJlLXBhcnQ"
    assert "eyJ" not in _clean(f'{{"data": "{jwt}"}}')
    assert "eyJ" not in _clean(f'"{jwt}"')
    assert "eyJ" not in _clean(f"token was {jwt} ok")


def test_a_secret_with_quotes_or_backslashes_is_hidden_in_json() -> None:
    """JSON writes Pa\\ss"1x as Pa\\\\ss\\"1x: that escaped form is hidden too."""
    import json  # noqa: PLC0415

    from sgauto.core.http.client import _clean  # noqa: PLC0415
    from sgauto.core.observe import add_secret, redact  # noqa: PLC0415

    secret = 'Pa\\ss"1x'
    assert add_secret(secret)
    body = json.dumps({"login": "ops", "pass": secret})
    for text in (_clean(body), redact(body)):
        assert json.dumps(secret)[1:-1] not in text, text
        assert "Pa" not in text.split('"pass"')[1], text  # no piece of it either


def test_paths_with_a_secret_are_redacted_in_calls_and_errors(server: str) -> None:
    from sgauto.core.observe import add_secret  # noqa: PLC0415

    account = "vendor.path@acme-test.com"
    assert add_secret(account)
    client = HttpClient(server)
    with pytest.raises(HttpError) as failed:
        client.get(f"/vendors/{account}", expect=200)  # 404
    assert account not in str(failed.value)
    assert account not in client.exchanges[-1].path
    token = "late-token-7f3a9c"
    client.get(f"/verify/{token}")  # kept before anyone knew it was a secret
    client.forget_secret(token)
    assert token not in client.exchanges[-1].path


def test_a_redirect_to_another_host_never_carries_the_login(
    server: str, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    init_settings(
        env_file("ALLOWED_HOSTS=127.0.0.1,localhost\nADMIN_PASSWORD=Sup3r-Secret-Pw\n"), root_dir=repo_copy
    )
    client = HttpClient(server, auth=BearerAuth(_login), headers={"Cookie": "sid=abc", "X-Api-Key": "k-123"})
    same = client.get("/hop/127.0.0.1", expect=200).json()
    assert same["auth"] == "Bearer tok-1" and same["key"] == "k-123"  # same host: still logged in
    other = client.get("/hop/localhost", expect=200).json()
    assert other == {"auth": None, "cookie": None, "key": None}  # no login header of any name
