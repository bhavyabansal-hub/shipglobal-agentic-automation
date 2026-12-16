"""Config loader and the environment reader."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from sgauto.core import Browser, ConfigError, init_settings, load_suite, settings
from sgauto.core.config import env

FULL_ENV = """
SG_ENV=staging
ALLOWED_HOSTS=admin.stg.example.com, Vendor.stg.example.com
ADMIN_URL=https://admin.stg.example.com/
VENDOR_URL=https://vendor.stg.example.com
BROWSER=firefox
HEADLESS=false
DB_HOST=db.example.com
DB_USER=reader
DB_PASSWORD=very-secret-value
"""


def test_real_config_loads_with_an_empty_env(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    s = init_settings(env_file("SG_ENV=staging\n"), root_dir=repo_copy)
    assert s.environment == "staging"
    assert s.browser is Browser.CHROMIUM
    assert s.allowed_hosts == ()
    assert s.db is None
    assert "services" in s.modules
    assert s.modules["services"].scripts == "none"
    assert s.setup_for("services") == "ui"  # module says null -> default from root.yaml
    assert s.agent.model == "claude-opus-5-5"


def test_env_values_are_parsed(repo_copy: Path, env_file: Callable[[str], Path]) -> None:
    s = init_settings(env_file(FULL_ENV), root_dir=repo_copy)
    assert s.allowed_hosts == ("admin.stg.example.com", "vendor.stg.example.com")
    assert s.admin_url == "https://admin.stg.example.com"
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
        ("ADMIN_URL=admin.example.com\n", "ADMIN_URL"),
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
