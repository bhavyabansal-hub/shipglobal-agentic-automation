"""AGENT HOOK H3 (help desk). Assist protocol: core reports a Trouble (locator not found, not unique,
blocked, action not verified, precondition / result not met, session expired) and WAITS for a
Resolution (use candidate, recovered-retry, skip by human, app bug, give up). Core re-verifies every
answer itself; agent errors re-raise the original error. Default NoAssist always gives up.
See docs/02-architecture/agent-hooks.md.
"""
