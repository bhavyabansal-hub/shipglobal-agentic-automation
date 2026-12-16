# Coding standards

> Status: Draft · Team standards from the owner go in section 1. Sections 2–5 apply until then.
> Enforced by ruff, mypy, import-linter, the architecture tests and SonarQube.

## 1. Team standards
_To be supplied by the owner._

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

## 4. Test rules
- Arrange → Act → Assert (UI + DB where relevant).
- Names describe behaviour: `test_vendor_sees_service_after_admin_makes_it_live`.
- Required markers: level + `ui` + panel + module (+ `tcms("<id>")` when the case exists).
- No magic values: statuses → enums, texts → `domain/messages`, timeouts → constants.
- Every action verifies its effect. Every check can fail (no assertion that is always true).
- Known bugs: `@pytest.mark.known_bug("<id>")` (strict xfail), never `skip`.
- Tests create their own data with unique names; never rely on another test's leftovers.

## 5. Definition of done
- ruff, mypy, import-linter and unit tests green; SonarQube gate green.
- New/changed tests green on chromium (and the suite's browsers).
- No secrets anywhere.
- Docs updated in the same PR (module doc, decisions, known bugs).

## Test cases (D-51)

Every test function is a test case: a docstring saying what it checks, `@pytest.mark.tcms("TC-<MODULE>-<NNN>")`,
exactly one level marker, `ui`/`api`, a panel and a module marker. The file docstring lists the rules it
checks. Enforced by `tests/unit/test_architecture.py`. Details: `test-cases.md`.
