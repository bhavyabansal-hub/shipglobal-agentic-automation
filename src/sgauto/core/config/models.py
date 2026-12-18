"""Pydantic models for every YAML file in config/. Unknown keys are rejected (extra="forbid"),
so a typo in config fails at start-up instead of being silently ignored.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from sgauto.core.constants.enums import Browser, Level

_WEIGHT_TOLERANCE = 1e-6


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --- root.yaml ----------------------------------------------------------------------------------


class Viewport(Strict):
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class Timeouts(Strict):
    action: int = Field(gt=0)
    navigation: int = Field(gt=0)
    toast: int = Field(gt=0)
    dialog: int = Field(gt=0)


class DbLimits(Strict):
    """Read-only DB engine limits (db-access.md layer 6)."""

    pool_size: int = Field(ge=1, le=10)
    connect_timeout_s: int = Field(ge=1)
    query_timeout_s: int = Field(ge=1)
    max_rows: int = Field(ge=1)
    idle_s: int = Field(ge=1)  # an idle connection older than this is pinged before reuse


class SessionLimits(Strict):
    """Browser sessions, logins and account leases (actors-and-sessions.md)."""

    chromium_channel: Literal["chrome", "msedge"] | None  # installed browser; None = Playwright's own
    auth_max_age_h: float = Field(gt=0)  # saved logins older than this are not reused
    lease_wait_s: float = Field(gt=0)  # how long a test waits for a free pooled account
    observer_events: int = Field(ge=10)  # recent browser events kept per actor


class Defaults(Strict):
    environment: str
    browser: Browser
    headless: bool
    setup: Literal["ui", "api"]  # how prerequisite data is prepared (D-22)
    viewport: Viewport
    server_timezone: str
    timeouts_ms: Timeouts
    db: DbLimits
    session: SessionLimits


PANEL_NAME = r"^[a-z][a-z0-9_]*$"
# Marker names a panel or module may never take: the framework's own markers (pyproject.toml) and
# pytest's built-in ones (a module named `skip` would silently skip all its tests).
RESERVED_MARKERS = frozenset(
    {
        "smoke", "sanity", "regression", "ui", "api", "combined", "slow", "visual", "known_bug",
        "destructive_staging", "tcms",
        "skip", "skipif", "xfail", "parametrize", "usefixtures", "filterwarnings",
    }
)  # fmt: skip


class Environment(Strict):
    # panel name -> env var with its base URL (D-54), e.g. {"admin": "ADMIN_URL"}
    panels: dict[str, str] = Field(min_length=1)
    allowed_hosts_env: str
    db_name: str
    read_only_db: Literal[True]  # the product DB is always read-only


class RootConfig(Strict):
    defaults: Defaults
    environments: dict[str, Environment]

    @model_validator(mode="after")
    def _default_environment_exists(self) -> RootConfig:
        if self.defaults.environment not in self.environments:
            raise ValueError(f"defaults.environment '{self.defaults.environment}' is not defined")
        for name, environment in self.environments.items():
            bad = [p for p in environment.panels if not re.fullmatch(PANEL_NAME, p)]
            if bad:
                raise ValueError(f"environment '{name}': panel names must be lower_snake_case, got {bad}")
            if taken := sorted(set(environment.panels) & RESERVED_MARKERS):
                raise ValueError(
                    f"environment '{name}': panels {taken} are taken by a marker of the framework"
                )
        return self


# --- actors.yaml --------------------------------------------------------------------------------


class Actor(Strict):
    panel: str
    login_route: str
    password_env: str
    user_env: str | None = None
    pool_env: str | None = None
    lease: bool = False
    note: str = ""

    @model_validator(mode="after")
    def _one_account_source(self) -> Actor:
        if (self.user_env is None) == (self.pool_env is None):
            raise ValueError("an actor needs exactly one of user_env or pool_env")
        if self.lease and self.pool_env is None:
            raise ValueError("lease: true needs pool_env")
        return self


class ActorsConfig(Strict):
    actors: dict[str, Actor]


# --- modules/<module>.yaml: settings of one module (test cases are the tests, D-51) ------------


class ModuleConfig(Strict):
    """config/modules/<module>.yaml. The file name must equal `module`."""

    module: str
    enabled: bool
    status: str = ""
    scripts: Literal["none", "draft", "ready"] = "none"  # D-45: none -> agent bootstrap + build
    panels: list[str] = Field(min_length=1)
    owners: list[str] = []
    depends_on: list[str] = []
    setup: Literal["ui", "api"] | None = None  # None = defaults.setup from root.yaml
    # Free-form values the module's own code reads (amounts, limits ...): each module has its own keys.
    settings: dict[str, Any] = {}


# --- suites/<name>.yaml ------------------------------------------------------------------------


class Suite(Strict):
    name: str
    include_markers: list[str]
    exclude_markers: list[str]
    browsers: list[Browser] = Field(min_length=1)
    workers: int = Field(ge=1)
    retries: int = Field(ge=0)
    timeout_minutes: int = Field(gt=0)
    agent: bool


# --- agent.yaml ---------------------------------------------------------------------------------

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Place(Strict):
    max_level: Level
    human: list[Literal["terminal", "browser_panel", "tcms"]]


class AgentBudgets(Strict):
    claude_turns_per_trouble: int = Field(gt=0)
    minutes_per_trouble: int = Field(gt=0)
    troubles_per_test: int = Field(gt=0)
    heal_attempts_per_element: int = Field(gt=0)
    claude_calls_per_run: int = Field(gt=0)
    cost_usd_per_run: float = Field(gt=0)
    explore_steps_per_task: int = Field(gt=0)
    explore_minutes_per_task: int = Field(gt=0)
    conditions_per_page: int = Field(gt=0)
    parallel_browsers: int = Field(gt=0)
    fix_branches_per_run: int = Field(ge=0)
    human_answer_minutes: int = Field(gt=0)


class HealingWeights(Strict):
    role: float
    name_or_label: float
    text: float
    section: float
    nearby_text: float
    attributes: float
    position: float


class Healing(Strict):
    l1_accept_min_score: float = Field(ge=0, le=1)
    l2_candidate_min_score: float = Field(ge=0, le=1)
    min_gap_to_second: float = Field(ge=0, le=1)
    weights: HealingWeights
    permanent_fix_after_green_runs: int = Field(gt=0)
    permanent_fix_browsers: int = Field(gt=0)

    @model_validator(mode="after")
    def _consistent(self) -> Healing:
        total = sum(self.weights.model_dump().values())
        if abs(total - 1.0) > _WEIGHT_TOLERANCE:
            raise ValueError(f"healing weights must add up to 1.0 (got {total:.3f})")
        if self.l2_candidate_min_score > self.l1_accept_min_score:
            raise ValueError("l2_candidate_min_score must not be above l1_accept_min_score")
        return self


class Fixes(Strict):
    mode: Literal["branch", "pr", "off"]


class AgentMemory(Strict):
    dsn_env: str
    retention_days: int = Field(gt=0)


class AgentConfig(Strict):
    enabled: bool
    model: str
    prompt_set: str
    places: dict[Literal["laptop", "runner", "jenkins"], Place]
    effort: dict[str, Effort]
    budgets: AgentBudgets
    healing: Healing
    fixes: Fixes
    memory: AgentMemory


# --- values from .env ----------------------------------------------------------------------------


class DbSettings(Strict):
    """Product database (read-only). Password is a SecretStr: never printed."""

    host: str
    port: int
    name: str
    user: str
    password: SecretStr
    ssl: bool  # true = TLS required and verified
    ssl_ca: str | None = None  # CA file for a private CA (DB_SSL_CA)
