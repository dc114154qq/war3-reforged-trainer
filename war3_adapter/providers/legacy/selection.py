from __future__ import annotations

import math
import struct
from typing import Iterable

from war3_adapter.models import MEM_PRIVATE, ResourceProperty, UnitCandidate
from war3_adapter.profile import current_profile


class SelectionReaders:
    def _iter_owner_property_list(self, pm: ProcessMemory, owner: int) -> Iterable[int]:
        _al = current_profile().section("layouts")
        for list_offset, size_offset in ((_al["property"]["primary_list"], _al["property"]["primary_size"]), (_al["property"]["alternate_list"], _al["property"]["alternate_size"])):
            try:
                list_address = pm.read_u64(owner + list_offset)
                size_bytes = pm.read_u64(owner + size_offset)
            except OSError:
                continue
            # These pointers come from a known owner, not a heap scan. Windows
            # may place valid 64-bit allocations below 4 GiB on another PC.
            if not (0x10000 <= list_address < 0x800000000000 and list_address % 8 == 0):
                continue
            if not 0 < size_bytes <= 0x400:
                size_bytes = 0x100
            try:
                size = (int(size_bytes) + 7) & ~7
                block = pm.read(list_address, size)
                if len(block) == size:
                    for prop, in struct.iter_unpack('<Q', block):
                        if 0x10000 <= prop < 0x800000000000 and prop % 8 == 0:
                            yield prop
                    continue
            except (AttributeError, OSError):
                pass
            for entry_offset in range(0, int(size_bytes), 8):
                try:
                    prop = pm.read_u64(list_address + entry_offset)
                except OSError:
                    continue
                if 0x10000 <= prop < 0x800000000000 and prop % 8 == 0:
                    yield prop

    def _owner_properties(self, pm: ProcessMemory, owner: int) -> dict[int, int]:
        _al = current_profile().section("layouts")
        owner = int(owner)
        # Property membership can change without changing the owner address.
        # Read its bounded pointer lists; never reuse another read's mapping.
        properties: dict[int, int] = {}
        seen: set[int] = set()
        for prop in self._iter_owner_property_list(pm, owner):
            if prop in seen:
                continue
            seen.add(prop)
            try:
                tag = pm.read_u64(prop + _al["property"]["tag"])
                if pm.read_u64(prop + _al["property"]["owner"]) != owner:
                    continue
                if tag == self.PROP_TAG:
                    prop_kind = (pm.read_u64(prop + _al["property"]["kind_container"]) >> 32) & 0xFFFFFFFF
                    properties.setdefault(int(prop_kind), prop)
                elif tag == self.POSITION_PROP_TAG:
                    properties.setdefault(-1, prop)
            except OSError:
                continue
        return properties

    def _unit_object_from_owner(self, pm: ProcessMemory, owner: int, handle: int) -> int:
        layout = current_profile().section("registry")
        try:
            unit = pm.read_u64(owner + layout["owner_data"])
        except OSError:
            return 0
        if not (0x10000 <= unit < 0x800000000000 and unit % 8 == 0):
            return 0
        try:
            if handle and pm.read_u64(unit + layout["object_handle"]) != handle:
                return 0
        except OSError:
            return 0
        return unit

    def _candidate_from_owner(
        self,
        pm: ProcessMemory,
        owner: int,
        score: int,
        note: str,
        handle: int = 0,
        selection_source: str = "",
        selection_slot_address: int = 0,
    ) -> UnitCandidate | None:
        _al = current_profile().section("layouts")
        properties = self._owner_properties(pm, owner)
        hp_prop = properties.get(1)
        if hp_prop is None:
            self._last_selection_candidate_failure = {"stage": "hp_missing", "owner": owner}
            return None
        hp_current_address = hp_prop + self.SELECTED_HP_VALUE_OFFSET
        hp_regen_address = hp_prop + _al["property"]["regen"]
        hp_max_address = hp_prop + _al["property"]["maximum"]
        try:
            hp_current = pm.read_f32(hp_current_address)
            hp_limit = pm.read_f32(hp_max_address)
        except OSError as exc:
            self._last_selection_candidate_failure = {
                "stage": "hp_unreadable", "owner": owner, "property": hp_prop,
                "winerror": getattr(exc, "winerror", None),
            }
            return None
        if not self._valid_current_limit(hp_current, hp_limit):
            self._last_selection_candidate_failure = {
                "stage": "hp_invalid", "owner": owner, "property": hp_prop,
                "current": hp_current, "maximum": hp_limit,
            }
            return None

        mp_current_address = 0
        mp_regen_address = 0
        mp_max_address = 0
        mp_prop = properties.get(2)
        if mp_prop is not None:
            candidate_current = mp_prop + self.SELECTED_HP_VALUE_OFFSET
            candidate_max = mp_prop + _al["property"]["maximum"]
            try:
                mp_current = pm.read_f32(candidate_current)
                mp_limit = pm.read_f32(candidate_max)
            except OSError:
                mp_current = math.nan
                mp_limit = math.nan
            if self._valid_current_limit(mp_current, mp_limit):
                mp_current_address = candidate_current
                mp_regen_address = mp_prop + _al["property"]["regen"]
                mp_max_address = candidate_max

        suffix = f" owner=0x{owner:x} hp_kind=1"
        if mp_current_address:
            suffix += " mp_kind=2"
        else:
            suffix += " mp_kind=missing"
        position_property = properties.get(-1) or 0
        x_address = position_property + _al["property"]["position_x"] if position_property else 0
        y_address = position_property + _al["property"]["position_y"] if position_property else 0
        if position_property:
            suffix += " pos=prop^ucp"
        unit_address = self._unit_object_from_owner(pm, owner, handle)
        x_address, y_address = current_profile().adapter.units.candidate_position_addresses(
            unit_address, position_property)
        unit_type_id = 0
        if unit_address:
            suffix += f" unit=0x{unit_address:x}"
            try:
                unit_type_id = pm.read_u32(unit_address + _al["unit"]["rawcode"])
            except (OSError, AttributeError):
                unit_type_id = 0
        return UnitCandidate(
            base=hp_prop,
            score=score,
            hp_current_address=hp_current_address,
            hp_max_address=hp_max_address,
            mp_current_address=mp_current_address,
            mp_max_address=mp_max_address,
            note=note + suffix,
            hp_regen_address=hp_regen_address,
            mp_regen_address=mp_regen_address,
            owner_address=owner,
            handle=handle,
            unit_address=unit_address,
            unit_type_id=unit_type_id,
            x_address=x_address,
            y_address=y_address,
            position_property_address=position_property,
            selection_source=selection_source,
            selection_slot_address=selection_slot_address,
        )

    def _unit_owner_index_from_tag_addresses(
        self,
        pm: ProcessMemory,
        tag_addresses: Iterable[int],
    ) -> dict[int, int]:
        _al = current_profile().section("layouts")
        index: dict[int, int] = {}
        for tag_address in tag_addresses:
            owner = tag_address - _al["component_list"]["tag"]
            try:
                vtable = pm.read_u64(owner)
                handle = pm.read_u64(owner + _al["component_list"]["handle"])
                list_address = pm.read_u64(owner + _al["property"]["primary_list"])
            except OSError:
                continue
            if not self._looks_like_vtable(vtable):
                continue
            if not self._looks_like_unit_handle(handle):
                continue
            if not self._sane_heap_ptr(list_address):
                continue
            if self._property_from_owner(pm, owner, 1) is None:
                continue
            index[handle] = owner
        return index

    def _owner_for_handle(self, pm: ProcessMemory, handle: int) -> int | None:
        _al = current_profile().section("layouts")
        index = self._unit_owner_index
        owner = index.get(handle)
        if owner is not None:
            try:
                if pm.read_u64(owner + _al["component_list"]["handle"]) == handle and self._property_from_owner(pm, owner, 1):
                    return owner
            except OSError:
                pass
        index = self._build_unit_owner_index(pm)
        return index.get(handle)

    def _owner_for_unit_pointer(self, pm: ProcessMemory, unit: int, handle: int) -> int | None:
        _al = current_profile().section("layouts")
        if not self._sane_heap_ptr(unit) or not self._looks_like_unit_handle(handle):
            return None

        indexed = self._unit_owner_index.get(handle)
        if indexed is not None:
            try:
                if pm.read_u64(indexed + _al["component_list"]["handle"]) == handle and pm.read_u64(indexed + _al["component_list"]["data"]) == unit:
                    return indexed
            except OSError:
                pass

        pattern = struct.pack("<Q", unit)
        start_address = unit - self.UNIT_OWNER_POINTER_SEARCH_RADIUS
        end_address = unit + self.UNIT_OWNER_POINTER_SEARCH_RADIUS
        for region in pm.regions():
            if region.typ != MEM_PRIVATE or region.size > 1024 * 1024:
                continue
            if region.base + region.size < start_address or region.base > end_address:
                continue
            try:
                data = pm.read(region.base, region.size)
            except OSError:
                continue
            start = 0
            while True:
                hit = data.find(pattern, start)
                if hit < 0:
                    break
                owner = region.base + hit - _al["component_list"]["data"]
                try:
                    if (
                        self._looks_like_vtable(pm.read_u64(owner))
                        and pm.read_u64(owner + _al["component_list"]["tag"]) == self.UNIT_OWNER_TAG
                        and pm.read_u64(owner + _al["component_list"]["handle"]) == handle
                        and pm.read_u64(owner + _al["component_list"]["data"]) == unit
                        and self._property_from_owner(pm, owner, 1) is not None
                    ):
                        self._unit_owner_index[handle] = owner
                        return owner
                except OSError:
                    pass
                start = hit + 1
        return None

    def _owner_for_unit_pointer_win10(
        self,
        pm: ProcessMemory,
        unit: int,
        handle: int,
    ) -> int | None:
        _al = current_profile().section("layouts")
        owner = self._owner_for_unit_pointer(pm, unit, handle)
        if owner is not None:
            return owner

        pattern = struct.pack("<Q", unit)
        start_address = unit - self.UNIT_OWNER_POINTER_SEARCH_RADIUS
        end_address = unit + self.UNIT_OWNER_POINTER_SEARCH_RADIUS
        for region in pm.regions():
            if region.typ != MEM_PRIVATE or region.size > 64 * 1024 * 1024:
                continue
            if region.base + region.size < start_address or region.base > end_address:
                continue
            for block_address, data in self._iter_readable_blocks_win10(
                pm,
                region.base,
                region.size,
            ):
                start = 0
                while True:
                    hit = data.find(pattern, start)
                    if hit < 0:
                        break
                    candidate_owner = block_address + hit - _al["component_list"]["data"]
                    try:
                        if (
                            self._looks_like_vtable(pm.read_u64(candidate_owner))
                            and pm.read_u64(candidate_owner + _al["component_list"]["tag"]) == self.UNIT_OWNER_TAG
                            and pm.read_u64(candidate_owner + _al["component_list"]["handle"]) == handle
                            and pm.read_u64(candidate_owner + _al["component_list"]["data"]) == unit
                            and self._property_from_owner(pm, candidate_owner, 1) is not None
                        ):
                            self._unit_owner_index[handle] = candidate_owner
                            return candidate_owner
                    except OSError:
                        pass
                    start = hit + 1

        tag_addresses = self._scan_bytes_private_win10(
            pm,
            struct.pack("<Q", self.UNIT_OWNER_TAG),
        )
        broad_index = self._unit_owner_index_from_tag_addresses(pm, tag_addresses)
        self._unit_owner_index.update(broad_index)
        owner = broad_index.get(handle)
        if owner is None:
            return None
        try:
            if pm.read_u64(owner + _al["component_list"]["data"]) != unit:
                return None
        except OSError:
            return None
        return owner

    def _score_selected_handle_address(self, pm: ProcessMemory, address: int, handle: int, owner: int) -> int:
        _al = current_profile().section("layouts")
        if owner <= address < owner + _al["selection"]["owner_span"]:
            return -1000
        score = 0
        if 0x8000000000 <= address <= 0xFFFFFFFFFF:
            score += 120
        try:
            if pm.read_u64(address + _al["selection"]["score_handle_a"]) == handle:
                score += 35
            if pm.read_u64(address + _al["selection"]["score_handle_b"]) == handle:
                score += 35
        except OSError:
            pass
        if address % 4 == 0:
            score += 5
        return score

    def _selection_manager_unit_slots(
        self,
        pm: ProcessMemory,
        list_base: int,
    ) -> list[tuple[int, int]]:
        _al = current_profile().section("layouts")
        try:
            root = pm.read_u64(list_base + _al["selection"]["manager_list"])
            count = pm.read_u32(list_base + _al["selection"]["manager_count"])
        except OSError:
            return []
        if not 0 < count <= self.SELECTION_MANAGER_MAX_UNITS:
            return []
        if (root & 1) or not self._sane_heap_ptr(root):
            return []

        out: list[tuple[int, int]] = []
        node = root
        seen: set[int] = set()
        for _index in range(int(count)):
            if (node & 1) or not self._sane_heap_ptr(node) or node in seen:
                break
            seen.add(node)
            try:
                next_node = pm.read_u64(node + _al["selection"]["node_next"])
                unit = pm.read_u64(node + _al["selection"]["node_unit"])
            except OSError:
                break
            if self._sane_heap_ptr(unit):
                out.append((unit, node + _al["selection"]["node_unit"]))
            node = next_node
        return out

    def _read_selected_unit_type_id(self, pm: ProcessMemory, candidate: UnitCandidate) -> int:
        _al = current_profile().section("layouts")
        native = self._native_snapshot_for_candidate(candidate)
        if native is not None:
            return native.type_id
        if not candidate.unit_address:
            return 0
        primary = pm.read_u32(candidate.unit_address + _al["unit"]["rawcode"])
        # A unit's skin ID can differ from its runtime type ID, including after
        # a type edit or a skin selection. GetUnitTypeId reads only the latter.
        if not self._looks_like_item_rawcode(primary):
            return 0
        return primary

    def _iter_resource_properties(
        self,
        pm: ProcessMemory,
        tag_addresses: Iterable[int] | None = None,
    ) -> Iterable[ResourceProperty]:
        _al = current_profile().section("layouts")
        if tag_addresses is None:
            tag = struct.pack("<Q", self.RESOURCE_PROP_TAG)
            tag_addresses = pm.scan_bytes_private(tag, max_region_size=1024 * 1024)
        for tag_address in tag_addresses:
            base = tag_address - _al["legacy_resource"]["tag"]
            try:
                value64 = pm.read_u64(base)
                kind_a = pm.read_i32(base + _al["legacy_resource"]["kind_a"])
                kind_b = pm.read_i32(base + _al["legacy_resource"]["kind_b"])
                owner_key = pm.read_u64(base + _al["legacy_resource"]["owner_key"])
            except OSError:
                continue
            if kind_a != kind_b:
                continue
            if not 0 <= kind_a <= 0x1000:
                continue
            if value64 > 0x7FFFFFFF:
                continue
            if not self._sane_heap_ptr(owner_key):
                owner_key = 0
            yield ResourceProperty(kind_a, base, int(value64), owner_key)
