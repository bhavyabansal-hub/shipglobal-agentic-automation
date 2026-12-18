"""Safety guards: host guard (allowed hosts from root.yaml only), SQL guard (single SELECT
only), link guard (links typed into the app must be staging).
"""

from sgauto.core.guards.guards import assert_allowed_host, assert_safe_link, assert_safe_select

__all__ = ["assert_allowed_host", "assert_safe_link", "assert_safe_select"]
