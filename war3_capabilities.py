"""Backward-compatible import for war3_adapter.capabilities."""
import sys
from war3_adapter import capabilities

sys.modules[__name__] = capabilities
