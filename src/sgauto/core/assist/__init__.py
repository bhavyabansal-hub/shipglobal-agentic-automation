"""AGENT HOOK H3 (help desk). Assist protocol: core reports a Trouble (locator not found, not unique,
blocked, action not verified, precondition / result not met, session expired) and WAITS for a
Resolution (use candidate, recovered-retry, skip by human, app bug, give up). Core re-verifies every
answer itself; agent errors re-raise the original error. Default NoAssist always gives up.
See docs/02-architecture/agent-hooks.md.
"""

from sgauto.core.assist.desk import (
    MAX_TROUBLES_PER_TEST,
    TrackedTest,
    ask,
    assist_active,
    current_step,
    current_test,
    healed,
    rejected,
    set_assist,
    step_scope,
    track_test,
)
from sgauto.core.assist.types import (
    ALLOWED,
    Assist,
    AssistContext,
    EvidenceRefs,
    NoAssist,
    Resolution,
    ResolutionKind,
    StepInfo,
    Trouble,
    TroubleKind,
)

__all__ = [
    "ALLOWED",
    "MAX_TROUBLES_PER_TEST",
    "Assist",
    "AssistContext",
    "EvidenceRefs",
    "NoAssist",
    "Resolution",
    "ResolutionKind",
    "StepInfo",
    "TrackedTest",
    "Trouble",
    "TroubleKind",
    "ask",
    "assist_active",
    "current_step",
    "current_test",
    "healed",
    "rejected",
    "set_assist",
    "step_scope",
    "track_test",
]
