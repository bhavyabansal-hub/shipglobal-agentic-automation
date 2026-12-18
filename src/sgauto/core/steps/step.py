"""`@step(does, needs, result, effect, skill)` (H1) for page and flow methods.

    @step(does="Make the service live",
          needs=on_page(route) & has_text(L.STATUS_BADGE, msg.DRAFT),
          result=has_text(L.STATUS_BADGE, msg.LIVE),
          effect=Effect.CHANGES_DATA)
    def make_live(self) -> None: ...

needs / result may also be a function of the call (`lambda self, name: has_value(L.NAME, name)`).
The owner object must have `.page` (and may have `.actor_name`, `.route`).

What happens on a call: needs polled -> (help desk if not met) -> method runs (its actions verify
themselves) -> result polled -> (help desk: only APP_BUG / GIVE_UP / human skip) -> StepPassed
event + checkpoint. Flows (`*_flow.py`) must give an effect and are skills by default. Every
skill (flow, or a page step with `skill=True`) must say its effect: nothing is ever assumed
READ_ONLY, because recovery may only call READ_ONLY skills.
"""

from __future__ import annotations

import contextlib
import functools
import time
import types
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ParamSpec, TypeVar

from playwright.sync_api import Page

from sgauto.core.assist import (
    ResolutionKind,
    StepInfo,
    TroubleKind,
    ask,
    current_test,
    healed,
    rejected,
    step_scope,
)
from sgauto.core.config.loader import settings
from sgauto.core.constants import Effect, ms, seconds
from sgauto.core.errors import (
    ActionNotVerifiedError,
    ConfigError,
    PreconditionError,
    ResultNotMetError,
    SgautoError,
    WaitTimeoutError,
)
from sgauto.core.events import StepFailed, StepPassed, StepStarted, bus
from sgauto.core.observe import redact
from sgauto.core.skills import SkillSpec, inputs_model, skills
from sgauto.core.state import checkpoint, run_id
from sgauto.core.steps.checks import Check, CheckResult, on_page
from sgauto.core.wait import poll_until

_EVENT_MESSAGE_MAX = 500  # a failed step's message on the event bus
P = ParamSpec("P")
R = TypeVar("R")

CheckOrFactory = Check | Callable[..., Check] | None
_DEFAULT: Any = object()  # "pages: on_page(self.route)"


@dataclass(frozen=True)
class StepSpec:
    does: str
    needs: CheckOrFactory
    result: Check | Callable[..., Check]
    effect: Effect | None
    skill: bool | None
    timeout_s: float | None


class StepFunction[**P, R]:
    """The decorated method. Works as a normal method; registers skills when its class is built."""

    def __init__(self, fn: Callable[..., R], spec: StepSpec):
        self.fn = fn
        self.spec = spec
        self.name = fn.__qualname__
        self.is_skill = False
        functools.update_wrapper(self, fn)

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = f"{owner.__name__}.{name}"
        is_flow = owner.__module__.endswith("_flow")
        if is_flow and self.spec.effect is None:
            raise ConfigError(f"flow step {self.name} needs an effect= (READ_ONLY, CREATES_DATA ...)")
        self.is_skill = self.spec.skill if self.spec.skill is not None else is_flow
        if self.is_skill and self.spec.effect is None:
            raise ConfigError(f"skill step {self.name} needs an effect= (READ_ONLY, CHANGES_DATA ...)")
        if self.is_skill:
            _register_skill(owner, name, self)

    def __get__(self, obj: object, objtype: type | None = None) -> Any:
        if obj is None:
            return self
        return types.MethodType(self, obj)

    def __call__(self, owner: Any, *args: Any, **kwargs: Any) -> R:
        return _run(self, owner, args, kwargs)


def step(
    *,
    does: str,
    result: Check | Callable[..., Check],
    needs: CheckOrFactory = _DEFAULT,
    effect: Effect | None = None,
    skill: bool | None = None,
    timeout_s: float | None = None,
) -> Callable[[Callable[..., R]], StepFunction[Any, R]]:
    """Mark a page / flow method as a step. `result` is required (proof that it worked)."""
    if not does.strip():
        raise ConfigError("@step needs does= (plain words)")
    if result is None:
        raise ConfigError("@step needs result= (a check that proves the step worked)")

    def wrap(fn: Callable[..., R]) -> StepFunction[Any, R]:
        return StepFunction(fn, StepSpec(does, needs, result, effect, skill, timeout_s))

    return wrap


def _describe(check: CheckOrFactory) -> str:
    if check is _DEFAULT:
        return "on its page"
    if check is None:
        return "nothing"
    return check.describe() if isinstance(check, Check) else "(depends on the inputs)"


def _effect_of(fn: StepFunction[Any, Any]) -> Effect:
    if fn.spec.effect is None:  # __set_name__ refuses this first; never assume READ_ONLY
        raise ConfigError(f"skill step {fn.name} needs an effect=")
    return fn.spec.effect


def _register_skill(owner: type, method: str, fn: StepFunction[Any, Any]) -> None:
    missing = [a for a in ("panel", "module", "actor") if not isinstance(getattr(owner, a, None), str)]
    if missing:
        raise ConfigError(f"skill {fn.name}: class {owner.__name__} needs {', '.join(missing)} (str)")
    name = f"{owner.panel}.{owner.module}.{method}"  # type: ignore[attr-defined]
    skills.register(
        SkillSpec(
            name=name,
            actor=owner.actor,  # type: ignore[attr-defined]
            panel=owner.panel,  # type: ignore[attr-defined]
            module=owner.module,  # type: ignore[attr-defined]
            does=fn.spec.does,
            needs=_describe(fn.spec.needs),
            result=_describe(fn.spec.result),
            effect=_effect_of(fn),
            owner=owner,
            method=method,
            inputs_model=inputs_model(name, fn.fn),
        )
    )


def _resolve(
    check: CheckOrFactory, owner: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> Check | None:
    if check is _DEFAULT:
        route = getattr(owner, "route", None)
        return on_page(route) if route is not None else None
    if check is None or isinstance(check, Check):
        return check
    built = check(owner, *args, **kwargs)
    if not isinstance(built, Check):
        raise ConfigError(f"a needs/result function must return a Check, got {type(built).__name__}")
    return built


def _poll(check: Check, page: Page, timeout_s: float) -> CheckResult:
    """Poll until ok; return the last result. When the last look at the deadline could not tell
    (a re-render), look a moment longer for a sure answer. An earlier sure answer is never used:
    it may be from before the app had answered."""
    last: list[CheckResult] = []

    def attempt() -> bool:
        last[:] = [check.evaluate(page)]
        return last[0].ok

    def sure() -> bool:
        last[:] = [check.evaluate(page)]
        return not last[0].unknown

    with contextlib.suppress(WaitTimeoutError):
        poll_until(
            attempt, timeout_s=timeout_s, interval_s=seconds(settings().timing.poll), message=check.describe()
        )
    if last[0].unknown:
        with contextlib.suppress(WaitTimeoutError):
            poll_until(
                sure,
                timeout_s=seconds(settings().timing.result_grace),
                interval_s=seconds(settings().timing.poll),
                message=check.describe(),
            )
    return last[0]


def _run[R](fn: StepFunction[Any, R], owner: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> R:
    page: Page = owner.page
    actor = getattr(owner, "actor_name", None)
    needs = _resolve(fn.spec.needs, owner, args, kwargs)
    result = _resolve(fn.spec.result, owner, args, kwargs)
    if result is None:
        raise ConfigError(f"step {fn.name} has no result check")
    info = StepInfo(fn.name, fn.spec.does, needs.describe() if needs else "nothing", result.describe())
    track = current_test()
    common: dict[str, Any] = {
        "run_id": run_id(),
        "test_id": track.test_id,
        "step": fn.spec.does,
        "actor": actor,
    }
    timeouts = settings().root.defaults.timeouts_ms
    started = time.monotonic()
    bus().publish(StepStarted(**common))
    with step_scope(info, actor):
        try:
            if needs is not None:
                _ensure_needs(needs, page, info, seconds(timeouts.action))
            try:
                result.before_action(page)  # an old toast on screen never proves this step
                value = fn.fn(owner, *args, **kwargs)
                _ensure_result(result, page, info, fn.spec.timeout_s or seconds(timeouts.navigation))
            finally:
                result.after_action(page)  # judged: a shared check starts clean next time
        except Exception as exc:  # every failure ends the step in the report, not only ours
            code = exc.code if isinstance(exc, SgautoError) else type(exc).__name__
            bus().publish(
                StepFailed(**common, error_code=code, message=redact(str(exc))[:_EVENT_MESSAGE_MAX])
            )
            raise
    bus().publish(StepPassed(**common, duration_ms=int(ms(time.monotonic() - started))))
    if track.test_id:
        checkpoint(track.test_id, fn.spec.does)
    return value


def _ensure_needs(needs: Check, page: Page, info: StepInfo, timeout_s: float) -> None:
    seen = _poll(needs, page, timeout_s)
    if seen.ok:
        return
    error = PreconditionError(f"step '{info.does}' needs {seen.expected}; observed: {seen.observed}")
    answer = ask(TroubleKind.PRECONDITION_NOT_MET, error, page=page)
    if answer.kind is ResolutionKind.RECOVERED_RETRY:
        again = _poll(needs, page, timeout_s)
        if again.ok:
            healed(answer, element_key=None)
            return
        rejected(f"still not met after recovery: {again.observed}")
    raise error


def _ensure_result(result: Check, page: Page, info: StepInfo, timeout_s: float) -> None:
    seen = _poll(result, page, timeout_s)
    if seen.ok:
        return
    error: SgautoError
    if seen.unknown:  # element missing / not unique / page changing: the app was never judged
        # not asked: the help desk's only answers to a result are "app bug" or "give up", and
        # an unjudged result is never an app bug
        raise ActionNotVerifiedError(
            f"step '{info.does}': result could not be checked ({seen.expected}); observed: {seen.observed}"
        )
    else:
        error = ResultNotMetError(f"step '{info.does}': expected {seen.expected}; observed: {seen.observed}")
    ask(TroubleKind.RESULT_NOT_MET, error, page=page)  # only bug / give up / human skip: all raise
    raise error
