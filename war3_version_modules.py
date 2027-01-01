"""Backward-compatible import for war3_adapter.implementations."""
import sys
from war3_adapter import implementations

sys.modules[__name__] = implementations
