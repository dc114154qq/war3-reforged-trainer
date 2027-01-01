"""Backward-compatible import for war3_protocols.unit_field."""
import sys
from war3_protocols import unit_field

sys.modules[__name__] = unit_field
