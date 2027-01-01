"""Backward-compatible import for war3_adapter.discovery.resolver."""
import sys
from war3_adapter.discovery import resolver

sys.modules[__name__] = resolver
