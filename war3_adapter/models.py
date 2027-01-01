"""Data returned by game memory readers. No trainer, transport or UI imports."""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

MEM_PRIVATE = 0x20000


@dataclass(frozen=True)
class ResourceProperty:
    kind: int
    address: int
    value: int
    owner_key: int


@dataclass(frozen=True)
class UnitCandidate:
    base: int
    score: int
    hp_current_address: int
    hp_max_address: int
    mp_current_address: int
    mp_max_address: int
    note: str
    hp_regen_address: int = 0
    mp_regen_address: int = 0
    owner_address: int = 0
    handle: int = 0
    unit_address: int = 0
    x_address: int = 0
    y_address: int = 0
    position_property_address: int = 0
    selection_source: str = ""
    selection_slot_address: int = 0
    unit_type_id: int = 0

    # Keep the immutable native result attached to the candidate that it
    # actually described. Other threads may replace the latest-session tuple.
    native_snapshot: PersistentNativeUnitSnapshot | None = field(default=None, compare=False, repr=False)

    @property
    def hp_visible_address(self) -> int:
        return self.hp_max_address

    @property
    def mp_visible_address(self) -> int:
        return self.mp_max_address


@dataclass(frozen=True)
class AbilityInstance:
    slot: int
    wrapper_address: int
    data_address: int
    wrapper_vtable: int
    data_vtable: int
    wrapper_tag_address: int
    wrapper_tag: int
    handle: int
    class_rawcode: int
    rawcode: int
    rawcode_address: int
    mirror_rawcode_address: int = 0
    data_cache_address: int = 0
    data_cache_pointer: int = 0

    @property
    def class_text(self) -> str:
        return format_rawcode(self.class_rawcode) if self.class_rawcode else ""

    @property
    def rawcode_text(self) -> str:
        return format_rawcode(self.rawcode) if self.rawcode else ""


@dataclass(frozen=True)
class NativeAbilityInternals:
    find_address: int
    begin_address: int
    add_address: int
    end_address: int
    refresh_address: int
    remove_address: int


@dataclass(frozen=True)
class PersistentNativeUnitSnapshot:
    handle: int
    unit_address: int
    owner: int
    owner_id: int
    type_id: int
    hp: float
    hp_max: float
    mp: float
    mp_max: float
    x: float
    y: float
    move_speed: float
    hero_level: int
    hero_xp: int
    strength: int
    agility: int
    intelligence: int
    item_ids: tuple[int, ...]
    item_charges: tuple[int, ...]
    item_handles: tuple[int, ...]
    item_addresses: tuple[int, ...]
    ability_ids: tuple[int, ...]
    ability_levels: tuple[int, ...]
    full_handle: int = 0
    owner_address: int = 0

    base_strength: int = 0
    base_agility: int = 0
    base_intelligence: int = 0
    item_full_handles: tuple[int, ...] = (0,) * 6
    hp_property: int = 0
    mp_property: int = 0
    hp_regen: float | None = None
    mp_regen: float | None = None
    component_mask: int = 0


def format_rawcode(raw: int) -> str:
    raw &= 0xFFFFFFFF
    data = struct.pack(">I", raw)
    if all(32 <= byte < 127 for byte in data):
        return data.decode("ascii")
    return f"0x{raw:08x}"
