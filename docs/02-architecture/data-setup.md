# Data setup: UI cook or API cook

> Status: Final (v5) (decision D-22) · Code: `src/sgauto/provisioners/` · Config: `setup:` in `config/modules/<module>.yaml` (default in `root.yaml`)

## 1. Rule

**The thing under test is always done through the UI.** Data a test only *needs* (for example
"3 packed orders" for a manifest test) is prepared by a **provisioner**, through the UI or the API.

## 2. How it stays clean

```python
def test_add_orders_to_manifest(vendor, prepare):
    orders = prepare.packed_orders(count=3)  # test asks WHAT it needs, never HOW
    vendor.manifest.create()
    vendor.manifest.add(orders)
    ...
```

- Each need has a **UI cook** and (later) an **API cook** that return the **same type**.
- The module file's `setup:` picks the cook (empty = `defaults.setup` in `root.yaml`);
  `--setup ui|api` overrides it for one run.
- No API cook yet for a need → the UI cook runs automatically.
- The UI cook reuses the same flows the module's own UI tests use (no duplicate code).
- Pattern: Strategy. Tests never contain `if ui ... else ...`.

## 3. Why both

| | UI cook | API cook |
|---|---|---|
| Speed | Minutes | Seconds |
| A broken order page | Also fails manifest, bulk pay, label tests | Only the order tests fail: failures point at the real place |
| Realism | Full user journey | Same app logic, no screens |
| Use | Release journeys (`--setup ui`), until the API layer exists | Daily runs once available |

Every flow is still tested through the UI in its own tests. A full login → pickup journey with
`--setup ui` lives in `tests/ui/workflows/cross_module/`.

## 4. Never

Prepare data by writing to the database. The DB is read-only (`db-access.md`).
