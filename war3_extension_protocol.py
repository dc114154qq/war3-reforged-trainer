"""Backward-compatible import for war3_protocols.extension."""
import sys
from war3_protocols import extension

sys.modules[__name__] = extension
