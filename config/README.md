# config

YAML only, no code, no secrets (secrets: .env).

- `root.yaml`: environments, defaults (browser, headless, setup ui/api, timeouts)
- `actors.yaml`: users (admin, approver, vendor) and the NAMES of their secrets
- `modules/<module>.yaml`: EVERYTHING about one module (on/off, scripts state, setup, settings, test cases)
- `suites/`: what smoke, sanity, regression ... run
- `agent.yaml`: AI settings
- `load/`: load test sizes · `profiles/`: vendor starting states
