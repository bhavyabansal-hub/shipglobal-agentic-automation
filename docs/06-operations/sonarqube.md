# SonarQube

> Status: Draft (decision D-24)

- Config: `sonar-project.properties` (sources `src`, tests `tests`, coverage `artifacts/coverage.xml`,
  test results `artifacts/unit.xml`).
- Runs in the PR pipeline (`Jenkinsfile` stage **SonarQube**) with the `sonarsource/sonar-scanner-cli`
  image, then **Quality gate** waits for the result and fails the build if the gate fails.
- Jenkins needs: the SonarQube server configured as `sonarqube` (Manage Jenkins → System) and the
  SonarQube Scanner plugin. Token is stored in Jenkins, never in the repo.
- Coverage comes from the framework unit tests (`tests/unit`), i.e. the core engine. UI tests are
  not coverage-measured.
- No company SonarQube server? SonarCloud works with the same properties file.

Suggested gate: no new bugs or vulnerabilities, duplication on new code < 3 %, core coverage on new
code ≥ 80 %, no new security hotspots unreviewed.
