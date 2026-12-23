# Agent hooks in the core (contracts)

> Status: **Final** (D-29 … D-31, D-39) · 2026-12-15 · Code: `src/sgauto/core/{steps,skills,assist,observe,locators,events,state}`
> Simple version: the core is the **body** (hands, eyes, memory of where it is). The agent is the
> **brain**. These hooks are the nerves between them. They are built in Phase 1 and frozen as core
> v1 at the end of Phase 5a (`ARCHITECTURE.md` §10).
> Code below is illustrative: names are final, exact signatures are fixed in Phase 1.

---

## Why hooks and not imports

The core sits at the bottom and may not import the agent. So the core **defines** small
interfaces and the agent **plugs into** them at start-up (dependency inversion). With no agent
plugged in, every hook does nothing and tests behave like plain scripts.

| Hook | Direction | One line |
|---|---|---|
| H1 Step contract | core → everyone | Every step says what it needs, what it does and how to check it worked |
| H2 Skill registry | core → agent | The list of business tasks the agent may call |
| H3 Help desk (`Assist`) | core ⇄ agent | Core asks for help when stuck, waits, then **re-checks** the answer |
| H4 Observer | core → agent | What is on the page and what went wrong (console, network, dialogs) |
| H5 Fingerprint capture | core → agent | Full description of every element found on a passing run |
| H6 Events | core → anyone | Typed notifications: steps, heals, drift, safety |
| H7 Page signatures | domain → agent | How to recognise each page and its ready state |
| H8 Run state + checkpoints | core → agent | What this run created; where each test stopped |
| H9 Errors by meaning | core → agent | "Test broke" vs "real bug" |

---

## H1. Step contract: `@step(does, needs, result)`

```python
# src/sgauto/ui/pages/admin/services/service_details_page.py   (illustrative)
from sgauto.core import BasePage, step, on_page, has_text, Effect


class ServiceDetailsPage(BasePage):
    route = routes.ADMIN_SERVICE_DETAILS

    @step(
        does="Make the service live",
        needs=on_page(route) & has_text(L.STATUS_BADGE, msg.DRAFT),
        result=has_text(L.STATUS_BADGE, msg.LIVE),
        effect=Effect.CHANGES_DATA,
    )
    def make_live(self) -> None:
        self.click(L.GO_LIVE)
```

| Part | Meaning | Rule |
|---|---|---|
| `does` | Plain words, shown in reports, TCMS live steps and to Claude | Required |
| `needs` | A **check** that must hold before the step (precondition) | Pages default to `on_page(route)` |
| `result` | A **check** that proves the step worked (postcondition) | **Required.** Architecture test fails without it |
| `effect` | `READ_ONLY` · `CREATES_DATA` · `CHANGES_DATA` · `IRREVERSIBLE` | Required for flows; guards use it |
| `skill` | `True` → registered as an agent skill (H2) | Flows: `True` by default |

**Checks** are small objects (`Check` protocol): `evaluate(page) -> CheckResult(ok, observed, expected)`
plus `describe()` for humans and Claude. Core gives the building blocks; modules combine them and
never add core code:

`on_page(route)` · `visible(fp)` · `hidden(fp)` · `enabled(fp)` · `has_text(fp, text)` ·
`has_value(fp, value)` · `count_is(fp, n)` · `url_matches(pattern)` · `toast_shown(text)` ·
`dialog_open(fp)` · `dialog_closed(fp)` · combinators `&`, `|`, `~`.

What the core does with a step:

```
needs ok? ── no ──► help desk: PRECONDITION_NOT_MET (H3)
   │ yes
run the method (every action inside is a verified action)
   │
result ok? ── no ──► help desk: RESULT_NOT_MET (H3)  → only APP_BUG / GIVE_UP / human
   │ yes
StepPassed event, fingerprints captured, checkpoint updated
```

Architecture test (Phase 1): every public method of `*_page.py` and `*_flow.py` has `@step` with a
`result`; every flow step and every `skill=True` step has an `effect`.

Built (core 0.5.0, `core/steps`): `@step` works on any class with `.page` (pages also give
`.route`, so `needs` defaults to `on_page(route)`). `needs` / `result` may be a check or a function
of the call (`lambda self, name: has_value(L.NAME, name)`). `needs` is polled for the action
timeout, `result` for the navigation timeout (or the step's `timeout_s=`). Every skill step (a
flow step, or a page step with `skill=True`) without `effect=` fails when its class is defined:
an effect is never assumed `READ_ONLY`. A check that cannot tell (several matches, page
changing, or the element a text / value / enabled check is about is missing) returns `unknown`
and never counts as ok, also under `~` (`~has_text(BADGE, "Draft")` fails on an error page with
no badge; `~visible(BADGE)` passes). Inside a test (`track_test`, wrapped by
`tests/conftest.py`) a passed step writes a checkpoint.

## H2. Skill registry

Every `@step(skill=True)` on a flow is registered at import time:

| Field | Example |
|---|---|
| `name` | `admin.services.make_live` |
| `actor` | `admin` |
| `module`, `panel` | `services`, `admin` |
| `inputs` | JSON schema built from the type hints (pydantic), e.g. `{"service_id": int}` |
| `needs`, `result` | the H1 checks (described in words for Claude) |
| `effect` | `CHANGES_DATA` |
| `does` | "Make the service live" |

The agent turns skills into Claude tools. Guards use `effect`: recovery may use only
`READ_ONLY` skills; data-changing skills need run-owned data; `IRREVERSIBLE` skills are never
called by the agent on its own (explore mode only on data it created, with the owner's config).

Built (core 0.5.0, `core/skills`): `skills` (`get`, `for_actor`, `read_only`); a flow class gives
`panel`, `module`, `actor`; every input needs a type hint; `SkillSpec.inputs` is the JSON schema
and `check_inputs()` validates the agent's arguments strictly (no extra keys, no type guessing).

## H3. The help desk: `Assist`

The most important hook. When the core is stuck it **asks and waits** (events only notify).

```python
class TroubleKind(StrEnum):
    LOCATOR_NOT_FOUND = "locator_not_found"
    LOCATOR_NOT_UNIQUE = "locator_not_unique"
    ACTION_NOT_VERIFIED = "action_not_verified"  # click happened, effect not seen
    BLOCKED = "blocked"  # popup / overlay covers the element
    PRECONDITION_NOT_MET = "precondition_not_met"  # wrong page or wrong state
    RESULT_NOT_MET = "result_not_met"  # step ran, result check failed
    SESSION_EXPIRED = "session_expired"


class ResolutionKind(StrEnum):
    USE_CANDIDATE = "use_candidate"  # "this is the element now"
    RECOVERED_RETRY = "recovered_retry"  # "I fixed the state, run the step again"
    SKIP_STEP = "skip_step"  # only on a human's order; test is reported, never passed
    APP_BUG = "app_bug"  # "the app is wrong" + evidence
    GIVE_UP = "give_up"  # original error stands


@dataclass(frozen=True)
class Trouble:
    kind: TroubleKind
    run_id: str
    test_id: str
    step: StepInfo  # does / needs / result descriptions, position
    actor: str
    element_key: str | None  # e.g. "admin.services.service_details.GO_LIVE"
    error: CoreError  # the original error
    evidence: EvidenceRefs  # screenshot, snapshot, console/network refs


@dataclass(frozen=True)
class Resolution:
    kind: ResolutionKind
    candidate: LocatorSpec | None = None  # for USE_CANDIDATE
    level: Level = Level.L1  # L1 memory · L2 Claude · L3 human
    confidence: Confidence | None = None  # graded by the agent's judge, not by Claude
    note: str = ""


class Assist(Protocol):
    def on_trouble(self, trouble: Trouble, ctx: AssistContext) -> Resolution: ...


set_assist(assist)  # once per worker; default NoAssist always answers GIVE_UP
```

`AssistContext` gives the agent safe handles only: the actor's page (through core actions and
observer), the skill registry, run state. Never raw credentials.

**What the core does with each answer (the safety net):**

| Answer | Core does | If it fails |
|---|---|---|
| `USE_CANDIDATE` | Checks the candidate is visible + enabled + unique in the step's scope, runs the action, **verifies the effect**, then checks the step `result` | Raises the original error, emits `HealRejected` |
| `RECOVERED_RETRY` | Re-runs what failed: the failed action (never a second click whose effect cannot be told), or the step's `needs` check (max 1 retry per trouble; at most `agent.yaml` `budgets.troubles_per_test` troubles per test, D-61) | Original error |
| `SKIP_STEP` | Raises `StepSkippedByHuman`: the test ends as `skipped` with the reason | — |
| `APP_BUG` | Raises `AppBehaviourError` with the evidence: the test **fails** as a real bug | — |
| `GIVE_UP` | Raises the original error | — |
| Agent raises / times out | Logs it, raises the **original** error | — |
| Agent raises `SafetyViolationError`, or the page left staging | Raises it **unchanged**: the run stops (exit 3) | — |

Rules that make the agent safe by construction:
1. The agent never says "passed". Only the core's own checks can pass a step.
2. For `RESULT_NOT_MET` the only allowed answers are `APP_BUG`, `GIVE_UP` or (human only)
   `SKIP_STEP`. A failing result is never "healed".
3. Every help-desk call and answer is an event (`TroubleRaised`, `TroubleResolved`) and goes into
   the report.
4. Safety stops are never turned into a healable error: after every answer the observer checks the
   page is still on staging, and the retry only catches healable (`InfraError`) errors.

Built (core 0.5.0, `core/assist`): `ask()` is called by verified actions (locator not found / not
unique, blocked, action not verified) and by `@step` (precondition / result not met); the session
layer reports SESSION_EXPIRED later. Evidence = screenshot in `artifacts/<run>/troubles/` + a
redacted observation. Per test: `track_test(test_id)`; budget = `agent.yaml` `budgets.troubles_per_test` (3; read only when an agent is plugged in, D-61).
Accepted heals emit `StepHealed` (with the element key) and are kept on the test for the
`healed` status.

## H4. Observer

Per actor context, the core keeps a small ring buffer and can take a snapshot:

| Field | Source |
|---|---|
| `url`, `title`, `route` (matched page signature) | page + H7 |
| `aria` | Playwright accessibility (ARIA) snapshot, whole page or a scope |
| `visible_text` | toasts, errors, validation messages, empty states |
| `console_errors` | console `error` messages and page errors |
| `failed_requests` | requests with status ≥ 400 or network failures (method, URL path, status) |
| `dialogs`, `open_pages` | native dialogs seen, tabs / popups open |

Redaction before anything leaves the core: password inputs, `Authorization`/cookie headers, tokens,
values of keys listed in `.env`. Screenshots are files in `artifacts/`, referenced, not embedded.

Built (core 0.4.0, `core/observe`): `Observer(context, actor, ...)` listens to the whole context
(every tab); `observe(page) -> Observation` (url, title, aria, visible_text, console_errors,
failed_requests as `METHOD host/path status`, dialogs, open_pages, recent events). `redact()`
removes values of secret `.env` keys (passwords, tokens, account names) and secret URL parameters.
Native dialogs are answered by the observer: the one planned with `expect_dialog(accept=...)`,
otherwise dismissed. The route field (H7) is added with page signatures in chunk 5.

## H5. Fingerprint capture

Every successful locate records an `ElementFingerprint`: element key, role, accessible name,
label, text, tag, stable attributes (id, name, type, `aria-*`, stable classes), section (scope),
nearby text, bounding box, route. Sent to a **sink**:

- default sink: `artifacts/<run-id>/fingerprints-<worker>.jsonl` (always on, cheap; once per element
  and page per run; texts redacted);
- the agent adds its own sink when it is plugged in, so memory learns from every green run.
  **Open (Phase 5, D-61):** today every element found is captured, also in a failing run, on a
  fallback, or an agent's candidate before its effect is proven. The file sink is harmless; before
  the memory sink is plugged in, only fingerprints from passed / healed tests may reach memory.

Element key = the qualified name of the locator constant, so it is stable and unique:
`<panel>.<module>.<page>.<CONSTANT>`.

Built (core 0.5.0, `core/locators`): `set_fingerprint_sink(sink)` plugs in one extra sink; a
failing sink is logged and ignored. Element keys come from `name_fingerprints(globals())` at the
end of each `*_locators.py`.

## H6. Events

`RunStarted`, `TestStarted`, `StepStarted`, `StepPassed`, `StepFailed`, `LocatorFallback`
(drift), `ActionUnverified`, `PopupAppeared`, `TroubleRaised`, `TroubleResolved`, `HealRejected`,
`StepHealed`, `HumanAsked`, `HumanAnswered`, `SafetyViolation`, `TestFinished`, `RunFinished`.
Each carries run id, test id, step, actor, time (UTC). Subscribers: reporters, TCMS live publisher,
agent coordinator. A subscriber error never breaks a run.

Built (core 0.3.0, `core/events`): frozen dataclass events with `to_dict()` (JSON-ready);
`bus().subscribe(handler, *types)` returns an unsubscribe function; `bus().publish(event)` delivers
in subscribe order, in the same process; a failing handler is logged and counted
(`bus().errors`), never raised.

## H7. Page signatures

Each route in `domain/routes` has: name, panel, module, URL pattern, **ready check** (H1 check) and
**signature** (2–5 element keys that identify the page). The state detector matches the current
page against signatures; types (`Route`, `PageSignature`) live in `core.base`.

Built (core 0.5.0, `core/base`): `Route(name, panel, module, path, ready=, signature=)`,
`register_route()`, `match_route(url)` (fixed text beats a parameter). A route matches the path
after the panel's own base path (the panel's URL from `root.yaml` `panels`, D-54 / D-56). The observer fills
`Observation.route` from the registered routes.

## H8. Run state and checkpoints

`core.state` records everything the run created (type, id, name, owner actor) and, per test, the
last passed step and the data it uses. Used for ownership guards and for resume after a human
`stop` (`03-agent/human-channel.md` §7).

Built (core 0.3.0, `core/state`):
- `run_id()`: created once in the MAIN process (`YYYYMMDD-HHMMSS-xxxx`, `pytest_configure` in
  `tests/conftest.py`, later the orchestrator) and exported as `SG_RUN_ID`, so every worker shares
  it; a worker without it is refused; any run id is checked (letters, digits, `-`, 6-64).
- `unique_name(prefix)`: `auto-<prefix>-<run id>-<worker>-<process token>-<n>`, unique across runs,
  workers, processes and `--resume` restarts.
- `run_state().record_created(kind, id, ...)`, `is_owned(kind, id)`, `assert_owned(kind, id)`
  (`SafetyViolationError` if this run did not create it), `checkpoint(test, step, data, stopped=)`,
  `last_checkpoint(test)`; `load_run(run_id)` merges all workers for `--resume`.
- Files: `state/run-<id>/<worker>-<process token>.json`, one per process (no locks, nothing
  overwritten), written atomically, with a short retry when Windows briefly locks a file;
  checkpoint data must be plain JSON (never secrets).

## H9. Errors by meaning

`SafetyViolationError` (abort run) · `ConfigError` · infra errors = "test broke"
(`LocatorNotFoundError`, `NotUniqueError`, `ActionNotVerifiedError`, `PreconditionError`,
`SessionExpiredError`) · `AppBehaviourError` = "real bug" · `StepSkippedByHuman`.
