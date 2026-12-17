"""Skill registry (H2): business tasks the agent may call, filled by `@step(skill=True)` on flows.

Each skill knows its name (`<panel>.<module>.<method>`), actor, typed inputs (JSON schema from the
type hints), what it needs and proves (in words) and its effect. The agent turns skills into tools;
guards use `effect` (recovery may only use READ_ONLY skills).
"""

from __future__ import annotations

import inspect
import json
import threading
import typing
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError, create_model

from sgauto.core.constants import Effect
from sgauto.core.errors import ConfigError


@dataclass(frozen=True)
class SkillSpec:
    name: str  # admin.services.make_live
    actor: str
    panel: str
    module: str
    does: str
    needs: str
    result: str
    effect: Effect
    owner: type  # the flow class
    method: str
    inputs_model: type[BaseModel] = field(repr=False)

    @property
    def inputs(self) -> dict[str, Any]:
        """JSON schema of the inputs, e.g. {"service_id": {"type": "integer"}}."""
        return self.inputs_model.model_json_schema()

    def check_inputs(self, args: dict[str, Any]) -> dict[str, Any]:
        """Validated, typed arguments (ConfigError when the agent sends wrong ones). Checked as JSON,
        like the agent sends them: ISO dates and enum values work, "7" for an int does not."""
        try:
            return dict(self.inputs_model.model_validate_json(json.dumps(args, default=str)))
        except ValidationError as exc:
            raise ConfigError(
                f"wrong inputs for skill '{self.name}': {exc.error_count()} problem(s)"
            ) from exc


def inputs_model(name: str, fn: Callable[..., Any]) -> type[BaseModel]:
    """A strict pydantic model of the method's parameters (except self); every one must be typed."""
    hints = typing.get_type_hints(fn)
    fields: dict[str, Any] = {}
    for param in list(inspect.signature(fn).parameters.values())[1:]:
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            raise ConfigError(f"skill '{name}': *args / **kwargs are not allowed (inputs must be named)")
        if param.name not in hints:
            raise ConfigError(f"skill '{name}': parameter '{param.name}' needs a type hint")
        default = ... if param.default is inspect.Parameter.empty else param.default
        fields[param.name] = (hints[param.name], default)
    model_name = "".join(part.title() for part in name.replace(".", "_").split("_")) + "Inputs"
    return create_model(model_name, __config__=ConfigDict(extra="forbid", strict=True), **fields)


class SkillRegistry:
    def __init__(self) -> None:
        self._skills: dict[str, SkillSpec] = {}
        self._lock = threading.Lock()

    def register(self, spec: SkillSpec) -> None:
        with self._lock:
            old = self._skills.get(spec.name)
            if old is not None and (old.owner.__qualname__, old.method) != (
                spec.owner.__qualname__,
                spec.method,
            ):
                owners = f"{old.owner.__qualname__}, {spec.owner.__qualname__}"
                raise ConfigError(f"two skills named '{spec.name}' ({owners})")
            self._skills[spec.name] = spec

    def get(self, name: str) -> SkillSpec:
        try:
            return self._skills[name]
        except KeyError:
            raise ConfigError(f"unknown skill '{name}'") from None

    def for_actor(self, actor: str) -> list[SkillSpec]:
        return [s for s in self if s.actor == actor]

    def read_only(self) -> list[SkillSpec]:
        return [s for s in self if s.effect is Effect.READ_ONLY]

    def __iter__(self) -> Iterator[SkillSpec]:
        return iter(sorted(self._skills.values(), key=lambda s: s.name))

    def __len__(self) -> int:
        return len(self._skills)

    def __contains__(self, name: object) -> bool:
        return name in self._skills


skills = SkillRegistry()
