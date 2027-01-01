"""Bundled compatibility memory parsers and code-shape strategies.

These functions accept the existing host as an explicit dependency. They do
not choose a transport or load code from imported profiles. All game layouts
come from the active profile; orchestration remains in the feature services.
"""

from .components import ComponentReaders
from .natives import NativeReaders
from .objects import ObjectReaders
from .selection import SelectionReaders


class LegacyAdapterMethods(ComponentReaders, ObjectReaders, SelectionReaders, NativeReaders):
    """Preserve the legacy call surface while keeping each reader self-contained."""
