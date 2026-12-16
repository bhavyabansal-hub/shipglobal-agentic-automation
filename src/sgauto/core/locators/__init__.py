"""Smart locators. Fingerprint = scope + ordered strategies (label -> role -> placeholder -> near
text -> css). Match must be visible + enabled + unique. Last-working-strategy cache, drift log.
AGENT HOOK H5: fingerprint capture on every successful locate (sink).
"""
