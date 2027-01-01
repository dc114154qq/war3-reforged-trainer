"""Compatibility entry point for the operation coverage audit."""
from war3_adapter.discovery.dependencies import *
from war3_adapter.discovery.dependencies import audit_inventory as _audit_inventory


def audit_inventory():
    from war3_operations import OPERATIONS
    return _audit_inventory(OPERATIONS)
