# Coding standards

> Status: Draft · Team standards from the owner go in section 1. Sections 2–5 apply until then.
> Enforced by ruff, mypy, import-linter, the architecture tests and SonarQube.

## 1. Team standards
The owner's 12-point checklist (`CLAUDE.md`, 2026-12-18) is the team standard: check it before
any work and before "done". The checks below enforce it where a machine can.

## 2. Language and style
- Python 3.12, type hints everywhere; `mypy --strict` clean. No `Any` without a comment.
- `ruff check` and `ruff format` clean; no disabled rule without a comment saying why.
- Modules `snake_case` with a role suffix: `_page.py`, `_locators.py`, `_component.py`, `_flow.py`,
  `_actor.py`, `_model.py`, `_builder.py`, `_matrix.py`, `_oracle.py`, `_stage.py`, `_cook.py`;
  tests `test_<behaviour>.py`.
- Classes `PascalCase`, functions/variables `snake_case`, constants `UPPER_SNAKE_CASE`.
- `StrEnum` / `IntEnum` with values equal to DB/UI values.
- Outside core: `from sgauto.core import ...` only.

## 3. Architecture rules (checked automatically)
- Dependencies point down only (`02-architecture/ARCHITECTURE.md` §3.1, import-linter).
- A module never imports another module's files.
- Locators only in `*_locators.py`; SQL only in `domain/db/models`.
- Environment read only in `core/config/env.py` (ruff bans `os.getenv` / `os.environ` elsewhere).
- No `time.sleep` (ruff ban); use `poll_until()` or a real UI signal.
- Every public method of a page object or flow is a `@step` with a `result` check; every flow
  step has an `effect` (`02-architecture/agent-hooks.md` H1; architecture test).
- **No bare numbers in logic** (checklist 11): a number other than 0, 1, -1 is a named constant
  (`UPPER_CASE`, a default argument or a class field), a value in `config/root.yaml`
  (`defaults.timing_ms`, `timeouts_ms` ...) or an enum (`HTTPStatus`). Framework code and the UI /
  API / smoke tests; architecture test `test_no_hard_coded_numbers_in_logic`.
- **API calls** (checklist 2-4, D-57): API paths only in `api/endpoints/<face>.py` as
  `NAME = Endpoint(...)`; every public client function in `api/<face>/` makes exactly ONE
  `client.call(ENDPOINT, ...)`, every endpoint has exactly one function, private `_helpers` call
  nothing, raw `client.get/post/...` is refused (architecture test). Every call names its
  `expect=` status as `HTTPStatus`; any other status fails the test as an app bug
  (`UnexpectedStatusError`).
- **Host guard:** exact hosts only (D-56); a wildcard is refused, never read as "any subdomain".

## 4. Test rules
- Arrange → Act → Assert (UI + DB where relevant).
- Names describe behaviour: `test_vendor_sees_service_after_admin_makes_it_live`.
- Required markers: level + `ui` or `api` + panel + module (+ `tcms("<id>")` when the case exists).
- No magic values: statuses → enums, texts → `domain/messages`, timeouts → `config/root.yaml`,
  other numbers → named constants (checked, see §3).
- Every action verifies its effect. Every check can fail (no assertion that is always true).
- No known bugs (D-58): a bug fails the test with a clear message (expected vs what happened);
  never `xfail`, `known_bug` or `skip` to hide it. Found bugs go to the bug register
  (`05-testing/bug-register.md`).
- Tests create their own data with unique names; never rely on another test's leftovers.

## 5. Definition of done
- ruff, mypy, import-linter and unit tests green; SonarQube gate green.
- New/changed tests green on chromium (and the suite's browsers).
- No secrets anywhere.
- Docs updated in the same PR (module doc, decisions).

## Test cases (D-51)

Every test function is a test case: a docstring saying what it checks, `@pytest.mark.tcms("TC-<MODULE>-<NNN>")`,
exactly one level marker, `ui`/`api`, a panel and a module marker. The file docstring lists the rules it
checks. Enforced by `tests/unit/test_architecture.py`. Details: `test-cases.md`.
