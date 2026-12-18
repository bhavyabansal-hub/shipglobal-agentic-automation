"""Fingerprint = how to find ONE element: a scope (section / dialog / row) + ordered strategies.

Lives in `*_locators.py` files only. Text may hold `{placeholders}` filled at use time:

    ORDER_ROW = Scope(role="row", has_text="{order_id}")
    PRINT_LABEL = Fingerprint(scope=ORDER_ROW, role=("button", "Print Label"), css="td:last-child button")
    name_fingerprints(globals())   # last line of every *_locators.py: gives each its element key

Element key = `<panel>.<module>.<page>.<CONSTANT>` (from the module path), stable for memory/reports.
"""

from __future__ import annotations

import re
import string
from dataclasses import dataclass, replace
from typing import Any

from sgauto.core.constants import StrategyKind
from sgauto.core.errors import ConfigError

_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_TAG = re.compile(r"^[a-z][a-z0-9-]*$")
_LOCATOR_MODULE = re.compile(r"(?:^|\.)pages\.(?P<path>.+)_locators$")


def _fill(text: str | None, params: dict[str, Any]) -> str | None:
    if text is None or "{" not in text:
        return text
    try:
        return string.Formatter().vformat(text, (), params)
    except (KeyError, IndexError) as exc:
        raise ConfigError(f"locator text '{text}' needs a value for {exc}") from exc


@dataclass(frozen=True)
class Scope:
    """Where to look: a unique visible region. Built from role (+ name), or css, optionally
    narrowed by text it contains, inside an optional parent scope.

    `has_text` matches any part of the region's text, ignoring case ("ORD-1" also matches "ORD-12").
    `exact_text=True`: the region must contain an element whose WHOLE text is `has_text` (a table
    cell "ORD-1"), so "ORD-12" never matches.
    `literal=True`: its texts are product text found at run time, never a `{placeholder}`
    template (a row "Your order {order_id} is shipped")."""

    role: str | None = None
    name: str | None = None
    css: str | None = None
    has_text: str | None = None
    parent: Scope | None = None
    exact_text: bool = False
    literal: bool = False

    def __post_init__(self) -> None:
        if (self.role is None) == (self.css is None):
            raise ConfigError("a Scope needs exactly one of role= or css=")

    def with_params(self, params: dict[str, Any]) -> Scope:
        parent = self.parent.with_params(params) if self.parent else None
        if self.literal:
            return replace(self, parent=parent)
        return replace(
            self,
            name=_fill(self.name, params),
            css=_fill(self.css, params),
            has_text=_fill(self.has_text, params),
            parent=parent,
        )

    def inside(self, outer: Scope) -> Scope:
        """This scope, nested inside `outer` (outer becomes the top-most parent)."""
        return replace(self, parent=self.parent.inside(outer) if self.parent else outer)

    def describe(self) -> str:
        own = (
            f"role={self.role}" + (f" '{self.name}'" if self.name else "") if self.role else f"css={self.css}"
        )
        if self.has_text:
            own += f" with {'exact ' if self.exact_text else ''}text '{self.has_text}'"
        return f"{self.parent.describe()} > {own}" if self.parent else own


@dataclass(frozen=True)
class LocatorSpec:
    """One strategy and its value; what the agent proposes as a candidate (H3 USE_CANDIDATE)."""

    kind: str  # a StrategyKind value or a registered custom strategy
    value: str
    name: str | None = None  # role strategy: the accessible name; near_text: the target tag

    def describe(self) -> str:
        return f"{self.kind}={self.value}" + (f" '{self.name}'" if self.name else "")


@dataclass(frozen=True)
class Fingerprint:
    """Strategies are tried in this order: label -> role -> placeholder -> near_text -> css
    (then custom ones). Every match must be visible, enabled and unique inside the scope."""

    label: str | None = None
    role: tuple[str, str | None] | None = None  # (role, accessible name)
    placeholder: str | None = None
    near_text: tuple[str, str] | None = None  # (text, tag): the <tag> next to this text
    css: str | None = None
    extra: tuple[tuple[str, str], ...] = ()  # (custom strategy kind, value)
    scope: Scope | None = None
    exact: bool = True  # text matches whole and case-sensitive
    key: str = ""
    literal: bool = False  # own texts are product text from run time, never `{placeholder}` templates

    def __post_init__(self) -> None:
        if not self.specs():
            raise ConfigError("a Fingerprint needs at least one strategy")
        if self.near_text and not _TAG.match(self.near_text[1]):
            raise ConfigError(f"near_text target must be a tag name like 'button', got '{self.near_text[1]}'")

    def specs(self) -> list[LocatorSpec]:
        """The strategies this fingerprint has, in the order they are tried."""
        out: list[LocatorSpec] = []
        if self.label:
            out.append(LocatorSpec(StrategyKind.LABEL, self.label))
        if self.role:
            out.append(LocatorSpec(StrategyKind.ROLE, self.role[0], self.role[1]))
        if self.placeholder:
            out.append(LocatorSpec(StrategyKind.PLACEHOLDER, self.placeholder))
        if self.near_text:
            out.append(LocatorSpec(StrategyKind.NEAR_TEXT, self.near_text[0], self.near_text[1]))
        if self.css:
            out.append(LocatorSpec(StrategyKind.CSS, self.css))
        out.extend(LocatorSpec(kind, value) for kind, value in self.extra)
        return out

    def with_params(self, **params: Any) -> Fingerprint:
        """Fill `{placeholders}` (e.g. order_id=...) in every text, scope included."""
        if not params:
            return self
        if self.literal:
            return replace(self, scope=self.scope.with_params(params) if self.scope else None)
        role = (self.role[0], _fill(self.role[1], params)) if self.role else None
        near = (_fill(self.near_text[0], params) or "", self.near_text[1]) if self.near_text else None
        return replace(
            self,
            label=_fill(self.label, params),
            role=role,
            placeholder=_fill(self.placeholder, params),
            near_text=near,
            css=_fill(self.css, params),
            extra=tuple((k, _fill(v, params) or "") for k, v in self.extra),
            scope=self.scope.with_params(params) if self.scope else None,
        )

    def unfilled(self) -> set[str]:
        """Placeholders still waiting for a value, e.g. {'order_id'}."""
        texts: list[str | None] = []
        if not self.literal:
            texts += [self.label, self.placeholder, self.css, *(v for _k, v in self.extra)]
            texts += [self.role[1]] if self.role else []
            texts += [self.near_text[0]] if self.near_text else []
        scope = self.scope
        while scope is not None:
            if not scope.literal:
                texts += [scope.name, scope.css, scope.has_text]
            scope = scope.parent
        return {m for t in texts if t for m in _PLACEHOLDER.findall(t)}

    def within(self, outer: Scope) -> Fingerprint:
        """The same element, looked for inside `outer` (used by components)."""
        return replace(self, scope=self.scope.inside(outer) if self.scope else outer)

    def only(self, spec: LocatorSpec) -> Fingerprint:
        """A fingerprint with just one strategy (an agent candidate), same scope and key."""
        same = {"scope": self.scope, "exact": self.exact, "key": self.key, "literal": self.literal}
        kind = str(spec.kind)
        if kind == StrategyKind.ROLE:
            return Fingerprint(role=(spec.value, spec.name), **same)  # type: ignore[arg-type]
        if kind == StrategyKind.NEAR_TEXT:
            return Fingerprint(near_text=(spec.value, spec.name or ""), **same)  # type: ignore[arg-type]
        if kind in {StrategyKind.LABEL, StrategyKind.PLACEHOLDER, StrategyKind.CSS}:
            return Fingerprint(**{kind: spec.value}, **same)  # type: ignore[arg-type]
        return Fingerprint(extra=((kind, spec.value),), **same)  # type: ignore[arg-type]

    def describe(self) -> str:
        where = f" in {self.scope.describe()}" if self.scope else ""
        return f"{self.key or 'element'} ({', '.join(s.describe() for s in self.specs())}){where}"


def name_fingerprints(namespace: dict[str, Any]) -> None:
    """Give every UPPER_CASE Fingerprint in a `*_locators.py` module its element key.

    Call as the last line of the module: `name_fingerprints(globals())`.
    `sgauto.ui.pages.admin.services.service_details_locators` + `GO_LIVE`
    -> `admin.services.service_details.GO_LIVE`.
    """
    module = str(namespace.get("__name__", ""))
    match = _LOCATOR_MODULE.search(module)
    prefix = match.group("path") if match else module.rsplit(".", 1)[-1].removesuffix("_locators")
    for name, value in list(namespace.items()):
        if isinstance(value, Fingerprint) and name.isupper() and not value.key:
            namespace[name] = replace(value, key=f"{prefix}.{name}")
