# Load testing

> Status: Decided (D-25): **Locust**

## 1. Approach

- **HTTP users (Locust):** many virtual vendors/admins loading the pages and calls the UI makes.
  Cheap and high volume.
- **A few real browsers (Playwright):** measure page load and action times *while* the load runs,
  which is what users actually feel.
- Why not hundreds of browsers: each needs a lot of CPU/RAM and would overload the test machine
  before the app.
- API-level load for the backend can grow here when the fresh API layer exists (D-23).

## 2. Layout

```
loadtests/
  locustfile.py           entry: picks user classes by profile
  users/<module>_users.py Locust user classes (HTTP)
  browser_probe.py        a few Playwright browsers timing key pages during the load
config/load/profiles.yaml light / normal / peak + thresholds
```

## 3. Profiles (example values)

| Profile | Users | Spawn rate | Duration | Use |
|---|---|---|---|---|
| light | 10 | 1/s | 5 min | quick check after a deployment |
| normal | 50 | 2/s | 15 min | expected daily traffic |
| peak | 200 | 5/s | 20 min | busy day |

## 4. Pass / fail

p95 response below the target (2 s) and error rate below 1 %; broken thresholds → non-zero exit →
Jenkins build fails (`jenkins/load.Jenkinsfile`).

## 5. Safety

Staging hosts only (same `ALLOWED_HOSTS` guard). Read/browse scenarios by default; anything that
creates data uses run-unique names and only where the owner agrees. Agree load windows with the team.
