"""Base classes: BasePage (route, is_ready, scoped locators), BaseComponent (scoped region), Route and
PageSignature (H7)."""

from sgauto.core.base.page import BaseComponent, BasePage
from sgauto.core.base.route import PageSignature, Route, match_route, register_route, routes

__all__ = ["BaseComponent", "BasePage", "PageSignature", "Route", "match_route", "register_route", "routes"]
