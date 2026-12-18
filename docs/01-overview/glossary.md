# Glossary

| Word | Meaning |
|---|---|
| **Panel** | One face of the product (D-57): `admin` (ShipGlobal's own company panel: orders, shipments, bagging), `vendor` and `franchise` (customer panels). Each has its own API |
| **Franchise** | A separate account ShipGlobal creates for a vendor (own KYC). The franchise owner onboards his customers, does their KYC and places orders on their behalf |
| **Franchise customer** | A customer of a franchise owner: data he creates, never logs in (not an actor) |
| **Endpoint catalog** | `api/endpoints/<face>.py`: the only place API paths live (`Endpoint(method, path)`) |
| **Module** | One business area tested end to end (first: `services`). Has a folder in every layer |
| **Layer** | One job in the architecture: core, domain, pages, flows, actors, tests … |
| **Core** | The locked framework engine in `core/`. No ShipGlobal knowledge |
| **Domain** | ShipGlobal knowledge in `domain/`: enums, routes, messages, SQL models, oracles |
| **Actor** | A user role in a test (admin, approver, vendor, franchise), each with its own isolated browser session |
| **Flow** | A business task over one or more pages (e.g. "make service live") |
| **Page object** | Code for one page: `<name>_page.py` (actions) + `<name>_locators.py` (how to find elements) |
| **Cook** | A provisioner implementation that prepares data through the UI or the API (`data-setup.md`) |
| **Runner** | `python -m sgauto runner`: takes jobs from TCMS and runs them live on this machine |
| **Marker** | pytest label on a test (`sanity`, `services`, `tcms("TC-1")`) used to pick suites |
| **Fingerprint** | Several ways to find one element (label, role, text…), scoped to a section |
| **Smart locator** | The engine that tries a fingerprint's strategies in order and checks uniqueness |
| **Drift** | When a fallback strategy was needed because the main one stopped working |
| **Oracle** | Business rule written as code: what *should* happen |
| **Model** | One DB table's read-only queries (`domain/db/models/<table>_model.py`, one file per table) |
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
| **Bug register** | Every app bug the runs found (failed tests), per module, open until its test passes; `BUGS.md` for developers, `sgauto bugs` re-runs them. No known bugs: a bug always fails (D-58, D-59) |
| **Staging** | The only environment we test (`staging_domain` + panel hosts in `root.yaml`, D-56) |
| **Ladder (L0–L3)** | How the agent escalates: L0 script → L1 memory → L2 Claude → L3 human |
| **Pilot** | The agent part inside each test worker; answers the help desk |
| **Coordinator** | One per run, main process: budgets, memory writer, human channel |
| **Help desk (`Assist`)** | Core hook: core asks "I am stuck, what now?", waits, then re-verifies the answer |
| **Trouble / Resolution** | The help-desk question (what went wrong) and answer (use this element, retry, bug, give up) |
| **Step contract** | `@step(does, needs, result)`: what a step needs, does, and the check that proves it worked |
| **Check** | A small executable condition (`on_page`, `has_text`…) used in `needs` and `result` |
| **Skill** | A registered flow step the agent may call as a tool, with typed inputs and an effect |
| **Effect** | What a skill does to data: read-only, creates, changes, irreversible |
| **Observer** | Core hook giving the page snapshot, text, console and network errors (redacted) |
| **Page signature** | URL pattern + key elements + ready check that identify a page |
| **Judge** | Plain-code decision table: heal / bug / needs human, and the confidence |
| **Guard (agent)** | Checks every agent tool call before it runs |
| **Learned path** | A human instruction that worked, saved to solve the same state next time |
| **Golden set** | Recorded troubles with expected verdicts, used to measure agent accuracy |
| **Fixer** | Agent mode that turns repeated, verified heals into locator patches |
| **Bootstrap** | Agent tests a module that has no scripts yet (results provisional until rules are confirmed) |
| **Module builder** | Agent writes a module's full script suite in our structure, proves it, delivers a branch |
| **Test case** | One test function (docstring + asserts + `tcms(id)`); sent to TCMS by `tcms-sync`. Manual cases live in TCMS |
| **Business rules** | Section 2 of `docs/04-modules/<m>.md`: what is correct for a module; the agent's reference |
| **Triage** | Agent mode that classifies every failure after a run |
