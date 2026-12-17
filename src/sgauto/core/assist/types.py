"""Help-desk types (H3): what the core reports when stuck, and the answers it accepts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from playwright.sync_api import Page

from sgauto.core.constants import Confidence, Level
from sgauto.core.errors import SgautoError
from sgauto.core.locators import LocatorSpec
from sgauto.core.observe import Observation, Observer
from sgauto.core.skills import SkillRegistry
from sgauto.core.state import RunState


class TroubleKind(StrEnum):
    LOCATOR_NOT_FOUND = "locator_not_found"
    LOCATOR_NOT_UNIQUE = "locator_not_unique"
    ACTION_NOT_VERIFIED = "action_not_verified"  # action happened, effect not seen
    BLOCKED = "blocked"  # popup / overlay covers the element, or the page is still busy
    PRECONDITION_NOT_MET = "precondition_not_met"  # wrong page or wrong state
    RESULT_NOT_MET = "result_not_met"  # step ran, result check failed
    SESSION_EXPIRED = "session_expired"


class ResolutionKind(StrEnum):
    USE_CANDIDATE = "use_candidate"  # "this is the element now"
    RECOVERED_RETRY = "recovered_retry"  # "I fixed the state, run it again"
    SKIP_STEP = "skip_step"  # only on a human's order; the test is reported, never passed
    APP_BUG = "app_bug"  # "the app is wrong" + evidence
    GIVE_UP = "give_up"  # the original error stands


_HEAL = {ResolutionKind.USE_CANDIDATE, ResolutionKind.RECOVERED_RETRY}
_END = {ResolutionKind.APP_BUG, ResolutionKind.GIVE_UP}

# Answers the core accepts per trouble (healing-and-recovery.md section 1). SKIP_STEP: humans only.
ALLOWED: dict[TroubleKind, frozenset[ResolutionKind]] = {
    TroubleKind.LOCATOR_NOT_FOUND: frozenset(_HEAL | _END),
    TroubleKind.LOCATOR_NOT_UNIQUE: frozenset(_HEAL | _END),
    TroubleKind.ACTION_NOT_VERIFIED: frozenset(_HEAL | _END),
    TroubleKind.BLOCKED: frozenset({ResolutionKind.RECOVERED_RETRY, ResolutionKind.GIVE_UP}),
    TroubleKind.PRECONDITION_NOT_MET: frozenset({ResolutionKind.RECOVERED_RETRY, ResolutionKind.GIVE_UP}),
    TroubleKind.RESULT_NOT_MET: frozenset(_END),  # a failing result is never "healed"
    TroubleKind.SESSION_EXPIRED: frozenset({ResolutionKind.RECOVERED_RETRY, ResolutionKind.GIVE_UP}),
}


@dataclass(frozen=True)
class StepInfo:
    name: str  # qualified method name, e.g. ServiceDetailsPage.make_live
    does: str
    needs: str  # the checks, in words
    result: str


@dataclass(frozen=True)
class EvidenceRefs:
    screenshot: Path | None = None
    observation: Observation | None = None


@dataclass(frozen=True)
class Trouble:
    kind: TroubleKind
    run_id: str
    test_id: str | None
    step: StepInfo | None
    actor: str | None
    element_key: str | None  # e.g. admin.services.service_details.GO_LIVE
    error: SgautoError  # the original error
    evidence: EvidenceRefs


@dataclass(frozen=True)
class Resolution:
    kind: ResolutionKind
    candidate: LocatorSpec | None = None  # for USE_CANDIDATE
    level: Level = Level.L1  # L1 memory, L2 Claude, L3 human
    confidence: Confidence | None = None  # graded by the agent's judge, not by Claude
    note: str = ""


@dataclass(frozen=True)
class AssistContext:
    """Safe handles only: the page (use core actions on it), observer, skills, run state.
    Never credentials."""

    page: Page | None
    observer: Observer | None
    skills: SkillRegistry
    run_state: RunState


class Assist(Protocol):
    def on_trouble(self, trouble: Trouble, ctx: AssistContext) -> Resolution: ...


class NoAssist:
    """Default: no agent plugged in. Always gives up, so tests behave like plain scripts."""

    def on_trouble(self, trouble: Trouble, ctx: AssistContext) -> Resolution:
        return Resolution(ResolutionKind.GIVE_UP, level=Level.L0)
