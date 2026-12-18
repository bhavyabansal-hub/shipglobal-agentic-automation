# config

YAML only, no code. Real secrets (DB credentials, later API tokens) only in `.env` (D-56).

- `root.yaml`: the one product file: environments (staging domain, UI URL per panel, API URL
  per API), defaults (browser, headless, setup ui/api, timeouts), actors with their staging test
  accounts (admin, approver, vendor, franchise). No routes: those are in `domain/routes/<module>.py`.
- `modules/<module>.yaml`: EVERYTHING about one module (on/off, scripts state, setup, settings, test cases)
- `suites/`: what smoke, sanity, regression ... run
- `agent.yaml`: AI settings
- `load/`: load test sizes · `profiles/`: vendor starting states
