"""Reusable widget helpers: searchable dropdown, hidden select, date field, tabs, dialog (close
button; Escape refused for known-bug dialogs), data table with paging, carousel.
A toast is proven with `toast_shown` (only a toast that is new since the action counts).
Use as `from sgauto.core import widgets` → `widgets.searchable_dropdown(page, L.COUNTRY, "India")`.
"""

from sgauto.core.widgets.widgets import (
    close_dialog,
    find_row,
    hidden_select,
    open_tab,
    press_escape,
    searchable_dropdown,
    set_date,
    show_slide,
)

__all__ = [
    "close_dialog",
    "find_row",
    "hidden_select",
    "open_tab",
    "press_escape",
    "searchable_dropdown",
    "set_date",
    "show_slide",
]
