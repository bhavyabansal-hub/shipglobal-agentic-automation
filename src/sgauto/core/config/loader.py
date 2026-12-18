"""Load and validate config ONCE per process.

Order (config-reference.md): root.yaml -> actors.yaml -> modules/*.yaml (one settings file per
module) -> agent.yaml -> .env (or --env-file) -> command-line overrides. A suite is loaded on
demand with load_suite().
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, SecretStr, ValidationError

from sgauto.core.config import env
from sgauto.core.config.models import (
    RESERVED_MARKERS,
    ActorsConfig,
    AgentConfig,
    DbSettings,
    ModuleConfig,
    RootConfig,
    Suite,
)
from sgauto.core.constants.enums import Browser, BrowserMode
from sgauto.core.errors.errors import ConfigError

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Settings:
    """Everything a run needs, typed. Secrets are SecretStr and never printed."""

    root_dir: Path
    environment: str
    root: RootConfig
    actors: ActorsConfig
    modules: dict[str, ModuleConfig]
    agent: AgentConfig
    browser: Browser
    headless: bool
    browser_mode: BrowserMode
    cdp_url: str | None  # attach mode only: local Chrome started with --remote-debugging-port
    shard: tuple[int, int]  # (index, count), 1-based; (1, 1) = not sharded (D-42)
    allowed_hosts: tuple[str, ...]
    panel_urls: dict[str, str | None]  # every panel of root.yaml -> its base URL (None = not set)
    db: DbSettings | None
    overrides: dict[str, str] = field(default_factory=dict)
    update_baselines: bool = False  # SG_UPDATE_BASELINES: this run rewrites visual baselines

    @property
    def config_dir(self) -> Path:
        return self.root_dir / "config"

    def is_set(self, name: str) -> bool:
        """Is this .env key set (non-empty)? For preflight checks: names only, never values."""
        return env.is_set(name)

    def env_value(self, name: str) -> str | None:
        """A raw .env value for upper layers that need one (e.g. the agent's memory DSN).
        May be secret: never log or print it."""
        return env.get(name)

    @property
    def panels(self) -> tuple[str, ...]:
        """The product's panels, from root.yaml (D-54)."""
        return tuple(self.panel_urls)

    def panel_url(self, panel: str) -> str:
        """The base URL of a panel; ConfigError when the panel is unknown or its URL is not set."""
        if panel not in self.panel_urls:
            raise ConfigError(f"unknown panel '{panel}' (panels in root.yaml: {', '.join(self.panels)})")
        url = self.panel_urls[panel]
        if url is None:
            env_name = self.root.environments[self.environment].panels[panel]
            raise ConfigError(f"no URL for the {panel} panel (set {env_name} in .env)")
        return url

    def setup_for(self, module: str) -> str:
        """'ui' or 'api': the module's own choice, else the default from root.yaml."""
        return self.modules[module].setup or self.root.defaults.setup


_settings: Settings | None = None


def find_root(start: Path | None = None) -> Path:
    """The repo root: SG_ROOT if set, else the first folder upward holding config/root.yaml."""
    explicit = env.get("SG_ROOT")
    if explicit:
        root = Path(explicit)
        if not (root / "config" / "root.yaml").is_file():
            raise ConfigError("SG_ROOT does not contain config/root.yaml")
        return root
    candidates = [start or Path.cwd(), Path(__file__).resolve()]
    for candidate in candidates:
        for folder in [candidate, *candidate.parents]:
            if (folder / "config" / "root.yaml").is_file():
                return folder
    raise ConfigError("cannot find the repo root (no config/root.yaml above the current folder)")


def _read_yaml(path: Path) -> object:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"config file missing: {path.name}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path.name}: {exc}") from exc


def _parse[M: BaseModel](model: type[M], path: Path) -> M:
    try:
        return model.model_validate(_read_yaml(path))
    except ValidationError as exc:
        raise ConfigError(f"{path.name} is invalid:\n{exc}") from exc


def _parse_bool(name: str, raw: str) -> bool:
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ConfigError(f"{name} must be true or false")


def _hosts(raw: str | None) -> tuple[str, ...]:
    if raw is None:
        return ()
    return tuple(h.strip().lower() for h in raw.split(",") if h.strip())


def _url(name: str) -> str | None:
    value = env.get(name)
    if value is None:
        return None
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ConfigError(f"{name} must be a full http(s) URL")
    return value.rstrip("/")


def _db(default_name: str) -> DbSettings | None:
    if not env.is_set("DB_HOST"):
        return None
    port_raw = env.get("DB_PORT", "3306") or "3306"
    if not port_raw.isdigit():
        raise ConfigError("DB_PORT must be a number")
    return DbSettings(
        host=env.require("DB_HOST"),
        port=int(port_raw),
        name=env.get("DB_NAME", default_name) or default_name,
        user=env.require("DB_USER"),
        password=SecretStr(env.require("DB_PASSWORD")),
        ssl=_parse_bool("DB_SSL", env.get("DB_SSL", "true") or "true"),
        ssl_ca=env.get("DB_SSL_CA") or None,
    )


def _modules(config_dir: Path) -> dict[str, ModuleConfig]:
    """Every config/modules/<module>.yaml (files starting with '_' are templates)."""
    modules: dict[str, ModuleConfig] = {}
    for path in sorted((config_dir / "modules").glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        module = _parse(ModuleConfig, path)
        if module.module in RESERVED_MARKERS:  # its marker would mean "skip" / "slow" ... for pytest
            raise ConfigError(f"modules/{path.name}: '{module.module}' is a reserved marker name")
        if module.module != path.stem:
            raise ConfigError(
                f"modules/{path.name} says module '{module.module}'; it must match the file name"
            )
        modules[module.module] = module
    for module in modules.values():
        missing = set(module.depends_on) - set(modules)
        if missing:
            raise ConfigError(f"module '{module.module}' depends on unknown modules {sorted(missing)}")
    return modules


def _check_panels(panels: tuple[str, ...], actors: ActorsConfig, modules: dict[str, ModuleConfig]) -> None:
    """Actors and modules may only name panels that root.yaml defines (D-54), and no panel may
    share a module's name (one pytest marker would select both)."""
    known = ", ".join(panels)
    if clash := sorted(set(panels) & set(modules)):
        raise ConfigError(f"panels {clash} have the name of a module in config/modules/: rename one")
    for name, actor in actors.actors.items():
        if actor.panel not in panels:
            raise ConfigError(
                f"actor '{name}' uses unknown panel '{actor.panel}' (panels in root.yaml: {known})"
            )
    for module in modules.values():
        unknown = sorted(set(module.panels) - set(panels))
        if unknown:
            raise ConfigError(
                f"module '{module.module}' uses unknown panels {unknown} (panels in root.yaml: {known})"
            )


def init_settings(env_file: Path | None = None, *, root_dir: Path | None = None) -> Settings:
    """Load everything now (CLI calls this with --env-file). Later calls to settings() reuse it."""
    global _settings  # noqa: PLW0603 (process-wide singleton by design)
    root = root_dir or find_root()
    default_env = root / ".env"
    env.load(env_file if env_file is not None else (default_env if default_env.is_file() else None))

    config_dir = root / "config"
    root_cfg = _parse(RootConfig, config_dir / "root.yaml")
    environment = env.get("SG_ENV", root_cfg.defaults.environment) or root_cfg.defaults.environment
    if environment not in root_cfg.environments:
        raise ConfigError(f"SG_ENV '{environment}' is not defined in root.yaml")
    env_cfg = root_cfg.environments[environment]

    browser_raw = env.get("BROWSER", root_cfg.defaults.browser.value) or root_cfg.defaults.browser.value
    try:
        browser = Browser(browser_raw)
    except ValueError as exc:
        raise ConfigError(f"BROWSER must be one of {[b.value for b in Browser]}") from exc
    headless_raw = env.get("HEADLESS")
    mode_raw = env.get("BROWSER_MODE", BrowserMode.FRESH.value) or BrowserMode.FRESH.value
    try:
        browser_mode = BrowserMode(mode_raw)
    except ValueError as exc:
        raise ConfigError(f"BROWSER_MODE must be one of {[m.value for m in BrowserMode]}") from exc

    actors = _parse(ActorsConfig, config_dir / "actors.yaml")
    agent = _parse(AgentConfig, config_dir / "agent.yaml")
    env.mark_secret(
        *(name for a in actors.actors.values() for name in (a.user_env, a.pool_env, a.password_env) if name),
        agent.memory.dsn_env,
    )
    modules = _modules(config_dir)
    _check_panels(tuple(env_cfg.panels), actors, modules)
    _settings = Settings(
        root_dir=root,
        environment=environment,
        root=root_cfg,
        actors=actors,
        modules=modules,
        agent=agent,
        browser=browser,
        headless=root_cfg.defaults.headless
        if headless_raw is None
        else _parse_bool("HEADLESS", headless_raw),
        browser_mode=browser_mode,
        cdp_url=_cdp_url(env.get("CDP_URL")),
        shard=_shard(env.get("SG_SHARD")),
        allowed_hosts=_hosts(env.get(env_cfg.allowed_hosts_env)),
        panel_urls={panel: _url(name) for panel, name in env_cfg.panels.items()},
        db=_db(env_cfg.db_name),
        update_baselines=_parse_bool(
            "SG_UPDATE_BASELINES", env.get("SG_UPDATE_BASELINES", "false") or "false"
        ),
    )
    return _settings


def _cdp_url(raw: str | None) -> str | None:
    """Attach mode may only connect to a Chrome on THIS machine."""
    if raw is None:
        return None
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "ws") or parts.hostname not in ("127.0.0.1", "localhost"):
        raise ConfigError("CDP_URL must point to this machine, e.g. http://127.0.0.1:9222")
    return raw


def _shard(raw: str | None) -> tuple[int, int]:
    if raw is None:
        return (1, 1)
    index, _, count = raw.partition("/")
    if not (index.isdigit() and count.isdigit()) or not 1 <= int(index) <= int(count):
        raise ConfigError("SG_SHARD must look like 2/4 (this shard / number of shards)")
    return (int(index), int(count))


def settings() -> Settings:
    """The loaded settings (loads with defaults on first use)."""
    return _settings if _settings is not None else init_settings()


def reset_settings() -> None:
    """Forget loaded settings and environment (tests only)."""
    global _settings  # noqa: PLW0603
    _settings = None
    env.reset()


def load_suite(name: str) -> Suite:
    """Load config/suites/<name>.yaml."""
    path = settings().config_dir / "suites" / f"{name}.yaml"
    if not path.is_file():
        raise ConfigError(f"unknown suite '{name}' (no config/suites/{name}.yaml)")
    suite = _parse(Suite, path)
    if suite.name != name:
        raise ConfigError(f"suites/{name}.yaml has name '{suite.name}'")
    return suite
