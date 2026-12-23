"""Load and validate config ONCE per process.

Order (config-reference.md): root.yaml (panels, APIs, URLs, actors) -> modules/*.yaml
(one settings file per module) -> agent.yaml -> .env (DB credentials; or --env-file) ->
command-line overrides. A suite is loaded on
demand with load_suite().
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, SecretStr, ValidationError

from sgauto.core.config import env
from sgauto.core.config.models import (
    RESERVED_MARKERS,
    ActorsConfig,
    AgentConfig,
    DbSettings,
    Environment,
    ModuleConfig,
    RootConfig,
    Suite,
    Timing,
)
from sgauto.core.constants.enums import Browser, BrowserMode
from sgauto.core.errors.errors import ConfigError, SafetyViolationError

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
    allowed_hosts: tuple[str, ...]  # exactly the hosts of the panel and API URLs of root.yaml (D-56)
    panel_urls: dict[str, str | None]  # every panel of root.yaml -> its UI base URL (None = not set)
    api_urls: dict[str, str | None]  # every API of root.yaml -> its base URL (None = not set)
    db: DbSettings | None
    overrides: dict[str, str] = field(default_factory=dict)
    update_baselines: bool = False  # SG_UPDATE_BASELINES: this run rewrites visual baselines

    @property
    def config_dir(self) -> Path:
        return self.root_dir / "config"

    @property
    def timing(self) -> Timing:
        """How the framework waits and looks, in ms (root.yaml defaults.timing_ms)."""
        return self.root.defaults.timing_ms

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
            raise ConfigError(
                f"no URL for the {panel} panel yet (set environments.{self.environment}.panels.{panel} "
                "in config/root.yaml)"
            )
        return url

    @property
    def apis(self) -> tuple[str, ...]:
        """The product's APIs, from root.yaml (D-56)."""
        return tuple(self.api_urls)

    def api_url(self, api: str) -> str:
        """The base URL of an API; ConfigError when the API is unknown or its URL is not set."""
        if api not in self.api_urls:
            raise ConfigError(f"unknown API '{api}' (apis in root.yaml: {', '.join(self.apis)})")
        url = self.api_urls[api]
        if url is None:
            raise ConfigError(
                f"no URL for the {api} API yet "
                f"(set environments.{self.environment}.apis.{api} in config/root.yaml)"
            )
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


def read_yaml(path: Path) -> Any:
    """THE reader of config YAML (root.yaml holds test accounts, D-56). A mistake gives the file,
    line and column only: never PyYAML's text, which can quote the line or a value (an unquoted
    `*password` is read as an alias and named in the error). `from None`: no chained error."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigError(f"config file missing: {path.name}") from None
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark is not None else ""
        raise ConfigError(
            f"invalid YAML in {path.name}{where} (check the quotes on that line: a password or "
            "email starting with * ! & or containing : # { } must be in quotes)"
        ) from None


def _where(loc: tuple[int | str, ...]) -> str:
    """An error's place in the file, cut at an account or a customer: anything below one (e.g. a
    key that is really an email) is a value, never printed."""
    parts = [str(p) for p in loc]
    personal = next((p for p in parts if p in _PERSONAL_LISTS), None)
    if personal is not None:
        cut = parts.index(personal) + _ENTRY_DEPTH
        if len(parts) > cut:
            parts = [*parts[:cut], "(a key of this entry)"]
    return ".".join(parts) or "(file)"


def _parse[M: BaseModel](model: type[M], path: Path) -> M:
    """Config errors name where and what, never the value (root.yaml holds test accounts, D-56);
    `from None`: no chained pydantic error with the values in a printed traceback either."""
    try:
        return model.model_validate(read_yaml(path))
    except ValidationError as exc:
        problems = [
            f"  {_where(error['loc'])}: {error['msg']}"
            for error in exc.errors(include_input=False, include_url=False)
        ]
        raise ConfigError(f"{path.name} is invalid:\n" + "\n".join(problems)) from None


def _parse_bool(name: str, raw: str) -> bool:
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ConfigError(f"{name} must be true or false")


_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1"})  # local fake apps / a local build: never production
_MIN_DOMAIN_PARTS = 3  # stg.shipgl.in: a staging subdomain, never a whole site (shipgl.in)
_PATH_WORDS = ("test", "tests", "sgauto")  # in every test id and path
# lists of personal data under an actor (root.yaml, D-56): nothing below an entry is ever printed
_DB_PORT = 3306  # MySQL's own port, when .env names none
_MAX_PORT = 65535
_PERSONAL_LISTS = frozenset({"accounts", "customers"})
_ENTRY_DEPTH = 2  # actors.<actor>.accounts.<n>: an entry is 2 places below its list name
# a part count alone lets a whole site under a two-part suffix pass (shipglobal.co.in): the
# domain must also name staging in one of its labels
_STAGING_LABELS = frozenset({"stg", "staging"})


def _on_staging(host: str, domain: str) -> bool:
    host = host.lower()
    return host in _LOCAL_HOSTS or host == domain or host.endswith("." + domain)


def _staging_domain(name: str, env_cfg: Environment) -> str:
    domain = env_cfg.staging_domain.strip().lower()
    labels = [p for p in domain.split(".") if p]
    if domain.startswith("*") or len(labels) < _MIN_DOMAIN_PARTS or not _STAGING_LABELS & set(labels):
        raise SafetyViolationError(
            f"root.yaml {name}: staging_domain '{env_cfg.staging_domain}' must be a staging subdomain "
            "such as stg.shipgl.in (3 parts or more, one of them stg or staging), never a whole site"
        )
    return domain


def _urls(name: str, env_cfg: Environment, kind: str, raw_urls: dict[str, str]) -> dict[str, str | None]:
    """root.yaml panel or API URLs: full http(s) URLs (ConfigError) on staging
    (SafetyViolationError: a typo or a production URL never loads). "" -> None (not known yet)."""
    domain = _staging_domain(name, env_cfg)
    urls: dict[str, str | None] = {}
    for key, raw in raw_urls.items():
        url = raw.strip().rstrip("/")
        if not url:
            urls[key] = None  # not known yet: fails when a test uses it
            continue
        parts = urlsplit(url)
        if "@" in parts.netloc or "@" in url.split("/", 1)[0]:  # never printed: it holds a login
            raise ConfigError(
                f"root.yaml {name}: {kind} '{key}' URL must not hold a user or password (staging only, "
                "no login in a URL)"
            )
        if parts.scheme not in ("http", "https") or not parts.hostname:  # the URL is never printed
            raise ConfigError(f"root.yaml {name}: {kind} '{key}' URL must be a full http(s) URL")
        if not _on_staging(parts.hostname, domain):
            raise SafetyViolationError(
                f"root.yaml {name}: {kind} '{key}' host {parts.hostname} is not under staging_domain "
                f"{domain} (staging only)"
            )
        urls[key] = url
    return urls


_BARE_HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*")


def _extra_hosts(name: str, env_cfg: Environment) -> list[str]:
    """root.yaml extra_hosts: exact staging hosts (no scheme, path, port or wildcard), each under
    staging_domain (SafetyViolationError otherwise: a wildcard or a production host never loads)."""
    domain = _staging_domain(name, env_cfg)
    hosts = []
    for raw in env_cfg.extra_hosts:
        host = raw.strip().lower()
        if "*" in host:
            raise SafetyViolationError(f"root.yaml {name}: extra_hosts '{raw}': no wildcards (staging only)")
        if not _BARE_HOST.fullmatch(host):
            raise ConfigError(
                f"root.yaml {name}: extra_hosts '{raw}' must be a bare host such as cdn.stg.shipgl.in"
            )
        if not _on_staging(host, domain):
            raise SafetyViolationError(
                f"root.yaml {name}: extra_hosts '{raw}' is not under staging_domain {domain} (staging only)"
            )
        hosts.append(host)
    return hosts


def _allowed_hosts(*url_maps: dict[str, str | None], extra: list[str]) -> tuple[str, ...]:
    """The hosts tests may open: exactly the hosts of the panel and API URLs, then extra_hosts
    (all checked to be on staging); never a wildcard, never anything from .env."""
    hosts = [urlsplit(url).hostname or "" for urls in url_maps for url in urls.values() if url]
    return tuple(dict.fromkeys(h.lower() for h in [*hosts, *extra] if h))


def _db(env_cfg: Environment) -> DbSettings | None:
    if not env.is_set("DB_HOST"):
        return None
    port_raw = env.get("DB_PORT") or str(_DB_PORT)
    if not port_raw.isdigit() or not 1 <= int(port_raw) <= _MAX_PORT:
        raise ConfigError(f"DB_PORT must be a port number (1-{_MAX_PORT})")
    named = env.get("DB_NAME")  # root.yaml is the one place (D-56); an old .env may repeat it
    if named is not None and named.strip() != env_cfg.db_name:
        raise ConfigError("DB_NAME in .env differs from root.yaml db_name: remove it from .env")
    return DbSettings(
        host=env.require("DB_HOST"),
        port=int(port_raw),
        name=env_cfg.db_name,
        user=env.require("DB_USER"),
        password=SecretStr(env.require("DB_PASSWORD")),
        ssl=_parse_bool("DB_SSL", ssl_raw) if (ssl_raw := env.get("DB_SSL")) else True,  # TLS unless said
        ssl_verify=env_cfg.db_verify_certificate,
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


def _check_accounts(actors: ActorsConfig, names: frozenset[str]) -> None:
    """root.yaml actors (D-56): a pool never lists one account twice (two tests would share
    it), and `must_differ_from` names a real actor that never shares an account with this one
    (maker / checker). Emails are never printed. A password is long enough to be redacted and
    is no name the framework uses (redaction would blank that name in every id, path, report)."""
    for name, actor in actors.actors.items():
        for n, login in enumerate(actor.accounts, start=1):
            if 0 < len(login.password.get_secret_value().strip()) < env.MIN_SECRET_LEN:
                raise ConfigError(
                    f"root.yaml actors: actor '{name}' account {n}: password shorter than "
                    f"{env.MIN_SECRET_LEN} characters (it could not be hidden in logs and reports)"
                )
            if login.password.get_secret_value().strip().lower() in names:
                raise ConfigError(
                    f"root.yaml actors: actor '{name}' account {n}: password is a name the framework "
                    "uses (a panel, API, actor, module or marker): hiding it would blank that name"
                )
        emails = [a.email.strip().lower() for a in actor.accounts if a.email.strip()]
        if len(emails) != len(set(emails)):
            raise ConfigError(f"root.yaml actors: actor '{name}' lists the same account twice")
        other = actor.must_differ_from
        if other is None:
            continue
        if other not in actors.actors or other == name:
            raise ConfigError(f"root.yaml actors: actor '{name}' must_differ_from unknown actor '{other}'")
        theirs = {a.email.strip().lower() for a in actors.actors[other].accounts if a.email.strip()}
        if theirs & set(emails):
            raise ConfigError(
                f"root.yaml actors: actor '{name}' shares an account with '{other}' (must_differ_from): "
                "a maker / checker test would pass on one account"
            )


def _check_customers(actors: ActorsConfig) -> None:
    """Customers (records, not logins): each listed once, under one owner only (owners' data is
    kept apart), and never a login account. Emails are never printed."""
    logins = {a.email.strip().lower() for actor in actors.actors.values() for a in actor.accounts}
    owner: dict[str, str] = {}
    for name, actor in actors.actors.items():
        for n, customer in enumerate(actor.customers, start=1):
            email = customer.email.strip().lower()
            if not email:
                continue
            if email in logins:
                raise ConfigError(f"root.yaml actors: actor '{name}' customer {n} is also a login account")
            if owner.get(email) == name:
                raise ConfigError(f"root.yaml actors: actor '{name}' lists the same customer twice")
            if email in owner:
                raise ConfigError(
                    f"root.yaml actors: actor '{name}' customer {n} is also under '{owner[email]}': "
                    "a customer belongs to one owner"
                )
            owner[email] = name


def _check_secret_settings(names: frozenset[str]) -> None:
    """A secret setting (.env or the machine's environment, e.g. Jenkins BUILD_USER) that is a
    name the framework uses would blank that name in every id, path and report: refused, naming
    the key only (the same rule as root.yaml passwords)."""
    for key, values in sorted(env.secret_settings().items()):
        if any(v.lower() in names for v in values):
            raise ConfigError(
                f"setting {key} (.env or environment) is a name the framework uses (a panel, API, "
                "actor, module or marker): hiding it would blank that name; change or unset it"
            )


def _framework_names(
    root_cfg: RootConfig, actors: ActorsConfig, modules: dict[str, ModuleConfig]
) -> frozenset[str]:
    """Names that appear in test ids, paths and reports: never usable as a secret."""
    panels = {p for e in root_cfg.environments.values() for p in (*e.panels, *e.apis)}
    return frozenset(n.lower() for n in (*panels, *actors.actors, *modules, *RESERVED_MARKERS, *_PATH_WORDS))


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

    if (config_dir / "actors.yaml").exists():  # D-56: an old file would look used, never be read
        raise ConfigError(
            "config/actors.yaml is no longer read: its actors moved into config/root.yaml (D-56); delete it"
        )
    actors = ActorsConfig(actors=root_cfg.actors)
    agent = _parse(AgentConfig, config_dir / "agent.yaml")
    modules = _modules(config_dir)
    names = _framework_names(root_cfg, actors, modules)
    _check_accounts(actors, names)
    _check_customers(actors)
    env.mark_secret(agent.memory.dsn_env)
    _check_secret_settings(names)
    env.add_secret_values(  # test accounts are redacted in logs, reports and prompts like .env secrets
        *(
            v
            for a in actors.actors.values()
            for login in a.accounts
            for v in (login.email, login.password.get_secret_value())
        ),
        *(c.email for a in actors.actors.values() for c in a.customers),
    )
    _check_panels(tuple(env_cfg.panels), actors, modules)
    panel_urls = _urls(environment, env_cfg, "panel", env_cfg.panels)
    api_urls = _urls(environment, env_cfg, "API", env_cfg.apis)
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
        allowed_hosts=_allowed_hosts(panel_urls, api_urls, extra=_extra_hosts(environment, env_cfg)),
        panel_urls=panel_urls,
        api_urls=api_urls,
        db=_db(env_cfg),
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
