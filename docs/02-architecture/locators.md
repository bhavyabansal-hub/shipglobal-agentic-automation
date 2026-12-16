# Locators

> Status: Final (v5) · Developers will **not** add `data-testid`, so locators must be strong on their own.

## 1. Rules

1. Locators live **only** in `*_locators.py` files next to their page.
2. Every element is a **fingerprint**: a scope (section / dialog) + ordered strategies.
3. Strategy order: **label → role + name → placeholder → near text → css**. Vision is never a
   locator strategy: only the agent's brain uses screenshots, at L2, and a vision-only match is 🔴.
4. A match must be **visible, enabled and unique** inside its scope. Never "first match".
5. Every action is **verified** after it runs (value set, dialog opened, toast shown, URL changed).
6. Every fallback is written to the drift log (`artifacts/<run-id>/locator_drift.json`).
7. On every passing run the element's full fingerprint (role, name, label, text, tag, stable
   attributes, section, nearby text, position) is captured for the healer (`agent-hooks.md` H5).
   Its key is the locator constant's qualified name: `<panel>.<module>.<page>.<CONSTANT>`.

## 2. Fingerprint (contract)

```python
# src/sgauto/ui/pages/vendor/orders/order_list_locators.py  (illustrative)
ORDER_ROW = Scope(role="row", has_text="{order_id}")

PRINT_LABEL = Fingerprint(
    scope=ORDER_ROW,
    role=("button", "Print Label"),
    near_text=("Ready", "button"),
    css="td:last-child button",
)
```

## 3. Speed and caching

The locator cache remembers which strategy worked last per fingerprint and tries it first. It is
per run on disk (shared by workers) and never changes test results.

## 4. Tricky widgets

Use core widget helpers, never hand-written clicks: date picker, searchable dropdown, hidden
select, dialog, carousel, tabs, data table with paging, toast. The dialog helper can forbid Escape
for dialogs listed in a module's known bugs.

## 5. Health

- Nightly `scripts/locator_health.py` visits every page and checks every fingerprint.
- Drift on the same element in 3 runs → weak locator → fix it (or the agent's fixer proposes a
  patch: `03-agent/healing-and-recovery.md` §6).
