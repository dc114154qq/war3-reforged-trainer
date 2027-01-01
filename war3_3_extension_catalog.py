"""Backward-compatible import for war3_adapter.extension_catalog."""
import sys
from war3_adapter import extension_catalog

sys.modules[__name__] = extension_catalog
