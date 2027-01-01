"""Backward-compatible import for war3_protocols.ability_definition."""
import sys
from war3_protocols import ability_definition

sys.modules[__name__] = ability_definition
