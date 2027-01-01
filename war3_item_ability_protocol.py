"""Backward-compatible import for war3_protocols.item_ability."""
import sys
from war3_protocols import item_ability

sys.modules[__name__] = item_ability
