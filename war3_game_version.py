"""Backward-compatible import for war3_adapter.version."""
import sys
from war3_adapter import version

sys.modules[__name__] = version
