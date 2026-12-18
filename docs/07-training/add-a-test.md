# How to add a test

1. **Folder:** admin only → `tests/ui/admin/<module>/` · vendor only → `tests/ui/vendor/<module>/` ·
   both panels → `tests/ui/workflows/<module>/` · several modules → `tests/ui/workflows/cross_module/`.
2. **Fixtures:** ask for actors and helpers by name (`admin`, `vendor`, `prepare`, `build`, `db`).
3. **Name** by behaviour: `test_vendor_sees_service_after_admin_makes_it_live`.
4. **Markers:** level + `ui` (or `api`) + panel + module (+ `tcms("<id>")`, `slow`, `visual` when relevant).
5. **Arrange:** data from builders with unique names; prerequisites from `prepare` (cooks).
6. **Act:** through actor flows (`admin.services.…`).
7. **Assert:** UI + DB (model method scoped to your ids) + rule (oracle); enums/messages, no magic values.
8. **No** sleeps, raw locators, raw SQL, raw URLs or credentials in the test.
9. Found a bug? Leave the test failing with a clear message (D-58): the run records it in the
   bug register (`docs/05-testing/bug-register.md`). Never `xfail` or `skip` it.
10. Update coverage in `docs/04-modules/<module>.md` §6.
