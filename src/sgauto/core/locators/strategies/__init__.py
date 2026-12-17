"""One function per locator strategy: `(root, spec, exact) -> Locator`. New strategies are added with
`register_strategy()`; the engine is not edited. Order: label -> role -> placeholder -> near text -> css.
"""

from __future__ import annotations

from collections.abc import Callable

from playwright.sync_api import Locator, Page

from sgauto.core.constants import StrategyKind
from sgauto.core.errors import ConfigError
from sgauto.core.locators.fingerprint import LocatorSpec

Root = Page | Locator
Strategy = Callable[[Root, LocatorSpec, bool], Locator]


def _label(root: Root, spec: LocatorSpec, exact: bool) -> Locator:
    return root.get_by_label(spec.value, exact=exact)


def _role(root: Root, spec: LocatorSpec, exact: bool) -> Locator:
    if spec.name is None:
        return root.get_by_role(spec.value)  # type: ignore[arg-type]  # role names are checked by Playwright
    return root.get_by_role(spec.value, name=spec.name, exact=exact)  # type: ignore[arg-type]


def _placeholder(root: Root, spec: LocatorSpec, exact: bool) -> Locator:
    return root.get_by_placeholder(spec.value, exact=exact)


def _near_text(root: Root, spec: LocatorSpec, exact: bool) -> Locator:
    """The <tag> inside the closest block around this text (e.g. the button in the same row)."""
    tag = spec.name or "*"
    text = root.get_by_text(spec.value, exact=exact)
    return text.locator(f"xpath=ancestor-or-self::*[.//{tag}][1]//{tag}")


def _css(root: Root, spec: LocatorSpec, exact: bool) -> Locator:
    return root.locator(spec.value)


_registry: dict[str, Strategy] = {
    StrategyKind.LABEL: _label,
    StrategyKind.ROLE: _role,
    StrategyKind.PLACEHOLDER: _placeholder,
    StrategyKind.NEAR_TEXT: _near_text,
    StrategyKind.CSS: _css,
}


def register_strategy(kind: str, strategy: Strategy) -> None:
    """Add a custom strategy, used through `Fingerprint(extra=((kind, value),))`."""
    if kind in _registry:
        raise ConfigError(f"locator strategy '{kind}' already exists")
    _registry[kind] = strategy


def build(root: Root, spec: LocatorSpec, exact: bool) -> Locator:
    strategy = _registry.get(str(spec.kind))
    if strategy is None:
        raise ConfigError(f"unknown locator strategy '{spec.kind}'")
    return strategy(root, spec, exact)
