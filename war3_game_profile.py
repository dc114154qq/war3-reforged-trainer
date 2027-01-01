"""Backward-compatible import for war3_adapter.profile."""
import sys
from war3_adapter import profile

sys.modules[__name__] = profile
