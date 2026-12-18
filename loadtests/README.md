# loadtests

Locust load tests (Phase 9, D-57, after the API layer): HTTP users at volume + a few real Playwright
browsers measuring speed. Thresholds fail the Jenkins build.

One file per face, never mixed: `users/admin_users.py`, `users/vendor_users.py`,
`users/franchise_users.py`, plus `users/mixed_users.py`. They call `sgauto.api` clients, so no API
path is written here.
