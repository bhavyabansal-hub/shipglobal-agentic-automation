"""Verified actions: click / fill / select / check / upload each confirm their effect. UI signals:
loader gone, toast, dialog state. No fixed sleeps anywhere.

    from sgauto.core import verified, ui_signals
"""

from sgauto.core.actions import ui_signals, verified

__all__ = ["ui_signals", "verified"]
