# ShipGlobal API Automation — Repository Architecture

> As of 2026-12-11 · branch `main` (commit `b97daf6`)

This repository is a **Python API test framework** for the ShipGlobal logistics platform. It tests the Admin, Vendor and Partner APIs over HTTP. It uses **pytest** for correctness and **Locust** for load. The code is split into layers with strict, one-way dependencies. Tests sit at the top. They call business-level **modules**, which call a shared **core**. Each layer has one job and one folder.

---

## 1. Tech stack

| Concern | Tool / library |
|---|---|
| Test runner | `pytest 8.2` (+ `allure-pytest`) |
| Load testing | `locust 2.29` |
| HTTP | `requests` (wrapped by `core/session.py`) |
| Config | `PyYAML` + `python-dotenv` |
| Schema / models | `pydantic`, `jsonschema` |
| DB verification | `mysql-connector-python`, `redis` |
| File checks | `pdfplumber`, `pypdf` |

---

## 2. Layered architecture

```
                 ┌──────────────────────────────────────────┐
                 │  ENTRY POINTS                            │
                 │  orchestrator.py · locustfile.py ·       │
                 │  pytest (pytest.ini) · scripts/          │
                 └───────────────────┬──────────────────────┘
                                     │
          ┌──────────────────────────┼──────────────────────────┐
          ▼                          ▼                          ▼
┌───────────────────┐    ┌───────────────────────┐    ┌───────────────────┐
│  tests/           │    │  loadtests/           │    │  provisioners/    │
│  (pytest, what to │    │  (Locust user flows)  │    │  (create prereq   │
│   verify)         │    │                       │    │   data via API)   │
└─────────┬─────────┘    └───────────┬───────────┘    └─────────┬─────────┘
          │  uses                    │                          │
          ▼                          │                          │
┌───────────────────┐   ┌────────────┴──────────┐               │
│  modules/         │   │  generators/          │               │
│  (how to call an  │◄──┤  engine + matrices    │               │
│   API: 1 function │   │  (what data to send,  │               │
│   per endpoint)   │   │   expected outcome)   │               │
└─────────┬─────────┘   └────────────┬──────────┘               │
          │                          │                          │
          ▼                          ▼                          ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  core/   — shared foundation (used by every layer above)                │
│  session · endpoints · assertions · state · config_loader · registry    │
│  db/ (MySQL, Redis, models) · constants/ · reporting/ · log · poller …  │
└─────────────────────────────────┬───────────────────────────────────────┘
                                  │ reads
                                  ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  DATA & CONFIG (no code)                                                │
│  config/ · scenarios/ · execution_graph.yaml · test_data/ · .env        │
└─────────────────────────────────────────────────────────────────────────┘
```

**Dependency rule:** an arrow only points down. `core/` never imports from `modules/`, `tests/` or `provisioners/`. `modules/` never imports from `tests/`. Tests never build raw URLs; they go through `modules/` or the `core/endpoints.py` catalog.

### Role of each layer

| Layer | Folder | Responsibility | Must NOT do |
|---|---|---|---|
| Entry points | `orchestrator.py`, `locustfile.py`, `scripts/` | Pick what to run, prepare state, start pytest/Locust | Contain test logic |
| Tests | `tests/` | Decide *what* to verify; assert outcomes | Build URLs, hold credentials, provision data |
| Load tests | `loadtests/` | Simulate user traffic | Assert business correctness |
| Modules | `modules/` | *How* to call each endpoint (one function per API) | Assert test expectations beyond success parsing |
| Generators | `generators/` | Turn field rules into positive/negative test cases | Make HTTP calls of their own |
| Provisioners | `provisioners/` | Create prerequisite data (orders, KYC, wallet, bags) | Be collected as tests |
| Core | `core/` | Session, endpoints, assertions, state, config, DB, reporting | Know about specific tests |
| Data & config | `config/`, `scenarios/`, `test_data/`, `execution_graph.yaml` | Values, environments, actors, payloads, dependency graph | Contain code |

---

## 3. Full file structure

```
shipglobal-api-automation/
│
├── orchestrator.py                 # CLI entry: validate config → resolve deps → provision → run pytest/locust
├── locustfile.py                   # Locust entry: imports user classes from loadtests/
├── execution_graph.yaml            # Module dependency DAG (produces / requires / actors)
├── pytest.ini                      # Markers, testpaths, logging, default addopts
├── requirements.txt                # Pinned Python dependencies
├── .env.example                    # Template for DB / Redis secrets (real .env is gitignored)
├── .gitignore                      # Ignores state/, reports/, generated_cases/, logs/, .env, allure output
├── README.md                       # Quick start + project overview
│
├── config/                         # ── CONFIGURATION (YAML, no code) ──
│   ├── root.yaml                   # Environments (staging/local/production), vendor + admin actors, defaults
│   ├── modules/                    # One file per business module
│   │   ├── dispatch.yaml           # Bag / shipment constants
│   │   ├── kyc.yaml                # KYC document types and defaults
│   │   ├── manifest.yaml           # Manifest test values
│   │   ├── orders.yaml             # Seed inputs, shippers, routes
│   │   ├── rates.yaml              # Weight boundaries, provider counts
│   │   └── wallet.yaml             # Amounts, gateways, expected messages
│   ├── load/
│   │   └── profiles.yaml           # Load profiles (users, ramp-up, duration)
│   └── profiles/
│       ├── vendor_new.yaml         # Fresh vendor (no KYC, no wallet)
│       └── vendor_standard.yaml    # KYC approved, wallet funded
│
├── scenarios/                      # Order-creation variations only
│   ├── default.yaml                # CSB-V prepaid order to US via DHL
│   ├── csb5_dhl_heavy.yaml         # Heavy CSB-V shipment via DHL
│   ├── franchise_csb5.yaml         # Franchise CSB-V order
│   └── multibox_csb4_aramex.yaml   # Multi-box CSB-IV order via Aramex
│
├── core/                           # ── SHARED FOUNDATION (used by pytest + locust) ──
│   ├── __init__.py
│   ├── session.py                  # AuthenticatedSession: login, token refresh on 401, call(endpoint), logging
│   ├── endpoints.py                # Endpoint(method, path) catalog: VendorEndpoints, AdminEndpoints, PartnerEndpoints
│   ├── assertions.py               # Response validators: success, error, validation, echo, list, cross-endpoint
│   ├── state.py                    # StateManager: per-run state_<id>.json (create/read/write/claim/delete)
│   ├── config_loader.py            # Merges root + module + scenario + profile + Jenkins overrides
│   ├── config_validator.py         # Fail-fast config validation before any run
│   ├── registry.py                 # Global service registry: registry.mysql / .redis / .config / .state
│   ├── discovery.py                # "Ask the system": shippers, countries, statuses, doc types
│   ├── file_handler.py             # Multipart upload prep, PDF validation, download saving
│   ├── poller.py                   # Poll until condition met or timeout (async jobs)
│   ├── webhook.py                  # Webhook simulation with HMAC signing
│   ├── log.py                      # debug_log / back_trace → logs/debugLog-*.txt, logs/backTrace-*.txt
│   ├── constants/                  # Enums and fixed values (no magic numbers in tests)
│   │   ├── __init__.py
│   │   ├── http.py                 # HTTP status code constants
│   │   ├── messages.py             # Expected API messages
│   │   ├── order_status.py         # Order status values
│   │   ├── manifest_status.py      # Manifest status values
│   │   ├── transaction_status.py   # Wallet transaction status values
│   │   ├── kyc_enums.py            # KYC enums
│   │   ├── case_type_enum.py       # Generated case types (positive/negative/edge)
│   │   └── case_source_enum.py     # Generated case sources (matrix/edge)
│   ├── db/                         # Direct DB verification
│   │   ├── __init__.py
│   │   ├── mysql_client.py         # Thread-safe MySQL singleton (fetch_one / fetch_all / execute)
│   │   ├── redis_client.py         # Thread-safe Redis singleton
│   │   └── models/                 # One model class per table, all via registry.mysql
│   │       ├── __init__.py
│   │       ├── kyc_docs_model.py
│   │       ├── kyc_request_model.py
│   │       ├── manifest_model.py
│   │       ├── order_model.py
│   │       ├── pickup_address_model.py
│   │       ├── transaction_pgw_model.py
│   │       ├── vendor_billing_address_model.py
│   │       ├── vendor_model.py
│   │       └── wallet_model.py
│   └── reporting/                  # Custom HTML report
│       ├── __init__.py
│       ├── plugin.py               # pytest plugin hooks (registered in tests/conftest.py)
│       ├── collector.py            # Captures every HTTP request/response (+ cURL) per test
│       └── html_generator.py       # Self-contained HTML report writer
│
├── modules/                        # ── API CLIENT LAYER: one function per endpoint ──
│   ├── __init__.py
│   ├── vendor/
│   │   ├── __init__.py
│   │   ├── auth.py                 # Login / logout / profile
│   │   ├── kyc.py                  # Profile view, upload, OTP, submit, validate-doc, agreements, LUT
│   │   ├── label.py                # Label generation
│   │   ├── manifest.py             # Create / add / remove / close / print manifest
│   │   ├── order.py                # Add, pay, cancel, details, listing, tracking, invoice, bulk ops
│   │   ├── pickup.py               # Pickup addresses and pickup requests
│   │   ├── rate.py                 # Rate calculator / shipper rates
│   │   └── wallet.py               # Balance, transactions, history, ledger, referral
│   └── admin/
│       ├── __init__.py
│       ├── dispatch.py             # Inward / bagging / shipment
│       ├── kyc.py                  # KYC approve / reject
│       └── wallet.py               # Wallet raise / approve
│
├── generators/                     # ── TEST-CASE GENERATION ──
│   ├── __init__.py
│   ├── engine.py                   # build(): base + matrix + edge cases → case list; assert_case(); CLI to JSON
│   └── matrices/                   # One matrix per endpoint: base payload, field rules, edge cases
│       ├── __init__.py
│       ├── vendor_add_order.py
│       ├── vendor_auth.py
│       ├── vendor_bulk_pay_order.py
│       ├── vendor_bulk_quote.py
│       ├── vendor_cancel_order.py
│       ├── vendor_cargo_quote.py
│       ├── vendor_create_transaction.py
│       ├── vendor_generate_invoice.py
│       ├── vendor_generate_label.py
│       ├── vendor_get_order_details.py
│       ├── vendor_get_order_details_for_payment.py
│       ├── vendor_get_transaction_details.py
│       ├── vendor_get_transaction_status.py
│       ├── vendor_kyc.py
│       ├── vendor_manifest.py
│       ├── vendor_order_listing.py
│       ├── vendor_pay_order.py
│       ├── vendor_pickup_address.py
│       ├── vendor_pickup_request.py
│       ├── vendor_rate_calculator.py
│       ├── vendor_referral_history.py
│       ├── vendor_tracking_history.py
│       ├── vendor_transaction_history.py
│       ├── vendor_validate_invoice.py
│       └── vendor_wallet_index.py
│
├── provisioners/                   # ── PREREQUISITE DATA CREATION ──
│   ├── __init__.py
│   ├── order_provisioner.py        # Create → pay → label orders
│   ├── kyc_provisioner.py          # Vendor submit → admin approve
│   ├── wallet_provisioner.py       # Raise + approve wallet credit
│   └── bag_provisioner.py          # Create bags for dispatch tests
│
├── loadtests/                      # ── LOCUST USER CLASSES ──
│   ├── __init__.py
│   ├── vendor_flows.py             # VendorUser: rates, listing, create order
│   ├── admin_flows.py              # AdminUser
│   └── mixed_traffic.py            # MixedVendorUser / MixedAdminUser
│
├── scripts/                        # ── ONE-OFF UTILITIES (not part of a test run) ──
│   ├── __init__.py
│   ├── bootstrap.py                # Day-zero: create test accounts, permissions, margin groups
│   └── generate_get_shipper_rates.py  # Writes shipper-rate cases to JSON via the engine
│
├── test_data/                      # ── STATIC FIXTURES ──
│   ├── payloads/                   # Golden payloads captured from real successful calls
│   │   ├── order_base.json
│   │   ├── order_multibox_base.json
│   │   └── rate_request_base.json
│   └── files/                      # Upload fixtures
│       ├── generate_fixtures.py    # Idempotent generator for valid.pdf/png/jpg, invalid.txt
│       ├── valid.pdf · valid.png · valid.jpg · invalid.txt
│       ├── Aadhaar_front/aadhaar_front.pdf
│       ├── Aadhaar_back/aadhaar_back.pdf
│       ├── Adcode/adcode.pdf
│       ├── Gst/gst.pdf
│       ├── Iec/iec.pdf
│       ├── Lut/lut.pdf
│       ├── Pan/pan.pdf
│       ├── Passport_front/passport_front.pdf
│       ├── Passport_back/passport_back.pdf
│       └── Signature/signature.pdf
│
├── tests/                          # ── PYTEST SUITES (mirrors the product's faces and modules) ──
│   ├── __init__.py
│   ├── conftest.py                 # Root fixtures: env, config, state, vendor/admin auth, db, registry init
│   ├── smoke/
│   │   └── test_smoke.py           # Health: login, profile, logout
│   ├── vendor/
│   │   ├── conftest.py             # Vendor sessions: primary, secondary, franchise owner
│   │   ├── auth/test_auth.py
│   │   ├── bulk_quote/test_save_quote.py
│   │   ├── cargo_quote/test_cargo_quote.py
│   │   ├── channel_orders/test_shopify.py · test_walmart.py
│   │   ├── kyc/
│   │   │   ├── conftest.py         # KYC fixtures (files, DB reset, profile state)
│   │   │   ├── test_agreement_vendor_approval.py · test_agreement_version_list.py
│   │   │   ├── test_download_file.py · test_file_upload.py · test_get_status.py
│   │   │   ├── test_kyc_e2e_full_csb5.py · test_kyc_e2e_upgrade.py
│   │   │   ├── test_profile_view.py · test_step2_save_profile.py
│   │   │   ├── test_send_otp.py · test_resend_otp.py · test_verify_otp.py
│   │   │   ├── test_submit_kyc.py · test_submit_validation.py
│   │   │   └── test_upload_upcoming_lut.py · test_validate_doc.py
│   │   ├── manifest/
│   │   │   ├── conftest.py         # Manifest fixtures (orders ready to manifest)
│   │   │   ├── test_create_manifest.py · test_manifest_list.py · test_manifest_details.py
│   │   │   ├── test_add_order_to_manifest.py · test_bulk_add_order_to_manifest.py
│   │   │   ├── test_remove_order_from_manifest.py · test_close_manifest.py
│   │   │   └── test_print_manifest.py · test_print_manifest_label.py
│   │   ├── multibox/test_multibox_flow.py
│   │   ├── orders/
│   │   │   ├── conftest.py         # Order fixtures (created / paid orders)
│   │   │   ├── test_add_order.py · test_cancel.py · test_order_flow.py
│   │   │   ├── test_pay_order.py · test_bulk_pay_order.py
│   │   │   ├── test_get_order_details.py · test_get_order_details_for_payment.py
│   │   │   ├── test_generate_invoice.py · test_validate_invoice.py · test_generate_label.py
│   │   │   └── test_order_listing.py · test_tracking.py · test_rates.py
│   │   ├── pickup/
│   │   │   ├── test_address.py · test_add_update.py · test_pickup_address.py
│   │   │   ├── test_delete_address.py · test_make_default.py · test_pre_deletion.py
│   │   │   └── test_manifest.py · test_request.py
│   │   ├── rate_calculator/test_get_shipper_rates.py
│   │   └── wallet/
│   │       ├── conftest.py         # Wallet fixtures (credits, cleanup)
│   │       ├── test_balance.py · test_wallet_index.py · test_referral_history.py
│   │       ├── test_create_transaction.py · test_transaction_history.py
│   │       ├── test_get_transaction_details.py · test_get_transaction_status.py
│   │       └── test_scenario_wallet_ops.py
│   ├── admin/
│   │   ├── conftest.py             # Multi-actor admin sessions
│   │   ├── access_management/test_path_access.py · test_user_groups.py
│   │   ├── auth/test_auth.py
│   │   ├── customer/test_customer_ops.py · test_margin_manager.py
│   │   ├── dispatch/test_bagging.py · test_inward.py · test_master_bag.py · test_shipment.py
│   │   ├── disputes/test_dispute_flow.py · test_handling.py · test_on_hold.py
│   │   ├── inward/test_inward.py
│   │   ├── kyc/test_kyc_approval.py
│   │   ├── orders/test_order_management.py
│   │   ├── users/test_hierarchy.py · test_permissions.py · test_user_crud.py
│   │   └── wallet/test_wallet_ops.py
│   └── workflows/                  # Cross-module end-to-end chains
│       ├── test_order_lifecycle.py
│       ├── test_dispatch_pipeline.py
│       ├── test_kyc_end_to_end.py
│       ├── test_wallet_funding.py
│       └── test_margin_rates.py
│
├── docs/                           # ── DOCUMENTATION ──
│   ├── REPO_ARCHITECTURE.md        # This file
│   ├── ARCHITECTURE.md             # Design principles, execution modes, state lifecycle, registry
│   ├── CONFIG_REFERENCE.md         # Every config file explained
│   ├── EXECUTION_GRAPH.md          # Module dependency DAG
│   ├── GENERATORS.md               # Matrix → test case generation
│   ├── VALIDATION.md               # Four levels of response validation
│   ├── TESTING_STRATEGY.md         # Per-module testing approach
│   ├── STATE_FILE.md               # State file format
│   ├── KYC_GUIDE.md · MANIFEST_TESTING.md · WALLET_MODULE.md   # Module guides
│   ├── JENKINS.md · RUN.md · SETUP.md                           # Operations
│   └── RISKS_AND_MITIGATIONS.md · ROADMAP.md                    # Planning
│
└── (runtime, gitignored)  state/ · reports/ · generated_cases/ · logs/ · allure-results/
```

**Size:** about 42,000 lines of Python and YAML, with 1,137 `test_` functions across 86 test files.

---

## 4. How the repo follows the architecture

### 4.1 Separation of concerns: what, how, data

Each test concern lives in exactly one place:

| Question | Answered by | Example |
|---|---|---|
| *What* endpoint, method and path? | `core/endpoints.py` | `VendorEndpoints.WALLET_BALANCE` |
| *How* do I call it? | `modules/<face>/<area>.py` | `modules.vendor.wallet.get_balance(session)` |
| *What data* do I send, and what should happen? | `generators/matrices/*.py` | `wallet_index_matrix` (page/limit rules) |
| *What* do I verify? | `tests/**/test_*.py` | `assert_case(resp, case)` |
| *Which* environment or user? | `config/root.yaml` + `.env` | `vendor_primary`, `staging` |

A change to a URL touches one line in `endpoints.py`. A new validation rule touches one matrix. Tests stay untouched in both cases.

### 4.2 `core/` is a true shared foundation

- **One HTTP path.** Every request goes through `AuthenticatedSession.call(endpoint)`. It handles login, token refresh on 401 and logging. The reporting collector also captures each request/response pair (with cURL) there.
- **One response contract.** `core/assertions.py` encodes the ShipGlobal format (`message`, `errors`, `data`, `meta_data`) once. Tests reuse `assert_success_response`, `assert_validation_error`, `assert_echo` and `assert_cross_endpoint`.
- **One access point for infrastructure.** `core/registry.py` exposes `registry.mysql`, `registry.redis`, `registry.config` and `registry.state`. It is initialised by one autouse fixture in `tests/conftest.py`. Every DB model in `core/db/models/` uses `registry.mysql`, so no DB handles are passed around.
- **No magic values.** HTTP codes, statuses and messages live in `core/constants/` (for example `HTTP_200_OK` and `order_status.py`).
- **Shared by both engines.** `core/endpoints.py` is imported by both `modules/` (pytest) and `loadtests/` (Locust), as the design requires.

### 4.3 `modules/` is a clean API client layer

- One file per business area, split by face: `modules/vendor/` and `modules/admin/`.
- One function per endpoint, documented with its HTTP method and path (for example `"""POST /api/v1/wallet/transaction-history."""`).
- Same signature everywhere: `fn(session, payload=None, state=None) -> requests.Response`.
    - **Test mode** (a payload is given): sends exactly that payload and returns the raw response for the test to judge.
    - **Exec mode** (a `state` is given): parses success and writes results to the state file for downstream modules.
- Tests import modules (`from modules.vendor import wallet`). 52 test files do so.

### 4.4 Test cases are derived, not handwritten

- Each `generators/matrices/vendor_<endpoint>.py` declares a **base payload**, a **field matrix** (`required`, `type`, `test_cases: {value: True|False}`) and **edge cases** for business rules. Its docstring records the API behaviour actually observed.
- `generators/engine.py::build()` expands these into parametrised cases with stable IDs. `assert_case()` checks each response against the expected outcome.
- Matrices read their values from `config/modules/*.yaml` through `ConfigLoader`, so amounts and limits are not hard-coded.
- Tests consume them with `@pytest.mark.parametrize("case", cases, ids=lambda c: c["id"])`.

### 4.5 Tests mirror the product

- `tests/` is split by **face** (`vendor/`, `admin/`), then by **module** (`orders/`, `wallet/`, `kyc/`, `manifest/` …), then **one file per endpoint** (`test_pay_order.py`, `test_close_manifest.py`).
- Cross-module journeys live separately in `tests/workflows/`. Health checks live in `tests/smoke/`.
- **Fixtures are scoped by level:** the root `conftest.py` holds config, state, auth and the registry. `vendor/conftest.py` and `admin/conftest.py` hold actor sessions. Module conftests (`kyc/`, `manifest/`, `orders/`, `wallet/`) hold module-specific data.
- Large test files are organised into numbered sections (matrix validation, response structure, data integrity, pagination, auth).
- Every suite is tagged with markers declared in `pytest.ini` (`vendor`, `admin`, `wallet`, `kyc`, `manifest`, `smoke`, `workflow` …), so any slice can be run with `-m`.
- Where a test calls `session.request(...)` directly, it is a deliberate negative or security case (wrong HTTP method, malformed body). The path still comes from the endpoint catalog: `VendorEndpoints.KYC_SEND_OTP.path`.

### 4.6 Configuration is code, secrets are not

- Environments, actors and defaults: `config/root.yaml`.
- Per-module values: `config/modules/<module>.yaml`.
- Order variations only: `scenarios/`. This matches the "scenarios only for orders" principle.
- Vendor starting states: `config/profiles/`. Load shapes: `config/load/profiles.yaml`.
- DB and Redis credentials come from `.env`, with `.env.example` committed as the template.
- `ConfigLoader.apply_jenkins_overrides()` lets CI select from config without editing it.

### 4.7 State and dependencies are explicit

- `execution_graph.yaml` declares each module's `produces`, `requires` and `actors` (for example `bagging` requires `inwarded_awbs` and produces `bag_ids`). This makes the prerequisite chain machine-readable.
- `core/state.py` gives every run its own `state_<run_id>.json`. Each module owns its section, and `claim()` stops two tests from using the same item.
- `provisioners/` keeps setup logic out of tests, so test code stays pure.

### 4.8 Hygiene

- Runtime output (`state/`, `reports/`, `generated_cases/`, `logs/`, allure output) is gitignored and never committed.
- Every package has an `__init__.py`, so imports are absolute (`from core.session import …`).
- Reporting is a separate pytest plugin (`pytest_plugins = ["core.reporting.plugin"]`), not mixed into tests.
- Upload fixtures are reproducible with `test_data/files/generate_fixtures.py`.

---

## 5. How one test travels through the layers

Example: `tests/vendor/wallet/test_wallet_index.py::TestWalletIndexValidation`

```
1. pytest starts
   └─ tests/conftest.py
        ├─ ConfigLoader → config/root.yaml (+ env, Jenkins overrides)
        ├─ StateManager.create() → state/state_<run_id>.json
        ├─ registry.init() → MySQL (from .env)
        └─ vendor_session fixture → AuthenticatedSession.login(vendor_primary)

2. Import time
   └─ generators.engine.build("wallet_index", base, matrix, edge_cases)
        └─ generators/matrices/vendor_wallet_index.py (values from config/modules/wallet.yaml)
        → list of cases: {id, payload, expected_status, ...}

3. Each parametrised case
   └─ modules.vendor.wallet.wallet_index(vendor_session, payload=case["payload"])
        └─ session.call(VendorEndpoints.WALLET_INDEX, json=payload)    # core/endpoints.py
             ├─ token refresh on 401                                    # core/session.py
             └─ request/response captured                              # core/reporting/collector.py

4. Assertion
   └─ generators.engine.assert_case(resp, case)  /  core.assertions.*
        └─ optional DB cross-check via core/db/models/wallet_model.py (registry.mysql)

5. Session end
   └─ core/reporting/html_generator.py writes reports/…html
   └─ registry.teardown(); state file deleted
```

---

## 6. Rules for adding a new endpoint

1. **Endpoint:** add `NAME = Endpoint("POST", "/api/v1/...")` to the right class in `core/endpoints.py`.
2. **Client function:** add one function to `modules/<face>/<area>.py` with the standard `(session, payload=None, state=None)` signature and a method/path docstring.
3. **Matrix:** create `generators/matrices/<face>_<endpoint>.py` with base, matrix and edge cases. Record observed API behaviour in its docstring. Read values from `config/modules/<area>.yaml`.
4. **Constants:** put new statuses or messages in `core/constants/`, not in tests.
5. **DB checks:** add a method to the table's model in `core/db/models/` (or a new `<table>_model.py`) using `registry.mysql`.
6. **Test:** create `tests/<face>/<area>/test_<endpoint>.py`. Tag it with markers from `pytest.ini`, and put shared setup in that folder's `conftest.py`.
7. **Dependencies:** if the module produces data others need, declare it in `execution_graph.yaml`. Add a provisioner under `provisioners/` if needed.
8. **Docs:** update the module guide in `docs/` if behaviour is non-obvious.

---

## 7. Known gaps

The structure is sound. Some parts are still being built, and a few spots drift from the rules above:

| Area | Current state |
|---|---|
| `orchestrator.py` | `resolve_dependencies`, `run_provisioners`, `invoke_pytest` and `invoke_locust` raise `NotImplementedError`. Tests are run with `pytest` directly for now. |
| `provisioners/`, `loadtests/`, `core/discovery.py`, `scripts/bootstrap.py` | Skeletons (about 25–50 lines each) with TODOs. |
| `tests/admin/**`, `tests/workflows/**`, `tests/vendor/channel_orders`, `tests/vendor/multibox` | Scaffold tests (`pass` + TODO). The vendor suites (orders, wallet, KYC, manifest, pickup, auth) are fully implemented. |
| `config/root.yaml` | Some actors have plaintext passwords. Others correctly use `password_env`. Move all of them to environment variables. |
| `modules/vendor/order.py`, `modules/vendor/rate.py` | Import base payloads from `generators/matrices/`. This is an upward dependency; those base payloads would fit better in `test_data/payloads/` or `config/`. |
| `scripts/generate_get_shipper_rates.py` | Imports `generators.matrices.vendor_get_shipper_rates`, which does not exist. The matrix is in `vendor_rate_calculator.py`. |
| `README.md` | Still shows `generators/field_maps/*.yaml`. The real folder is `generators/matrices/*.py`, and the tree omits `modules/`, `core/db/`, `core/constants/` and `core/reporting/`. |
