# How to add a module

1. Agree the module name and owners; record it in `docs/01-overview/decisions.md`.
2. `python -m sgauto new-module <name>` creates the module in every layer and registers it.
3. Fill `docs/04-modules/<name>.md` from `_template.md`: business rules, pages, flows, tables.
4. Add owners to `.github/CODEOWNERS`.
5. Build in this order: config → domain (enums, routes, messages, models, oracle) → pages →
   flows → actor groups → builders → UI cook → tests (smoke → sanity → combined workflow).
6. Confirm `python -m sgauto run --suite sanity --module <name>` passes.
7. **Never** edit `core` or another module. If you think you must, read `02-architecture/core-contract.md` §4.
