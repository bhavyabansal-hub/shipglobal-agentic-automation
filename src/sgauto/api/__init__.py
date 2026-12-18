"""API automation (Phase 8, D-57), like the API repo: one face per package, never mixed.

- `endpoints/<face>.py` (admin, vendor, franchise): the ONLY place API paths live, as
  `Endpoint(method, path)`. One file per face, so an admin path is never used for a vendor call.
- `<face>/<module>.py`: one client function per endpoint, using only its own face's endpoints;
  returns the raw response (tests assert, clients never do).
Built on sgauto.core.http. Empty until Phase 8.
"""
