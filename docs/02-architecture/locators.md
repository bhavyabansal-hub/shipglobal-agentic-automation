# Locators

> Status: Final (v5) · Developers will **not** add `data-testid`, so locators must be strong on their own.

## 1. Rules

1. Locators live **only** in `*_locators.py` files next to their page.
2. Every element is a **fingerprint**: a scope (section / dialog) + ordered strategies.
3. Strategy order: **label → role + name → placeholder → near text → css**. Vision is never a
   locator strategy: only the agent's brain uses screenshots, at L2, and a vision-only match is 🔴.
4. A match must be **visible, enabled and unique** inside its scope. Never "first match".
5. Every action is **verified** after it runs (value set, dialog opened, toast shown, URL changed).
6. Every fallback is written to the drift log (`artifacts/<run-id>/locator_drift-<worker>.jsonl`,
   one line per element and strategy per run) and sent as a `LocatorFallback` event.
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

### How it is built (core 0.5.0, `core/locators`)

- The first strategy gets a short grace period (1 s) before a fallback may win, so a fallback never
  picks another element while the page is still drawing the real one.
- `near_text=("Ready", "button")` = the `<button>` inside the closest block that contains the text
  (e.g. the same table row); the target is a tag name.
- Text may hold `{placeholders}` filled at use: `verified.click(page, L.PRINT, order_id=oid)`;
  a missing value is a `ConfigError` at once.
- A click proves itself with `expect=` (best) or, by default, by the page reacting. On a page that
  changes by itself (clock, carousel) only a URL / tab / dialog change counts: give `expect=`.
  If `expect` is already true before the click (the last "Saved" toast is still showing), the page
  must ALSO react, so an old toast never proves a new click.
- Nothing is submitted twice: the effect check is set up before acting, so after "effect not seen"
  or an error raised after the click was sent, the effect is checked again before any retry. A
  "page reacted" proof is not trusted after the agent touched the page; a click that happened
  with no `expect=` is never retried (pass `expect=` on every click that creates or changes data).
- Components: `BaseComponent(owner, Scope(...))` looks for its locators inside its scope.
- The end of every `*_locators.py`: `name_fingerprints(globals())` (architecture test).

## 3. Speed and caching

The locator cache remembers which strategy worked last per fingerprint and tries it first. It is
per run on disk (`artifacts/<run>/locator_cache.jsonl`, shared by workers) and only changes the
order of attempts.

## 4. Tricky widgets

Use core widget helpers, never hand-written clicks: date picker, searchable dropdown, hidden
select, dialog, carousel, tabs, data table with paging, toast. The dialog helper can forbid Escape
for dialogs listed in a module's known bugs.

## 5. Health

- Nightly `scripts/locator_health.py` visits every page and checks every fingerprint.
- Drift on the same element in 3 runs → weak locator → fix it (or the agent's fixer proposes a
  patch: `03-agent/healing-and-recovery.md` §6).
