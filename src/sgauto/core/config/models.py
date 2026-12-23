"""Pydantic models for every YAML file in config/. Unknown keys are rejected (extra="forbid"),
so a typo in config fails at start-up instead of being silently ignored.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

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
    dialog: int = Field(gt=0)


class Timing(Strict):
    """How the framework waits and looks, in ms (root.yaml defaults.timing_ms)."""

    poll: int = Field(gt=0)  # how often a UI wait looks again
    file_poll: int = Field(gt=0)  # how often a wait on a local file or lock looks again
    file_busy: int = Field(gt=0)  # how long a file another worker reads may stay busy (Windows)
    lease_poll: int = Field(gt=0)  # how often a test waiting for a pooled account looks again
    quick_look: int = Field(gt=0)  # one read of an element already found
    capture: int = Field(gt=0)  # a screenshot or page snapshot taken as evidence
    scroll: int = Field(gt=0)  # bringing an element on screen, or describing it
    locator_grace: int = Field(gt=0)  # the first locator strategy's head start over fallbacks
    result_grace: int = Field(gt=0)  # after a step, how long an unsure result may take
    settle: int = Field(gt=0)  # rows / "last page" must hold still this long
    noise_watch: int = Field(gt=0)  # before a click: page changes seen this long = it changes by itself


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


class Reporting(Strict):
    """Run reports and the bug register (docs/05-testing/bug-register.md, D-58)."""

    bugs_dir: str = Field(min_length=1)  # repo-relative folder of the bug register
    bugs_lock_wait_s: float = Field(gt=0)  # how long a run waits for another run's register write


class Defaults(Strict):
    environment: str
    browser: Browser
    headless: bool
    setup: Literal["ui", "api"]  # how prerequisite data is prepared (D-22)
    viewport: Viewport
    server_timezone: str
    timeouts_ms: Timeouts
    timing_ms: Timing
    db: DbLimits
    session: SessionLimits
    reporting: Reporting


PANEL_NAME = r"^[a-z][a-z0-9_]*$"
# Marker names a panel or module may never take: the framework's own markers (pyproject.toml) and
# pytest's built-in ones (a module named `skip` would silently skip all its tests).
RESERVED_MARKERS = frozenset(
    {
        "smoke", "sanity", "regression", "ui", "api", "combined", "slow", "visual",
        "destructive_staging", "tcms",
        "skip", "skipif", "xfail", "parametrize", "usefixtures", "filterwarnings",
    }
)  # fmt: skip


# --- root.yaml actors: who logs in (D-56) -----------------------------------------------------


class Login(Strict):
    """One staging test account (D-56: test data, written in root.yaml). "" = not filled yet."""

    email: str
    password: SecretStr  # never printed (repr shows **********)


class Customer(Strict):
    """A record the actor works on and never a login (a franchise owner's customer: the owner
    does their KYC and places orders for them). Fixed ones for tests that only use them; a test
    that changes one creates its own. "" = not filled yet. Fields grow once the page is seen."""

    email: str


class Actor(Strict):
    panel: str  # its login page is in the module's code (domain/routes), not here
    role: str = ""  # what the account is in the product (owner, manager, executive ...)
    permissions: list[str] = Field(default_factory=list)  # e.g. [kyc_approve], for tests to read
    accounts: list[Login] = Field(min_length=1)
    lease: bool = False  # a pool: each test leases one account, parallel tests never share one
    must_differ_from: str | None = None  # maker / checker: never the same account as that actor
    customers: list[Customer] = Field(default_factory=list)  # records it works on (never logins)
    note: str = ""

    @model_validator(mode="after")
    def _one_or_a_pool(self) -> Actor:
        if not self.lease and len(self.accounts) != 1:
            raise ValueError("an actor has one account, or several with lease: true (a pool)")
        return self


class Environment(Strict):
    """One environment of root.yaml (D-56): the UI URL of each panel and the URL of each API.
    Their hosts are the only hosts tests may open; the loader checks they are all under
    `staging_domain` (SafetyViolationError otherwise)."""

    staging_domain: str
    # panel name -> base URL of its UI ("" = not known yet), e.g. {"admin": "https://..."}
    panels: dict[str, str] = Field(min_length=1)
    # API name -> base URL the API calls go to ("" = not known yet), e.g. {"vendor": "https://..."}
    apis: dict[str, str] = Field(default_factory=dict)
    # other staging hosts a panel sends the browser to (login, files): exact hosts, no wildcards
    extra_hosts: list[str] = Field(default_factory=list)
    db_name: str
    read_only_db: Literal[True]  # the product DB is always read-only
    db_verify_certificate: bool = True  # false: encrypted, but the server is not checked (D-60)


class RootConfig(Strict):
    defaults: Defaults
    environments: dict[str, Environment]
    actors: dict[str, Actor]  # staging test accounts (D-56), the same in every environment

    @model_validator(mode="after")
    def _default_environment_exists(self) -> RootConfig:
        if self.defaults.environment not in self.environments:
            raise ValueError(f"defaults.environment '{self.defaults.environment}' is not defined")
        for name, environment in self.environments.items():
            bad = [p for p in environment.panels if not re.fullmatch(PANEL_NAME, p)]
            if bad:
                raise ValueError(f"environment '{name}': panel names must be lower_snake_case, got {bad}")
            if bad := [a for a in environment.apis if not re.fullmatch(PANEL_NAME, a)]:
                raise ValueError(f"environment '{name}': API names must be lower_snake_case, got {bad}")
            if taken := sorted(set(environment.panels) & RESERVED_MARKERS):
                raise ValueError(
                    f"environment '{name}': panels {taken} are taken by a marker of the framework"
                )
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
    retries: int
    timeout_minutes: int = Field(gt=0)
    agent: bool

    @field_validator("retries")
    @classmethod
    def _never_retried(cls, retries: int) -> int:
        if retries != 0:
            raise ValueError(
                "retries must be 0 (D-58: a bug that shows only sometimes would pass on a retry)"
            )
        return retries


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
    ssl: bool  # true = TLS required
    ssl_verify: bool = True  # root.yaml db_verify_certificate; false = any certificate (D-60)
    ssl_ca: str | None = None  # CA file for a private CA (DB_SSL_CA)
