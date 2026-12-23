"""Routes and page signatures (H7): how to reach and recognise each page.

    ADMIN_SERVICE_DETAILS = register_route(Route(
        name="admin.services.details", panel="admin", module="services",
        path="/services/{service_id}", ready=visible(L.STATUS_BADGE),
        signature=PageSignature((L.STATUS_BADGE, L.GO_LIVE)),
    ))

Defined in `sgauto.domain.routes`; the observer reports the matching route name.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import SplitResult, quote, urlsplit

from sgauto.core.config.loader import settings
from sgauto.core.errors import ConfigError
from sgauto.core.locators import Fingerprint
from sgauto.core.observe import set_route_namer
from sgauto.core.steps.checks import Check

_PARAM = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
_MIN_SIGNATURE = 2
_MAX_SIGNATURE = 5
_TEXT_THEN_PARAM = 2  # re.split with one group gives text, param, text, param ...


@dataclass(frozen=True)
class PageSignature:
    """2-5 elements that together identify the page (for the agent's state detector)."""

    elements: tuple[Fingerprint, ...]

    def __post_init__(self) -> None:
        if not _MIN_SIGNATURE <= len(self.elements) <= _MAX_SIGNATURE:
            raise ConfigError(f"a page signature needs {_MIN_SIGNATURE}-{_MAX_SIGNATURE} elements")


@dataclass(frozen=True)
class Route:
    name: str  # admin.services.details
    panel: str
    module: str
    path: str  # relative to the panel URL, e.g. "/services/{service_id}"
    ready: Check | None = None
    signature: PageSignature | None = None
    _regex: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.path.startswith("/"):
            raise ConfigError(f"route {self.name}: path must start with '/'")
        pattern = "".join(
            "[^/]+" if i % _TEXT_THEN_PARAM else re.escape(part)
            for i, part in enumerate(_PARAM.split(self.path.rstrip("/") or "/"))
        )
        object.__setattr__(self, "_regex", re.compile(pattern))

    @property
    def params(self) -> tuple[str, ...]:
        return tuple(_PARAM.findall(self.path))

    def url(self, **params: Any) -> str:
        """The path with its parameters filled (URL-encoded), e.g. /services/42."""
        missing = set(self.params) - params.keys()
        if missing:
            raise ConfigError(f"route {self.name} needs {', '.join(sorted(missing))}")
        return _PARAM.sub(lambda m: quote(str(params[m.group(1)]), safe=""), self.path)

    def matches(self, url: str) -> bool:
        """True when the URL is this page: same host and port as the panel's URL, and the path after
        the panel's base path (e.g. /admin from the panel's URL in root.yaml) equals the route path."""
        parts = urlsplit(url)
        panel = _panel_url(self.panel)
        if panel is None or (parts.hostname, _port(parts)) != (panel.hostname, _port(panel)):
            return False  # another panel (or no URL for this panel): never this page
        base, path = panel.path.rstrip("/"), parts.path
        if base and not (path == base or path.startswith(base + "/")):
            return False
        rest = path[len(base) :].rstrip("/") or "/"
        return bool(self._regex.fullmatch(rest))


_DEFAULT_PORTS = {"http": 80, "https": 443}


def _port(parts: SplitResult) -> int | None:
    """None for the scheme's default port: https://h:443 and https://h are the same place, and so
    are http://h (in root.yaml) and https://h (where the server moves it). Any other port counts."""
    return None if parts.port == _DEFAULT_PORTS.get(parts.scheme) else parts.port


_routes: dict[str, Route] = {}
_lock = threading.Lock()


def register_route(route: Route) -> Route:
    with _lock:
        old = _routes.get(route.name)
        if old is not None and old != route:
            raise ConfigError(f"two routes named '{route.name}'")
        _routes[route.name] = route
    return route


def routes() -> list[Route]:
    return list(_routes.values())


def match_route(url: str, panel: str | None = None) -> Route | None:
    """The most specific registered route for this URL: fixed text beats a parameter
    (/services/new wins over /services/{service_id})."""
    hits = [r for r in _routes.values() if (panel is None or r.panel == panel) and r.matches(url)]
    return max(hits, key=lambda r: len(_PARAM.sub("", r.path)), default=None)


def _panel_url(panel: str) -> SplitResult | None:
    """The panel's base URL (panels in root.yaml, D-54); None when its URL is not set in root.yaml
    (doctor reports that). A panel root.yaml does not define is a typo: ConfigError, never a
    route that silently matches nothing (routes are built at import, before settings load, so
    this is checked on first use)."""
    s = settings()
    if panel not in s.panels:
        raise ConfigError(f"route panel '{panel}' is not in root.yaml (panels: {', '.join(s.panels)})")
    url = s.panel_urls.get(panel)
    return urlsplit(url) if url else None


def _route_name(url: str) -> str | None:
    route = match_route(url)
    return route.name if route else None


set_route_namer(_route_name)
