"""Backward-compatible import for war3_adapter.discovery.core."""
import sys
from war3_adapter.discovery import core

sys.modules[__name__] = core
