"""The help desk (H3): the core asks the plugged-in agent for help, WAITS, then checks the answer.

Safety net (agent-hooks.md H3):
- With no agent (NoAssist) the original error is raised at once: tests behave like plain scripts.
- Only answers allowed for the trouble kind are accepted; SKIP_STEP only from a human (L3);
  a failing result is never healed.
- The agent never says "passed": callers re-run and re-verify every answer themselves.
- Budget: at most 3 troubles per test; an agent error or a refused answer -> the original error.
- Safety stops are never hidden: a SafetyViolationError raised while the agent helps goes up
  unchanged, and after every answer the page is checked again (the agent may have left staging).
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Error, Page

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
from sgauto.core.config.loader import settings
from sgauto.core.constants import Level
from sgauto.core.errors import AppBehaviourError, SafetyViolationError, SgautoError, StepSkippedByHuman
from sgauto.core.events import HealRejected, StepHealed, TroubleRaised, TroubleResolved, bus
from sgauto.core.observe import observer_for, redact
from sgauto.core.skills import skills
from sgauto.core.state import artifacts_dir, run_id, run_state

_MAX_FILE_NAME = 80  # characters of a test id kept in a screenshot's file name

log = logging.getLogger(__name__)

_assist: Assist = NoAssist()


def set_assist(assist: Assist | None) -> None:
    """Plug in the agent (once per worker). None = back to NoAssist."""
    global _assist  # noqa: PLW0603 - one plug-in point by design
    _assist = assist if assist is not None else NoAssist()


def assist_active() -> bool:
    return not isinstance(_assist, NoAssist)


@dataclass
class TrackedTest:
    """What happened in the current test: troubles asked and heals accepted."""

    test_id: str | None
    troubles: int = 0
    heals: list[Resolution] = field(default_factory=list)


_track: ContextVar[TrackedTest | None] = ContextVar("sg_test", default=None)
_step: ContextVar[StepInfo | None] = ContextVar("sg_step", default=None)
_actor: ContextVar[str | None] = ContextVar("sg_actor", default=None)


@contextlib.contextmanager
def track_test(test_id: str) -> Iterator[TrackedTest]:
    """Wrap one test (the pytest plugin does this): events, checkpoints and the trouble budget
    belong to this test."""
    token = _track.set(TrackedTest(test_id))
    try:
        yield _track.get()  # type: ignore[misc]  # just set
    finally:
        _track.reset(token)


def current_test() -> TrackedTest:
    track = _track.get()
    return track if track is not None else TrackedTest(None)  # outside a test: nothing kept


def current_step() -> StepInfo | None:
    return _step.get()


@contextlib.contextmanager
def step_scope(info: StepInfo, actor: str | None) -> Iterator[None]:
    step_token, actor_token = _step.set(info), _actor.set(actor)
    try:
        yield
    finally:
        _step.reset(step_token)
        _actor.reset(actor_token)


def _evidence(page: Page | None, n: int, test_id: str | None) -> EvidenceRefs:
    """Screenshot + observation, each when it can be had: evidence never replaces the real error
    (a blocked folder, a full disk, a closed page)."""
    if page is None:
        return EvidenceRefs()
    shot: Path | None = None
    try:
        folder = artifacts_dir() / "troubles"
        folder.mkdir(exist_ok=True)
        name = "".join(c if c.isalnum() else "_" for c in (test_id or "no-test"))[-_MAX_FILE_NAME:]
        shot = folder / f"{name}-{n}.png"
        page.screenshot(path=str(shot), timeout=settings().timing.capture)
    except (Error, OSError) as exc:
        log.warning("no screenshot for this trouble: %s", type(exc).__name__)
        shot = None
    observer = observer_for(page)
    try:
        seen = observer.observe(page) if observer else None
    except Error as exc:
        log.warning("no observation for this trouble: %s", type(exc).__name__)
        seen = None
    return EvidenceRefs(shot, seen)


def ask(
    kind: TroubleKind,
    error: SgautoError,
    *,
    page: Page | None,
    element_key: str | None = None,
) -> Resolution:
    """Ask for help. Returns only USE_CANDIDATE or RECOVERED_RETRY (the caller re-runs and
    re-verifies); every other outcome raises: the original error, AppBehaviourError or
    StepSkippedByHuman."""
    if isinstance(_assist, NoAssist):
        raise error
    track = current_test()
    if track.troubles >= settings().agent.budgets.troubles_per_test:  # agent.yaml (D-61)
        log.info("trouble budget used up for %s; not asking", track.test_id)
        raise error
    track.troubles += 1
    run, step, actor = run_id(), _step.get(), _actor.get()
    trouble = Trouble(
        kind=kind,
        run_id=run,
        test_id=track.test_id,
        step=step,
        actor=actor,
        element_key=element_key,
        error=error,
        evidence=_evidence(page, track.troubles, track.test_id),
    )
    common: dict[str, Any] = {
        "run_id": run,
        "test_id": track.test_id,
        "step": step.does if step else None,
        "actor": actor,
    }
    bus().publish(TroubleRaised(**common, error_code=error.code, message=redact(str(error))))
    ctx = AssistContext(page, observer_for(page) if page else None, skills, run_state())
    try:
        answer = _assist.on_trouble(trouble, ctx)
    except SafetyViolationError:
        raise  # the run must stop (exit 3), never turned into "agent error"
    except Exception:
        log.exception("the agent failed while helping; the original error stands")
        bus().publish(HealRejected(**common, reason="agent error"))
        raise error from None
    if ctx.observer is not None:
        ctx.observer.raise_if_unsafe()  # whatever the agent did must not have left staging
    if not isinstance(answer, Resolution) or not _allowed(kind, answer):
        reason = f"answer {getattr(answer, 'kind', answer)!s} not allowed for {kind}"
        bus().publish(HealRejected(**common, reason=reason))
        raise error
    bus().publish(TroubleResolved(**common, resolution=answer.kind, level=answer.level))
    if answer.kind is ResolutionKind.APP_BUG:
        raise AppBehaviourError(f"{answer.note or 'the app behaves wrongly'} ({error})") from error
    if answer.kind is ResolutionKind.SKIP_STEP:
        raise StepSkippedByHuman(answer.note or "skipped by a human") from error
    if answer.kind is ResolutionKind.GIVE_UP:
        raise error
    return answer


def _allowed(kind: TroubleKind, answer: Resolution) -> bool:
    if answer.kind is ResolutionKind.SKIP_STEP:
        return answer.level is Level.L3
    if answer.kind is ResolutionKind.USE_CANDIDATE and answer.candidate is None:
        return False
    return answer.kind in ALLOWED[kind]


def healed(answer: Resolution, *, element_key: str | None) -> None:
    """The caller re-ran and re-verified an answer: record the heal (report status 'healed')."""
    track = current_test()
    track.heals.append(answer)
    step = _step.get()
    bus().publish(
        StepHealed(
            run_id=run_id(),
            test_id=track.test_id,
            step=step.does if step else None,
            actor=_actor.get(),
            level=answer.level,
            confidence=answer.confidence,
            element=element_key or "",
        )
    )


def rejected(reason: str) -> None:
    """The caller tried an answer and it did not hold: report it (the original error is raised)."""
    track, step = current_test(), _step.get()
    bus().publish(
        HealRejected(
            run_id=run_id(),
            test_id=track.test_id,
            step=step.does if step else None,
            actor=_actor.get(),
            reason=redact(reason),
        )
    )
