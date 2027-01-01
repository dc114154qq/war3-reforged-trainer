"""Version selection, game layouts and session ownership. Discovery is loaded only on demand."""

from .adapter import GameAdapter
from .profile import GameProfile, ProfileCatalog, ProfileError, current_profile, load_profile, profile_scope
from .session import GameSession, SessionError, session_scope

__all__ = [
    "GameAdapter", "GameProfile", "GameSession", "ProfileCatalog", "ProfileError",
    "SessionError", "current_profile", "load_profile", "profile_scope", "session_scope",
]
