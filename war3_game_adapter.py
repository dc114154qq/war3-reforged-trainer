"""Backward-compatible import for war3_adapter.adapter."""
import sys
from war3_adapter import adapter

sys.modules[__name__] = adapter
