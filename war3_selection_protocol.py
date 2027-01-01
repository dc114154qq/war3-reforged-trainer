"""Backward-compatible import for war3_protocols.selection."""
import sys
from war3_protocols import selection

sys.modules[__name__] = selection
