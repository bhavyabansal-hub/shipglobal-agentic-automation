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


def load(env_file: Path | None = None) -> None:
    """Load once. `env_file` must exist if given; a missing default .env is fine."""
    global _values  # noqa: PLW0603 (process-wide singleton by design)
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
