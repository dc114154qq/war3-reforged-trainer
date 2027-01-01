"""Backward-compatible import for war3_maps.objects."""
import sys
from war3_maps import objects

sys.modules[__name__] = objects
