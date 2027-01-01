"""Backward-compatible import for war3_protocols.ability."""
import sys
from war3_protocols import ability

sys.modules[__name__] = ability
