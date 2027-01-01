"""Backward-compatible import for war3_adapter.runtime.player_resources."""
import sys
from war3_adapter.runtime import player_resources

sys.modules[__name__] = player_resources
