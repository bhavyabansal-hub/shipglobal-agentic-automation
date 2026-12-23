"""BaseActor: one actor (admin_primary, vendor_secondary ...) with its own context, page and account.
Module flow groups (admin.services.*) attach to actors in sgauto.ui.actors.
"""

from sgauto.core.actors.actor import BaseActor

__all__ = ["BaseActor"]
