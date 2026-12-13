"""Playwright lifecycle: browser per worker, one isolated BrowserContext per actor, cached login
(storage state), account pool leases, navigator (host guard -> goto -> wait for ready signal),
browser modes (fresh / persistent / attach, headed or headless).
"""
