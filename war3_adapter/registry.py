"""Bundled layout/algorithm providers; imported profiles contain data only.

These providers interpret memory. They do not select transport, retain game
objects, or decide equip/restore transactions. Data packs name only bundled
algorithms; instruction-patching implementations keep separate build approval.
"""

from .implementations import IMPLEMENTATIONS
from .providers.base import LayoutProvider
from .providers.equipment import EquipmentAdapter
from .providers.attack import AttackAdapter
from .providers.abilities import AbilityAdapter
from .providers.items import ItemAdapter
from .providers.units import UnitAdapter, SelectionAdapter
from .providers.effects import EffectAdapter, StatAdapter, IconAdapter
from .providers.talents import TalentAdapter
from .providers.components import ComponentAdapter


PROVIDERS = {
    "legacy_layout": ComponentAdapter,
    "equipment": EquipmentAdapter,
    "talents": TalentAdapter,
    "stat_details": StatAdapter,
    "direct_effect": EffectAdapter,
    "talent_icons": IconAdapter,
}


def _component_24332(profile):
    from war3_adapter.providers.build_24332 import ComponentAdapter24332
    return ComponentAdapter24332(profile)


# The fingerprint inventory is authoritative. Only the decoder differs for
# these two layouts. No factory name is imported from profile data.
_OVERRIDES = {
    "legacy_layout_24332_v1": _component_24332,
    "legacy_layout_24371_v2": _component_24332,
}
IMPLEMENTATION_PROVIDERS = {
    key: _OVERRIDES.get(key, PROVIDERS[family])
    for key, (family, _) in IMPLEMENTATIONS.items()
}
