"""Backward-compatible import for war3_maps.mpq."""
import sys
from war3_maps import mpq

sys.modules[__name__] = mpq
