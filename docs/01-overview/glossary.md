# Glossary

| Word | Meaning |
|---|---|
| **Panel** | One face of the product: `admin` panel or `vendor` panel |
| **Module** | One business area tested end to end (first: `services`). Has a folder in every layer |
| **Layer** | One job in the architecture: core, domain, pages, flows, actors, tests … |
| **Core** | The locked framework engine in `core/`. No ShipGlobal knowledge |
| **Domain** | ShipGlobal knowledge in `domain/`: enums, routes, messages, SQL models, oracles |
| **Actor** | A user role in a test (admin, approver, vendor), each with its own isolated browser session |
| **Flow** | A business task over one or more pages (e.g. "make service live") |
| **Page object** | Code for one page: `<name>_page.py` (actions) + `<name>_locators.py` (how to find elements) |
| **Cook** | A provisioner implementation that prepares data through the UI or the API (`data-setup.md`) |
| **Runner** | `python -m sgauto runner`: takes jobs from TCMS and runs them live on this machine |
| **Marker** | pytest label on a test (`sanity`, `services`, `tcms("TC-1")`) used to pick suites |
| **Fingerprint** | Several ways to find one element (label, role, text…), scoped to a section |
| **Smart locator** | The engine that tries a fingerprint's strategies in order and checks uniqueness |
| **Drift** | When a fallback strategy was needed because the main one stopped working |
| **Oracle** | Business rule written as code: what *should* happen |
| **Model** | One DB table's read-only queries (`domain/db/models/…`) |
| **Builder** | Creates valid, unique test data |
| **Matrix** | List of edge cases for a form (empty, too long, special characters…) |
| **Provisioner** | Creates prerequisite data before tests |
| **Suite** | A named set of tests chosen by tags (smoke, sanity, regression…) |
| **Tag** | Label on a test (`@sanity`, `@services`, `@combined`) used to pick suites |
| **Orchestrator** | The one command that validates, plans, logs in, runs and reports |
| **Run ID** | Unique ID per run; makes test data names unique |
| **Account pool** | Shared list of test vendor accounts; each test leases one so tests don't clash |
| **Heal** | Agent fixes a broken locator (UI changed), never an app bug |
| **Confidence** | 🟢 sure · 🟡 likely · 🔴 needs a human |
| **Known bug** | Confirmed bug, tagged `@known-bug`, test expected to fail until fixed |
| **Staging** | The only environment we test (`ALLOWED_HOSTS`) |
