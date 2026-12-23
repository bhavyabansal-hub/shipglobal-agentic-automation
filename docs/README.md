# Docs library: ShipGlobal Agentic Automation

The **single reference** for what we are building, how, and why. One topic per file. If something
is not written here, it is not decided yet.

## Reading order (new team member, or Claude at the start of a session)

0. `01-overview/project-history.md`: what we discussed, decided and why (start here)
   Then `01-overview/work-log.md`: where each area and module stands (last change, next, open)
1. `01-overview/goals-and-discussion-summary.md`: everything in one page
2. `01-overview/vision.md`: what we want to achieve
3. `01-overview/roadmap.md`: the phases and where we are
4. `01-overview/preferences.md` and `decisions.md`: how we work and what is decided
5. `02-architecture/ARCHITECTURE.md`: the full structure
6. `02-architecture/runner-and-tcms.md` and `data-setup.md`
7. `03-agent/README.md` (the agent in one page), then the other `03-agent/` files in its reading order
8. `05-testing/coding-standards.md` + `test-suites.md`
9. `07-training/onboarding.md`

## Map

| Folder | File | What it answers |
|---|---|---|
| `01-overview/` | `project-history.md` | Story of the planning discussions, owner preferences, open items |
| | `goals-and-discussion-summary.md` | One-page summary of goals and decisions |
| | `vision.md` | Why this project exists, what success looks like |
| | `roadmap.md` | Phases, what each delivers, what it needs |
| | `project-context.md` | Background from the first planning chat (environments, marketing notes) |
| | `preferences.md` | Owner preferences and working rules |
| | `decisions.md` | Decision log (date, decision, reason) |
| | `work-log.md` | One row per area and module: state, last change, next, open (updated with every change) |
| | `glossary.md` | Words we use |
| `02-architecture/` | `ARCHITECTURE.md` | Layers, file structure, design principles, safety |
| | `core-contract.md` | What core offers, how it is protected, how to request a change |
| | `db-access.md` | Read-only DB rules, models |
| | `locators.md` | Smart locators, fingerprints, drift, widgets |
| | `actors-and-sessions.md` | Roles, isolated sessions, account pool |
| | `data-setup.md` | UI cook / API cook for prerequisite data |
| | `runner-and-tcms.md` | Live runner, TCMS contract, case linking |
| | `agent-hooks.md` | The core hooks the agent plugs into (step checks, skills, help desk, observer…) |
| | `orchestrator.md` | The one command, stages, exit codes |
| | `config-reference.md` | Every config file and `.env` key |
| `03-agent/` | `README.md` | The agent in one page: ladder, parts, where it runs |
| | `AGENT.md` | Rules: may / never, confidence, budgets, escalation |
| | `agent-architecture.md` | Parts, packages, processes, five stories end to end |
| | `healing-and-recovery.md` | L1 scoring, recovery, the judge, permanent fixes |
| | `brain-and-tools.md` | How Claude is called, its context, tools, accuracy (golden set) |
| | `human-channel.md` | Asking the human and continuing (L3) |
| | `memory-and-learning.md` | What it remembers and how it improves |
| | `module-builder.md` | Script first; a module with no scripts is tested and scripted by the agent |
| | `modes-and-reports.md` | Triage, fix, explore, visual, read, review, eval; reports, statuses |
| `04-modules/` | `README.md`, `_template.md`, `services.md` | How modules work; one file per module |
| `05-testing/` | `test-cases.md` (the test function is the test case → TCMS), `test-suites.md`, `coding-standards.md`, `bug-register.md`, `load-testing.md` | |
| `06-operations/` | `setup.md`, `run.md`, `jenkins.md`, `sonarqube.md` | |
| `07-training/` | `onboarding.md`, `add-a-page.md`, `add-a-test.md`, `add-a-module.md` | How-to guides |
| `reference/` | `api-repo-architecture.md` | The old API repo (pattern reference only; not moved in, D-23) |

## Rules for keeping docs reliable

1. **Docs change in the same PR as the code.** A PR that changes behaviour without updating the
   matching doc is not done.
2. **One topic, one file.** Link to the one place instead of copying rules.
3. **Every decision goes to `decisions.md`** with date and reason.
4. **Every module has its own file** in `04-modules/`.
5. **Status at the top** of each file: `Draft`, `Approved`, `Final` or `Outdated`. `Final` files
   (architecture v5) change only through a new decision approved by the owner (D-44).
6. Plain, simple English. Short sentences. Tables over long paragraphs.
