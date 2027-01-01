"""Backward-compatible import for war3_protocols.ashen_verdict."""
import sys
from war3_protocols import ashen_verdict

sys.modules[__name__] = ashen_verdict
