"""Backward-compatible import for war3_adapter.runtime.object_registry."""
import sys
from war3_adapter.runtime import object_registry

sys.modules[__name__] = object_registry
