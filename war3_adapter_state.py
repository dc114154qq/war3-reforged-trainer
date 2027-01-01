"""Backward-compatible import for war3_adapter.state."""
import sys
from war3_adapter import state

sys.modules[__name__] = state
