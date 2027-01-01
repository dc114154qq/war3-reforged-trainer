"""Backward-compatible import for war3_adapter.runtime.native_table."""
import sys
from war3_adapter.runtime import native_table

sys.modules[__name__] = native_table
