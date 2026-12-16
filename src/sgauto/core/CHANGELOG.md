# Core changelog

Core is `0.x` until the end of Phase 5a, then v1 and locked (D-39). Newest first.

## 0.1.2 (2026-12-16, D-51)
- `config`: removed `TestCase` and `cases:`; `ModuleConfig` holds settings only.

## 0.1.1 (2026-12-16, D-50)
- `config`: `ModuleConfig` (one file per module: on/off, scripts state, setup, settings, cases) and
  `TestCase`; removed `ModuleRegistry` and `SetupConfig`; `defaults.setup` in root.yaml;
  `Settings.setup_for(module)`. Case ids `TC-<MODULE>-001`, unique across modules.

## 0.1.0 (Phase 1, chunk 1, 2026-12-15)
- `constants`: `Browser`, `BrowserMode`, `Level`, `Confidence`, `ResultStatus`, `Effect`,
  `StrategyKind`, `ErrorCategory`, `ExitCode`.
- `errors`: `SgautoError` hierarchy with category, exit code and unique code per error
  (safety, config, infra "test broke", result not met, app bug, skipped by human).
- `config`: `env.py` (only reader of the environment; real env wins over the env file),
  pydantic models for every config file (unknown keys rejected), `init_settings()` /
  `settings()` loaded once, `load_suite()`, secrets as `SecretStr`.
- `guards`: `assert_allowed_host()` (exact or `*.` wildcard hosts), `assert_safe_link()` (https
  staging links only), `assert_safe_select()` (one SELECT / WITH ... SELECT only).
