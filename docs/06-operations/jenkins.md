# Jenkins

> Status: Draft (D-07, D-27)

## 1. Pipelines

| Pipeline | File | Trigger | Runs |
|---|---|---|---|
| PR / branch | `Jenkinsfile` | every push / PR (GitHub webhook) | ruff → mypy → import-linter → unit tests → optional suite/cases → SonarQube → quality gate |
| Post-deployment | `jenkins/post_deploy.Jenkinsfile` | after each staging deployment (deploy job triggers it) | smoke → sanity (all or the deployed module) |
| Nightly | `jenkins/nightly.Jenkinsfile` | every night | nightly suite with the agent report |
| Load | `jenkins/load.Jenkinsfile` | manual | Locust with a profile |

Live runs started from TCMS do **not** go through Jenkins: they use the runner (`02-architecture/runner-and-tcms.md`).

## 2. Agents and image
- Linux agents with Docker. Every stage runs in the repo's `Dockerfile` (official Playwright Python
  image, version = pinned `playwright`), with `--ipc=host` for Chromium.
- The SonarQube stage uses `sonarsource/sonar-scanner-cli`.

## 3. Parameters
| Parameter | Example | Meaning |
|---|---|---|
| `SUITE` | `sanity` | Suite profile (`none` = quality gate only) |
| `CASE_IDS` | `TC-101,TC-102` | TCMS case ids instead of a suite |
| `BROWSER` | `chromium` | Browser |
| `MODULE` | `services` / `all` | Post-deploy scope |
| `PROFILE` | `light` | Load profile |

## 4. Credentials
- `sg-automation-env`: **secret file** with the `.env` content, passed as `--env-file`.
- SonarQube server `sonarqube` + token (Jenkins configuration).
- Later: `ANTHROPIC_API_KEY` inside the secret file for agent runs.
- Never echoed; logs pass through redaction; `.env` is never committed or archived.

## 5. Results
Archived: `artifacts/**` (JUnit, HTML report, summary, traces of failures, drift log, agent report).
Build status from exit codes: 1 → UNSTABLE (test failures), 2/3 → FAILED.

## 6. Setup checklist (owner / Jenkins admin)
1. Multibranch pipeline on the GitHub repo.
2. Linux agent with Docker.
3. Credential `sg-automation-env` (secret file).
4. SonarQube server `sonarqube` + Scanner plugin + webhook back to Jenkins (for the quality gate).
5. Post-deploy: let the staging deploy job trigger `post_deploy` with `MODULE`.
