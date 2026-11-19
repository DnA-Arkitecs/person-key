"""Person Key: privacy-safe cross-channel identity keys and a fail-closed opt-out graph."""
__version__ = "1.0.0"

from .graph import Identity, IdentityGraph, OptOut  # noqa: E402
from .guard import SendDecision, SendGuard, StopList, StopListError  # noqa: E402
from .keys import Hasher, is_key  # noqa: E402
from .normalize import (name_core, normalize_domain, normalize_email, normalize_handle,  # noqa: E402
                        normalize_name)

__all__ = ["Hasher", "Identity", "IdentityGraph", "OptOut", "SendDecision", "SendGuard", "StopList",
           "StopListError", "is_key", "name_core", "normalize_domain", "normalize_email", "normalize_handle",
           "normalize_name"]
