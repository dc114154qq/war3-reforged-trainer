"""Backward-compatible import for war3_maps.object_tables."""
import sys
from war3_maps import object_tables

sys.modules[__name__] = object_tables
