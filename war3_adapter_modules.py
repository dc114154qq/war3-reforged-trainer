"""Backward-compatible import for war3_adapter.registry."""
import sys
from war3_adapter import registry

sys.modules[__name__] = registry
