"""Config loader and the environment reader."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from sgauto.core import Browser, ConfigError, init_settings, load_suite, read_yaml, settings
from sgauto.core.config import env

FULL_ENV = """
SG_ENV=staging
BROWSER=firefox
HEADLESS=false
DB_HOST=db.example.com
DB_USER=reader
DB_PASSWORD=very-secret-value
"""


def test_real_config_loads_with_an_empty_env(tmp_path: Path, env_file: Callable[[str], Path]) -> None:
    """The REAL config/ (the owner's URLs and accounts, unlike repo_copy) loads, on staging only."""
    shutil.copytree(Path(__file__).resolve().parents[3] / "config", tmp_path / "real" / "config")
    s = init_settings(env_file("SG_ENV=staging\n"), root_dir=tmp_path / "real")
    assert s.environment == "staging"
    assert s.browser is Browser.CHROMIUM
    assert all(h.endswith(".stg.shipgl.in") for h in s.allowed_hosts), s.allowed_hosts
    assert s.db is None
    assert "services" in s.modules
    assert s.modules["services"].scripts == "none"
    assert s.setup_for("services") == "ui"  # module says null -> default from root.yaml
    assert s.agent.model == "claude-opus-5-5"


def test_env_values_are_parsed(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    s = init_settings(env_file(FULL_ENV), root_dir=repo_copy)
    assert s.browser is Browser.FIREFOX
    assert s.headless is False
    assert s.db is not None
    assert s.db.name == "qa_1"  # default from root.yaml
    assert s.db.port == 3306


def test_secrets_never_show_in_repr(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    s = init_settings(env_file(FULL_ENV), root_dir=repo_copy)
    assert "very-secret-value" not in repr(s)
    assert "very-secret-value" not in str(s.db)
    assert s.db is not None
    assert s.db.password.get_secret_value() == "very-secret-value"


def test_real_environment_wins_over_env_file(
    repo_copy: Path, env_file: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BROWSER", "webkit")
    s = init_settings(env_file("BROWSER=firefox\n"), root_dir=repo_copy)
    assert s.browser is Browser.WEBKIT


def test_settings_is_loaded_once(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    first = init_settings(env_file(""), root_dir=repo_copy)
    assert settings() is first


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("SG_ENV=production\n", "SG_ENV"),
        ("BROWSER=chrome\n", "BROWSER"),
        ("HEADLESS=maybe\n", "HEADLESS"),
        ("DB_HOST=db\nDB_USER=u\n", "DB_PASSWORD"),
        ("DB_HOST=db\nDB_USER=u\nDB_PASSWORD=p\nDB_PORT=abc\n", "DB_PORT"),
    ],
)
def test_bad_env_values_fail_fast_naming_the_key(
    repo_copy: Path, env_file: Callable[[str], Path], content: str, message: str
) -> None:
    with pytest.raises(ConfigError, match=message):
        init_settings(env_file(content), root_dir=repo_copy)


def test_missing_env_file_is_an_error(repo_copy: Path, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="env file not found"):
        init_settings(tmp_path / "nope.env", root_dir=repo_copy)


def test_unknown_yaml_key_is_rejected(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    path = repo_copy / "config" / "modules" / "services.yaml"
    path.write_text(path.read_text(encoding="utf-8") + "\ntypo_key: 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"services\.yaml is invalid"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_healing_weights_must_add_up(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    path = repo_copy / "config" / "agent.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("role: 0.20", "role: 0.50"), encoding="utf-8")
    with pytest.raises(ConfigError, match=r"add up to 1\.0"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_product_db_must_be_read_only(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    path = repo_copy / "config" / "root.yaml"
    text = path.read_text(encoding="utf-8").replace("read_only_db: true", "read_only_db: false")
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=r"root\.yaml is invalid"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_unknown_module_dependency_is_rejected(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    path = repo_copy / "config" / "modules" / "services.yaml"
    text = path.read_text(encoding="utf-8").replace("depends_on: []", "depends_on: [orders]")
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown modules"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_every_real_suite_loads(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    init_settings(env_file(""), root_dir=repo_copy)
    for path in sorted((repo_copy / "config" / "suites").glob("*.yaml")):
        assert load_suite(path.stem).name == path.stem


def test_unknown_suite(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    init_settings(env_file(""), root_dir=repo_copy)
    with pytest.raises(ConfigError, match="unknown suite"):
        load_suite("does_not_exist")


def test_env_require_names_the_key_only(env_file: Callable[[str], Path]) -> None:
    env.load(env_file("EMPTY_ONE=\n"))
    assert env.get("EMPTY_ONE") is None
    with pytest.raises(ConfigError, match="EMPTY_ONE"):
        env.require("EMPTY_ONE")


def _write_module(repo: Path, name: str, module: str | None = None) -> None:
    text = (
        f"module: {module or name}\nenabled: true\npanels: [vendor]\nsettings: {{max_files: 5}}\nsetup: api\n"
    )
    (repo / "config" / "modules" / f"{name}.yaml").write_text(text, encoding="utf-8")


def test_a_module_file_holds_its_settings(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    _write_module(repo_copy, "kyc")
    s = init_settings(env_file(""), root_dir=repo_copy)
    assert s.modules["kyc"].settings == {"max_files": 5}
    assert s.setup_for("kyc") == "api"


def test_test_cases_in_a_module_file_are_rejected(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    path = repo_copy / "config" / "modules" / "services.yaml"
    path.write_text(path.read_text(encoding="utf-8") + "cases: []\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"services\.yaml is invalid"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_templates_are_not_loaded(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    s = init_settings(env_file(""), root_dir=repo_copy)
    assert not any(name.startswith(("_", "<")) for name in s.modules)


def test_module_name_must_match_file_name(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    _write_module(repo_copy, "kyc", module="wallet")
    with pytest.raises(ConfigError, match="must match the file name"):
        init_settings(env_file(""), root_dir=repo_copy)


# --- panels come from config (D-54) ---------------------------------------------------------------


def test_the_three_panels_and_their_urls_come_from_root_yaml(
    repo_copy: Path,
    env_file: Callable[[str], Path],
    stage: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-56: UI and API URLs live in root.yaml; a URL in .env (the old way) is not read at all."""
    monkeypatch.setenv("ADMIN_URL", "https://admin.old-way.example.com")
    stage(
        panels={"admin": "https://Admin.stg.shipgl.in/", "vendor": "https://vendor.stg.shipgl.in"},
        apis={
            "admin": "https://a.api.stg.shipgl.in/",
            "vendor": "https://v.api.stg.shipgl.in",
            "franchise": "",
        },
    )
    s = init_settings(env_file(""), root_dir=repo_copy)
    assert s.panels == ("admin", "vendor", "franchise")
    assert s.apis == ("admin", "vendor", "franchise")
    assert s.panel_url("admin") == "https://Admin.stg.shipgl.in"
    assert s.api_url("admin") == "https://a.api.stg.shipgl.in"
    assert s.allowed_hosts == (
        "admin.stg.shipgl.in",
        "vendor.stg.shipgl.in",
        "a.api.stg.shipgl.in",
        "v.api.stg.shipgl.in",
    )  # exactly the panel and API hosts; never a host from .env, never a wildcard
    with pytest.raises(ConfigError, match=r"apis\.franchise in config/root\.yaml"):
        s.api_url("franchise")
    with pytest.raises(ConfigError, match="unknown API 'warehouse'"):
        s.api_url("warehouse")


def test_a_new_panel_is_added_in_config_only(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path]
) -> None:
    stage(panels={"warehouse": "https://wh.stg.shipgl.in/"})
    s = init_settings(env_file(""), root_dir=repo_copy)
    assert s.panels == ("admin", "vendor", "franchise", "warehouse")
    assert s.panel_url("warehouse") == "https://wh.stg.shipgl.in"


def test_unknown_or_unset_panels_fail_clearly(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    s = init_settings(env_file("SG_ENV=staging\n"), root_dir=repo_copy)
    with pytest.raises(ConfigError, match="unknown panel 'warehouse'"):
        s.panel_url("warehouse")
    with pytest.raises(ConfigError, match=r"panels\.franchise in config/root\.yaml"):
        s.panel_url("franchise")


@pytest.mark.parametrize("url", ["admin.stg.shipgl.in", "ftp://admin.stg.shipgl.in", "https://"])
@pytest.mark.parametrize("kind", ["panels", "apis"])
def test_a_url_that_is_not_a_full_url_is_refused(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path], url: str, kind: str
) -> None:
    stage(**{kind: {"admin": url}})
    with pytest.raises(ConfigError, match="'admin' URL"):
        init_settings(env_file(""), root_dir=repo_copy)


@pytest.mark.parametrize(
    "change",
    [
        {"panels": {"admin": "https://admin.shipglobal.in"}},  # production
        {"panels": {"admin": "https://stg.shipgl.in.evil.com"}},  # ends like staging, is not
        {"panels": {"admin": "https://xstg.shipgl.in"}},  # a different domain that ends the same
        {"apis": {"vendor": "https://bhavya.v.api.shipglobal.in"}},  # production API
        {"apis": {"admin": "https://a.api.stg.shipgl.in.evil.com"}},  # ends like staging, is not
        {"apis": {"franchise": "https://api.shipgl.in"}},  # outside staging
        {"extra": ["cdn.shipglobal.in"]},  # production CDN
        {"extra": ["auth.stg.shipgl.in.evil.com"]},  # ends like staging, is not
        {"extra": ["*.stg.shipgl.in"]},  # a wildcard would allow every staging host
        {"domain": "shipgl.in"},  # a whole site as "staging"
        {"domain": "shipglobal.co.in"},  # 3 parts, but a whole site (two-part suffix), not staging
        {"domain": "*.stg.shipgl.in"},
    ],
)
def test_anything_off_staging_never_loads(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path], change: dict[str, object]
) -> None:
    from sgauto.core import SafetyViolationError  # noqa: PLC0415

    stage(**change)
    with pytest.raises(SafetyViolationError, match="staging"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_local_fake_apps_and_hosts_under_staging_are_fine(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path]
) -> None:
    stage(
        panels={"admin": "http://127.0.0.1:8080/admin", "vendor": "http://localhost:3000"},
        apis={"admin": "", "vendor": "https://bhavya.v.api.stg.shipgl.in"},
    )
    s = init_settings(env_file(""), root_dir=repo_copy)
    assert s.allowed_hosts == ("127.0.0.1", "localhost", "bhavya.v.api.stg.shipgl.in")


def test_actors_and_modules_may_only_use_known_panels(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    actors = repo_copy / "config" / "root.yaml"
    original = actors.read_text(encoding="utf-8")
    actors.write_text(original.replace("panel: vendor", "panel: vendr"), encoding="utf-8")
    with pytest.raises(ConfigError, match="actor 'vendor' uses unknown panel 'vendr'"):
        init_settings(env_file("SG_ENV=staging\n"), root_dir=repo_copy)
    actors.write_text(original, encoding="utf-8")
    module = repo_copy / "config" / "modules" / "services.yaml"
    module.write_text(
        module.read_text(encoding="utf-8").replace("panels: [admin, vendor]", "panels: [admin, shop]"),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match=r"module 'services' uses unknown panels \['shop'\]"):
        init_settings(env_file("SG_ENV=staging\n"), root_dir=repo_copy)


def test_panel_names_are_lower_snake_case(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    root = repo_copy / "config" / "root.yaml"
    root.write_text(
        root.read_text(encoding="utf-8").replace("      admin: ''", "      Admin: ''", 1),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="lower_snake_case"):
        init_settings(env_file("SG_ENV=staging\n"), root_dir=repo_copy)


@pytest.mark.parametrize("panel", ["smoke", "skip", "xfail", "combined", "ui"])
def test_a_panel_cannot_be_named_like_a_marker(
    repo_copy: Path, env_file: Callable[[str], Path], panel: str
) -> None:
    root = repo_copy / "config" / "root.yaml"
    root.write_text(
        root.read_text(encoding="utf-8").replace("vendor: ''", f"vendor: ''\n      {panel}: ''", 1),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="marker"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_a_panel_cannot_be_named_like_a_module(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    root = repo_copy / "config" / "root.yaml"
    root.write_text(
        root.read_text(encoding="utf-8").replace("vendor: ''", "vendor: ''\n      services: ''", 1),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="module"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_test_accounts_and_config_named_keys_are_secret(
    repo_copy: Path, env_file: Callable[[str], Path], actors: Callable[..., Path]
) -> None:
    """root.yaml test accounts (D-56) and the .env key agent.yaml names for its DSN are
    redacted like any password, whatever they are called."""
    from sgauto.core.observe import redact  # noqa: PLC0415

    actors(
        admin=[("fin.ops@acme-test.com", "Zq9-pw-77")],
        vendor=[("agent.a@acme-test.com", "Vq1-pw-88"), ("agent.b@acme-test.com", "Vq1-pw-88")],
    )
    agent = repo_copy / "config" / "agent.yaml"
    agent.write_text(
        agent.read_text(encoding="utf-8").replace("dsn_env: AGENT_MEMORY_DSN", "dsn_env: MEMORY_URL"),
        encoding="utf-8",
    )
    s = init_settings(
        env_file("MEMORY_URL=mysql://mem:Mpw-4411@db/agent_memory\nSG_RUN_ID=test-run-config\n"),
        root_dir=repo_copy,
    )
    text = redact(
        "login fin.ops@acme-test.com / Zq9-pw-77, agent.b@acme-test.com Vq1-pw-88,"
        " mysql://mem:Mpw-4411@db/agent_memory"
    )
    for leaked in ("fin.ops", "Zq9-pw-77", "agent.b", "Vq1-pw-88", "Mpw-4411"):
        assert leaked not in text, leaked
    assert "Zq9-pw-77" not in repr(s.actors)  # a password is never printed with the config
    assert "test-run-config" not in env.secret_values()  # ordinary keys stay readable


def test_an_account_not_filled_yet_fails_clearly_when_used(
    repo_copy: Path, env_file: Callable[[str], Path], actors: Callable[..., Path]
) -> None:
    from sgauto.core.browser.accounts import accounts_for  # noqa: PLC0415

    actors(admin=[("admin.one@acme-test.com", "")])
    s = init_settings(env_file(""), root_dir=repo_copy)  # loads: actors nobody uses must not block
    for actor in ("admin", "approver"):  # password missing / nothing filled at all
        with pytest.raises(ConfigError, match=f"actor '{actor}'.*not filled") as unfilled:
            accounts_for(actor, s)
        assert "admin.one" not in str(unfilled.value)


@pytest.mark.parametrize(
    ("logins", "message"),
    [
        (
            {
                "approver": [("Same.One@acme-test.com", "p-1111")],
                "admin": [("same.one@acme-test.com", "p-2222")],
            },
            "shares an account with 'admin'",
        ),
        ({"vendor": [("v1@acme-test.com", "p-1111"), ("V1@acme-test.com", "p-1111")]}, "same account twice"),
        ({"admin": [("a1@acme-test.com", "p-1111"), ("a2@acme-test.com", "p-1111")]}, "lease: true"),
    ],
)
def test_accounts_that_would_let_tests_pass_falsely_are_refused(
    repo_copy: Path,
    env_file: Callable[[str], Path],
    actors: Callable[..., Path],
    logins: dict[str, list[tuple[str, str]]],
    message: str,
) -> None:
    """Maker and checker on one account, one pool account twice (two tests share it), or a
    second account without a lease (which one logs in?)."""
    actors(**logins)
    with pytest.raises(ConfigError, match=message):
        init_settings(env_file(""), root_dir=repo_copy)


@pytest.mark.parametrize(
    ("anchor", "old_key"),
    [
        ("    role: superuser\n", "    user_env: ADMIN_USER\n"),  # .env accounts (before D-56)
        ("    role: superuser\n", "    login_route: /login\n"),  # login page: the module's routes
        ("    db_name: qa_1\n", "    allowed_hosts: ['*.stg.shipgl.in']\n"),  # hosts = panels + apis
    ],
)
def test_old_keys_are_refused_never_half_read(
    repo_copy: Path, env_file: Callable[[str], Path], anchor: str, old_key: str
) -> None:
    path = repo_copy / "config" / "root.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace(anchor, anchor + old_key, 1), encoding="utf-8")
    with pytest.raises(ConfigError, match=old_key.split(":", maxsplit=1)[0].strip()):
        init_settings(env_file(""), root_dir=repo_copy)


def test_api_names_are_lower_snake_case(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path]
) -> None:
    stage(apis={"Vendor-API": "https://v.api.stg.shipgl.in"})
    with pytest.raises(ConfigError, match="API names must be lower_snake_case"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_a_leftover_actors_yaml_is_refused(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    """Accounts moved into root.yaml (D-56): an old actors.yaml left behind would look used
    but never be read."""
    (repo_copy / "config" / "actors.yaml").write_text("actors: {}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"actors\.yaml.*root\.yaml"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_must_differ_from_names_a_real_actor(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    path = repo_copy / "config" / "root.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("must_differ_from: admin", "must_differ_from: admn"),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="unknown actor 'admn'"):
        init_settings(env_file(""), root_dir=repo_copy)


@pytest.mark.parametrize("name", ["skip", "slow", "xfail"])
def test_a_module_may_not_be_named_like_a_marker(
    repo_copy: Path, env_file: Callable[[str], Path], name: str
) -> None:
    """A hand-made config/modules/skip.yaml would silently skip that module's tests."""
    modules = repo_copy / "config" / "modules"
    text = (modules / "services.yaml").read_text(encoding="utf-8")
    (modules / f"{name}.yaml").write_text(
        text.replace("module: services", f"module: {name}"), encoding="utf-8"
    )
    with pytest.raises(ConfigError, match=name):
        init_settings(env_file(""), root_dir=repo_copy)


_FIRST_ACCOUNT = "    - email: ''\n      password: ''\n"  # the admin's, in the blank copy (repo_copy)


@pytest.mark.parametrize(
    "accounts",
    [
        '    - {email: "ops.lead@acme-test.com", password: 98765432}',  # a number, not a string
        '    - {email: "ops.lead@acme-test.com", password: "Pw-Zx99"}\n'  # two accounts, no lease
        '    - {email: "ops.two@acme-test.com", password: "Pw-Zx99"}',
        '    - {email: "ops.lead@acme-test.com", password: "Pw-Zx99"x}',  # broken YAML on the line
        '    - {email: "ops.lead@acme-test.com", password: "Pw-Zx99", pasword: "Pw-Zx99"}',  # typo key
        '    - {email: "ops.lead@acme-test.com", password: *Pw-Zx99}',  # unquoted: read as an alias
        '    - {email: "ops.lead@acme-test.com", password: !Pw-Zx99 x}',  # unquoted: read as a tag
        "    - {ops.lead@acme-test.com: Pw-Zx99}",  # the account written as a key
    ],
)
def test_a_config_mistake_never_prints_an_account_value(
    repo_copy: Path, env_file: Callable[[str], Path], accounts: str
) -> None:
    """root.yaml holds test accounts (D-56): an error names WHERE and WHAT is wrong, never the
    values, not even in the exception chain a traceback prints (pytest, Jenkins)."""
    import traceback  # noqa: PLC0415

    root = repo_copy / "config" / "root.yaml"
    text = root.read_text(encoding="utf-8")
    assert _FIRST_ACCOUNT in text
    root.write_text(text.replace(_FIRST_ACCOUNT, accounts + "\n", 1), encoding="utf-8")
    with pytest.raises(ConfigError) as error:
        init_settings(env_file(""), root_dir=repo_copy)
    shown = "".join(traceback.format_exception(error.value))
    for value in ("98765432", "Pw-Zx99", "ops.lead", "ops.two"):
        assert value not in shown, value
    assert "root.yaml" in shown and ("actors" in shown or "line" in shown)  # still says where


def test_extra_staging_hosts_a_panel_redirects_to_can_be_allowed(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path]
) -> None:
    """A panel may send the browser to another staging host (login, files): root.yaml
    `extra_hosts` allows exact hosts under staging_domain, nothing else (D-56)."""
    stage(apis={"admin": "", "vendor": ""}, extra=["Auth.stg.shipgl.in", "cdn.stg.shipgl.in"])
    s = init_settings(env_file(""), root_dir=repo_copy)
    assert s.allowed_hosts == ("auth.stg.shipgl.in", "cdn.stg.shipgl.in")


@pytest.mark.parametrize(
    "host", ["https://cdn.stg.shipgl.in", "cdn.stg.shipgl.in/files", "cdn.stg.shipgl.in:8443", ""]
)
def test_an_extra_host_must_be_a_bare_host(
    repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path], host: str
) -> None:
    stage(extra=[host])
    with pytest.raises(ConfigError, match=r"extra_hosts.*must be a bare host"):
        init_settings(env_file(""), root_dir=repo_copy)


def test_the_redis_password_is_secret_like_the_db_password(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """.env holds the DB and Redis credentials (D-56): both passwords are redacted everywhere."""
    from sgauto.core.observe import redact  # noqa: PLC0415

    init_settings(
        env_file("DB_PASSWORD=Db-Pw-4471\nREDIS_PASSWORD=Rd-Pw-9902\nREDIS_HOST=redis.stg.shipgl.in\n"),
        root_dir=repo_copy,
    )
    shown = redact("connect with Db-Pw-4471 and Rd-Pw-9902 to redis.stg.shipgl.in")
    assert "Db-Pw-4471" not in shown and "Rd-Pw-9902" not in shown
    assert "redis.stg.shipgl.in" in shown  # a host is not a secret: readable in errors


def test_unit_tests_never_see_the_real_urls_or_accounts(repo_copy: Path) -> None:
    """Filling root.yaml (D-56) must not change what unit tests see: repo_copy is blank."""
    from sgauto.core import read_yaml  # noqa: PLC0415

    real = read_yaml(Path(__file__).resolve().parents[3] / "config" / "root.yaml")
    assert any(real["environments"]["staging"]["apis"].values())  # the real file has URLs ...
    copy = read_yaml(repo_copy / "config" / "root.yaml")
    staging = copy["environments"]["staging"]
    assert not any(staging["panels"].values()) and not any(staging["apis"].values())  # ... the copy none
    assert staging["extra_hosts"] == []
    assert all(a == {"email": "", "password": ""} for x in copy["actors"].values() for a in x["accounts"])


@pytest.mark.parametrize("password", ["a", "ab", "abc"])
def test_a_password_too_short_to_hide_is_refused(
    password: str, repo_copy: Path, env_file: Callable[[str], Path], actors: Callable[..., Path]
) -> None:
    """Values under 4 characters are never redacted (they would blank ordinary words), so a
    root.yaml password that short is refused at load, without printing it."""
    actors(admin=[("admin.person@example.com", password)])
    with pytest.raises(ConfigError, match=r"admin.*password.*shorter than 4") as refused:
        init_settings(env_file(""), root_dir=repo_copy)
    assert f"'{password}'" not in str(refused.value)


@pytest.mark.parametrize(
    "url",
    [
        "https://qa:s3cret-pass@admin.stg.shipgl.in",
        "https://qa@admin.stg.shipgl.in",
        "qa:s3cret-pass@admin.stg.shipgl.in",  # not even a full URL: still never printed
        "admin.stg.shipgl.in/login?key=s3cret-pass",  # no scheme: the URL itself is never printed
    ],
)
def test_a_url_with_a_user_or_password_is_refused_and_never_printed(
    url: str, repo_copy: Path, env_file: Callable[[str], Path], stage: Callable[..., Path]
) -> None:
    stage(panels={"admin": url}, domain="stg.shipgl.in")
    with pytest.raises(ConfigError, match="panel 'admin'") as refused:
        init_settings(env_file(""), root_dir=repo_copy)
    assert "s3cret-pass" not in str(refused.value) and "qa" not in str(refused.value).replace("qa_", "")


@pytest.mark.parametrize(
    "password", ["admin", "Vendor", "franchise", "services", "approver", "regression", "tests"]
)
def test_a_password_that_is_a_framework_name_is_refused(
    password: str, repo_copy: Path, env_file: Callable[[str], Path], actors: Callable[..., Path]
) -> None:
    """Secrets are redacted by text: a password equal to a panel, API, actor, module or marker
    name would blank that name in every test id, path and report (`tests/ui/[secret]/...`)."""
    actors(admin=[("admin.person@example.com", password)])
    with pytest.raises(ConfigError) as refused:
        init_settings(env_file(""), root_dir=repo_copy)
    assert str(refused.value) == (  # a fixed text: the password itself is never in it
        "root.yaml actors: actor 'admin' account 1: password is a name the framework uses (a panel, "
        "API, actor, module or marker): hiding it would blank that name"
    )


def test_a_suite_never_retries_a_failed_test(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    """D-58: a bug that shows only on the first try would pass on a retry and look fixed. A
    failure is a failure: no suite may retry."""
    init_settings(env_file(""), root_dir=repo_copy)
    path = repo_copy / "config" / "suites" / "regression.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("retries: 0", "retries: 1"), encoding="utf-8")
    with pytest.raises(ConfigError, match=r"retries.*D-58"):
        load_suite("regression")


@pytest.mark.parametrize(
    ("said", "checked"),
    [({}, True), ({"db_verify_certificate": True}, True), ({"db_verify_certificate": False}, False)],
    ids=["not said", "on", "off"],
)
def test_the_db_certificate_is_checked_unless_root_yaml_says_no(
    said: dict[str, bool], checked: bool, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    path = repo_copy / "config" / "root.yaml"
    root = read_yaml(path)
    root["environments"]["staging"].pop("db_verify_certificate", None)
    root["environments"]["staging"].update(said)
    path.write_text(yaml.safe_dump(root, sort_keys=False), encoding="utf-8")
    init_settings(env_file("DB_HOST=db.stg\nDB_USER=reader\nDB_PASSWORD=pw-1234\n"), root_dir=repo_copy)
    db = settings().db
    assert db is not None and db.ssl and db.ssl_verify is checked


def _customers(repo_copy: Path, **lists: list[dict[str, str]]) -> None:
    """Franchise customers (records the franchise owner works on, never logins) in root.yaml."""
    from sgauto.core.config.loader import read_yaml  # noqa: PLC0415

    path = repo_copy / "config" / "root.yaml"
    data = read_yaml(path)
    for actor, customers in lists.items():
        data["actors"][actor]["customers"] = customers
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_franchise_customers_are_read_and_hidden_in_logs(
    repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """Customers never log in (the franchise owner does their KYC and orders): records under
    their owner, a primary and a secondary for order tests. Their emails are hidden like accounts."""
    from sgauto.core.observe import redact  # noqa: PLC0415

    _customers(
        repo_copy,
        franchise=[{"email": "cust.one@test-franchise.in"}, {"email": "cust.two@test-franchise.in"}],
    )
    init_settings(env_file(""), root_dir=repo_copy)
    customers = settings().actors.actors["franchise"].customers
    assert [c.email for c in customers] == ["cust.one@test-franchise.in", "cust.two@test-franchise.in"]
    assert "cust.one@test-franchise.in" not in redact("order for cust.one@test-franchise.in placed")


def test_customers_not_filled_yet_load(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    _customers(repo_copy, franchise=[{"email": ""}, {"email": ""}])
    init_settings(env_file(""), root_dir=repo_copy)
    assert len(settings().actors.actors["franchise"].customers) == 2


@pytest.mark.parametrize(
    ("lists", "message"),
    [
        (
            {"franchise": [{"email": "c@test-fr.in"}, {"email": "C@test-fr.in "}]},
            "actor 'franchise' lists the same customer twice",
        ),
        (
            {"franchise": [{"email": "c@test-fr.in"}], "vendor": [{"email": "c@test-fr.in"}]},
            "a customer belongs to one owner",
        ),
        # a wrong key is named by place only: a key under a customer may really be an email
        ({"franchise": [{"emial": "c@test-fr.in"}]}, r"customers\.0\.\(a key of this entry\)"),
    ],
    ids=["twice", "two owners", "typo"],
)
def test_customers_that_would_mix_data_are_refused(
    lists: dict[str, list[dict[str, str]]], message: str, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    _customers(repo_copy, **lists)
    with pytest.raises(ConfigError, match=message) as refused:
        init_settings(env_file(""), root_dir=repo_copy)
    assert "c@test-fr.in" not in str(refused.value).lower()


@pytest.mark.parametrize(
    "customer",
    [
        {"cust.x@shop-test.in": "primary"},  # the customer written as a key
        {"email": "cust.x@shop-test.in", "cust.x@shop-test.in": ""},  # an extra key that is an email
    ],
    ids=["as key", "extra key"],
)
def test_a_customer_mistake_never_prints_a_customer_value(
    customer: dict[str, str], repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """Customer emails are personal data like accounts: an error says where, never the value,
    not even as the place of the error (D-56)."""
    import traceback  # noqa: PLC0415

    _customers(repo_copy, franchise=[customer])
    with pytest.raises(ConfigError) as refused:
        init_settings(env_file(""), root_dir=repo_copy)
    shown = "".join(traceback.format_exception(refused.value))
    assert "cust.x" not in shown.lower()
    assert "actors.franchise.customers.0" in shown  # still says where


def test_a_customer_is_never_a_login_account(
    repo_copy: Path, env_file: Callable[[str], Path], actors: Callable[..., Path]
) -> None:
    actors(franchise=[("owner@test-fr.in", "owner-pw-1")])
    _customers(repo_copy, franchise=[{"email": "Owner@test-fr.in"}])
    with pytest.raises(ConfigError, match="actor 'franchise' customer 1 is also a login account") as refused:
        init_settings(env_file(""), root_dir=repo_copy)
    assert "owner@test-fr.in" not in str(refused.value).lower()


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ("DB_USER=Admin\n", "DB_USER"),
        ("BUILD_USER=vendor\n", "BUILD_USER"),
        ("SG_API_TOKENS=a1b2c3d4,tests\n", "SG_API_TOKENS"),
    ],
    ids=["db user is a panel", "jenkins user is a panel", "one of a list is a path word"],
)
def test_a_secret_setting_that_is_a_framework_name_is_refused(
    line: str, key: str, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """A secret setting (from .env or the machine's environment) equal to a panel, actor, module
    or marker name would blank that name in every test id, path and report: refused, naming the
    key only (the same rule as root.yaml passwords)."""
    with pytest.raises(ConfigError, match=f"{key} .*a name the framework uses") as refused:
        init_settings(env_file(line), root_dir=repo_copy)
    value = line.split("=", 1)[1].strip().split(",")[-1]
    assert value.lower() not in str(refused.value).lower().replace("framework", "")


@pytest.mark.parametrize(("line", "ok"), [("", True), ("DB_NAME=qa_1\n", True), ("DB_NAME=QA_2\n", False)])
def test_the_db_schema_comes_from_root_yaml_only(
    line: str, ok: bool, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    """root.yaml db_name is the one place (D-56: .env holds only DB credentials). A DB_NAME left
    in .env may only repeat it; a different one is refused, never used."""
    text = "DB_HOST=db.stg\nDB_USER=reader\nDB_PASSWORD=pw-1234\n" + line
    if ok:
        init_settings(env_file(text), root_dir=repo_copy)
        assert settings().db is not None and settings().db.name == "qa_1"  # type: ignore[union-attr]
    else:
        with pytest.raises(ConfigError, match=r"DB_NAME in \.env differs from root\.yaml db_name"):
            init_settings(env_file(text), root_dir=repo_copy)


@pytest.mark.parametrize(
    ("port", "ok"), [("", True), ("3307", True), ("0", False), ("65536", False), ("33o6", False)]
)
def test_the_db_port_is_a_real_port(
    port: str, ok: bool, repo_copy: Path, env_file: Callable[[str], Path]
) -> None:
    text = f"DB_HOST=db.stg\nDB_USER=reader\nDB_PASSWORD=pw-1234\nDB_PORT={port}\n"
    if ok:
        init_settings(env_file(text), root_dir=repo_copy)
        assert settings().db.port == int(port or 3306)  # type: ignore[union-attr]
    else:
        with pytest.raises(ConfigError, match="DB_PORT must be a port number"):
            init_settings(env_file(text), root_dir=repo_copy)
