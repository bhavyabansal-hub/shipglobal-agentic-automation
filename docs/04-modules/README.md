# How modules work

> Status: Draft

A **module** is one business area tested end to end across the admin, vendor and franchise panels (first:
**authentication**, D-55). Every module follows the same layout and rules.

## 1. Where a module lives (same name in every layer)

```
config/modules/<m>.yaml
src/sgauto/domain/constants/<m>/ · domain/routes/ · domain/messages/ · domain/db/models/<table>_model.py · domain/oracles/<m>/
src/sgauto/ui/pages/admin/<m>/ · ui/pages/vendor/<m>/
src/sgauto/ui/flows/admin/<m>/ · ui/flows/vendor/<m>/
actors: admin.<m>.* · approver.<m>.* · vendor.<m>.*
src/sgauto/generators/builders/<m>/ · generators/matrices/<panel>_<m>_<form>_matrix.py
src/sgauto/provisioners/<m>/   (ui cook, later api cook)
tests/ui/admin/<m>/ · tests/ui/vendor/<m>/ · tests/ui/workflows/<m>/
docs/04-modules/<m>.md
pytest marker <m> in pyproject.toml
```

Background: `knowledge/bible/<m>.md`, the module's part of the product bible (D-53). It is read
first to write `docs/04-modules/<m>.md`; the business rules proposed from it count only once a
person approves them.

`python -m sgauto new-module <m> [--panels admin,vendor] [--dry-run]` creates all of these (one
`__init__.py` with a docstring per package, `domain/routes/<m>.py`, `domain/messages/<m>.py`,
test packages under `tests/ui/<panel>/<m>/` and `tests/ui/workflows/<m>/`), the doc from
`_template.md`, the module file with `enabled: false` and `scripts: none`, and its pytest marker.
It refuses reserved names, Python keywords and standard-module names, unknown panels and any
file of the module that already exists, and writes nothing then; if a write fails half-way it
removes what it made. The module file `config/modules/<m>.yaml` holds everything about the module (D-50).

## 2. Rules

1. A module never imports another module's files. Shared screens go to `common/`.
2. Tests that need several modules go to `tests/ui/workflows/cross_module/`.
3. Each module has owners (`owners:` in its file, `CODEOWNERS`).
4. Each module has a doc made from `_template.md`, kept current.
5. Each module has at least: `smoke` checks, a `sanity` happy path per panel, one `combined` workflow.
6. A new module never changes `core`.

## 3. Module status

| Module | Status | Doc | Owners |
|---|---|---|---|
| authentication | First module (D-55): created with `new-module` once its bible part (`knowledge/bible/authentication.md`) is in | — | TBD |
| services | Waiting for service info | `services.md` | TBD |
| vendor modules (orders, manifest, KYC, wallet …) | To be rebuilt from the old vendor repo's knowledge after Phase 2 | — | TBD |
| marketing | Parked (background in `01-overview/project-context.md`) | — | — |
