"""The ONLY place that reads the process environment (ruff bans os.environ elsewhere).

Values come from a .env file (or a Jenkins secret file) merged with the real environment; the real
environment wins. Error messages name keys only, never values.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values

from sgauto.core.errors.errors import ConfigError

_values: dict[str, str] | None = None
_secret_keys: set[str] = set()  # keys config names for logins, passwords, DSNs (any spelling)
_config_secrets: set[str] = set()  # secret VALUES from config files (root.yaml account emails, passwords)


def load(env_file: Path | None = None) -> None:
    """Load once. `env_file` must exist if given; a missing default .env is fine."""
    global _values  # noqa: PLW0603 (process-wide singleton by design)
    _secret_keys.clear()  # named again by the config that is loaded with these values
    _config_secrets.clear()
    file_values: dict[str, str] = {}
    if env_file is not None:
        if not env_file.is_file():
            raise ConfigError(f"env file not found: {env_file}")
        file_values = {k: v for k, v in dotenv_values(env_file).items() if v is not None}
    _values = {**file_values, **os.environ}


def reset() -> None:
    """Forget loaded values (tests only)."""
    global _values  # noqa: PLW0603
    _values = None
    _secret_keys.clear()
    _config_secrets.clear()


def _all() -> dict[str, str]:
    if _values is None:
        load()
    assert _values is not None
    return _values


def get(name: str, default: str | None = None) -> str | None:
    """Value of `name`, or `default` when unset or empty."""
    value = _all().get(name, "")
    return value if value.strip() else default


def require(name: str) -> str:
    """Value of `name`; ConfigError (naming the key only) when unset or empty."""
    value = get(name)
    if value is None:
        raise ConfigError(f"required setting {name} is not set (add it to .env)")
    return value


def is_set(name: str) -> bool:
    return get(name) is not None


_SECRET_WORDS = ("PASSWORD", "TOKEN", "SECRET", "API_KEY", "DSN", "COOKIE", "_USERS", "_USER")
_MIN_SECRET_LEN = 4
MIN_SECRET_LEN = _MIN_SECRET_LEN  # shorter values are never redacted (they would blank ordinary words)


def mark_secret(*names: str) -> None:
    """Keys whose values are secret whatever they are called (agent.yaml `dsn_env`): the config
    loader names them."""
    _secret_keys.update(n for n in names if n)


def add_secret_values(*values: str) -> None:
    """Secret values that come from config files, not from .env (root.yaml test account
    emails and passwords, D-56): redacted like .env secrets. Too-short values are skipped."""
    _config_secrets.update(v.strip() for v in values if len(v.strip()) >= _MIN_SECRET_LEN)


def secret_values() -> list[str]:
    """Values that must never appear in logs, reports or agent prompts (passwords, tokens, the
    test account names ...): keys with a secret word in their name, and keys marked secret by
    the config. Longest first, so a redactor replaces whole values."""
    found = {v for values in secret_settings().values() for v in values}
    return sorted(found | _config_secrets, key=len, reverse=True)


def secret_settings() -> dict[str, set[str]]:
    """Secret key -> its redacted values: the whole value and each comma-separated part, when
    long enough (keys with a secret word in their name, and keys marked secret by the config)."""
    found: dict[str, set[str]] = {}
    for k, v in _all().items():
        if k in _secret_keys or any(word in k.upper() for word in _SECRET_WORDS):
            values = {v.strip(), *(p.strip() for p in v.split(","))}
            if kept := {x for x in values if len(x) >= _MIN_SECRET_LEN}:
                found[k] = kept
    return found


def export(name: str, value: str) -> None:
    """Set a NON-secret value for this process and the worker processes it starts (e.g. SG_RUN_ID)."""
    os.environ[name] = value
    if _values is not None:
        _values[name] = value
