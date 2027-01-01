"""Backward-compatible import for war3_protocols.unit_bindings."""
import sys
from war3_protocols import unit_bindings

sys.modules[__name__] = unit_bindings
