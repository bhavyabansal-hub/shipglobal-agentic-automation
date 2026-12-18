"""Safety guards: host, link and SQL."""

from __future__ import annotations

import pytest

from sgauto.core import SafetyViolationError, assert_allowed_host, assert_safe_link, assert_safe_select

ALLOWED = ("admin.stg.example.com", "shop1.v.stg.example.com")


@pytest.mark.parametrize(
    "url",
    [
        "https://admin.stg.example.com/login",
        "https://ADMIN.stg.example.com",
        "http://admin.stg.example.com:8080/x?y=1",
        "https://shop1.v.stg.example.com/orders",
    ],
)
def test_allowed_hosts_pass(url: str) -> None:
    assert assert_allowed_host(url, ALLOWED)


@pytest.mark.parametrize(
    "url",
    [
        "https://app.example.com",  # production-like host
        "https://admin.stg.example.com.evil.com",  # suffix trick
        "https://admin.stg.example.com@evil.com/",  # userinfo trick: real host is evil.com
        "https://v.stg.example.com",  # exact hosts only: never a parent domain
        "https://shop2.v.stg.example.com",  # ... nor a sibling
        "ftp://admin.stg.example.com",
        "javascript:alert(1)",
        "/relative/path",
        "",
    ],
)
def test_other_hosts_are_refused(url: str) -> None:
    with pytest.raises(SafetyViolationError):
        assert_allowed_host(url, ALLOWED)


@pytest.mark.parametrize("pattern", ["*.v.stg.example.com", "*", "shop*.v.stg.example.com"])
def test_a_wildcard_in_the_allowed_hosts_is_refused_never_widened(pattern: str) -> None:
    """D-56: allowed hosts are exact hosts. A wildcard handed in directly (not from config) is
    refused, never read as "any subdomain"."""
    with pytest.raises(SafetyViolationError, match="wildcard"):
        assert_allowed_host("https://shop1.v.stg.example.com/orders", ("admin.stg.example.com", pattern))


def test_empty_allowed_hosts_refuses_everything() -> None:
    with pytest.raises(SafetyViolationError, match="no allowed hosts"):
        assert_allowed_host("https://admin.stg.example.com", ())


def test_links_typed_into_the_app_must_be_https_staging() -> None:
    assert assert_safe_link("https://admin.stg.example.com/offer", ALLOWED)
    for bad in ("http://admin.stg.example.com/offer", "https://app.example.com", "data:text/html,x"):
        with pytest.raises(SafetyViolationError):
            assert_safe_link(bad, ALLOWED)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id, name, status FROM service WHERE id = %s LIMIT 1",
        "select updated_at, created_by, deleted_at from orders where vendor_id = %s limit 10",
        "WITH recent AS (SELECT id FROM orders WHERE vendor_id = %s) SELECT id FROM recent LIMIT 5",
        "SELECT id FROM campaign WHERE status = 'delete; drop -- me' LIMIT 1",
        "SELECT `order`.id FROM `order` WHERE `order`.id = %s LIMIT 1",
        "SELECT table_name FROM information_schema.tables WHERE table_schema = %s LIMIT 100",
    ],
)
def test_plain_selects_pass(sql: str) -> None:
    assert_safe_select(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "UPDATE orders SET status = 1",
        "DELETE FROM orders",
        "SELECT 1; DROP TABLE orders",
        "SELECT 1;",
        "SELECT id FROM orders -- comment",
        "SELECT id FROM orders # comment",
        "SELECT id /* hidden */ FROM orders",
        "SELECT id FROM orders FOR UPDATE",
        "SELECT id FROM orders LOCK IN SHARE MODE",
        "SELECT id FROM orders FOR SHARE",
        "SELECT id INTO OUTFILE '/tmp/x' FROM orders",
        "SELECT SLEEP(10)",
        "SELECT BENCHMARK(1000000, MD5('x'))",
        "SELECT @a := 1",
        "WITH x AS (SELECT 1) DELETE FROM orders",
        "SET SESSION TRANSACTION READ WRITE",
        "SHOW TABLES",
        "SELECT id FROM orders WHERE name = 'unbalanced",
        "  insert into orders values (1)",
    ],
)
def test_anything_else_is_refused(sql: str) -> None:
    with pytest.raises(SafetyViolationError):
        assert_safe_select(sql)
