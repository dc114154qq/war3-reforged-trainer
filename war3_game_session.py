"""Backward-compatible import for war3_adapter.session."""
import sys
from war3_adapter import session

sys.modules[__name__] = session
