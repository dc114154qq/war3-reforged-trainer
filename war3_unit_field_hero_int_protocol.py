"""Backward-compatible import for war3_protocols.unit_field_hero_int."""
import sys
from war3_protocols import unit_field_hero_int

sys.modules[__name__] = unit_field_hero_int
