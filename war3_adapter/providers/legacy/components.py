from __future__ import annotations

import struct
from typing import Iterable

from war3_adapter.models import MEM_PRIVATE
from war3_adapter.profile import current_profile


class ComponentReaders:
    def _validated_owner_components(
        self,
        pm: ProcessMemory,
        owner: int,
        components: dict[str, tuple[int, int]],
    ) -> dict[str, tuple[int, int]]:
        _al = current_profile().section("layouts")
        valid: dict[str, tuple[int, int]] = {}
        unit_components = self._components_from_unit_object(pm, owner)
        for name, (wrapper, data) in components.items():
            if not wrapper:
                if unit_components.get(name) == (0, data):
                    valid[name] = (wrapper, data)
                continue
            try:
                vtable = pm.read_u64(wrapper)
                tag = pm.read_u64(wrapper + _al["component_list"]["tag"])
                wrapper_owner = pm.read_u64(wrapper + _al["component_list"]["owner"])
                wrapper_data = pm.read_u64(wrapper + _al["component_list"]["data"])
                data_vtable = pm.read_u64(data)
            except OSError:
                continue
            if (
                self.COMPONENT_NAMES.get(tag) == name
                and wrapper_owner == owner
                and wrapper_data == data
                and self._looks_like_vtable(vtable)
                and self._looks_like_vtable(data_vtable)
            ):
                valid[name] = (wrapper, data)
        return valid

    def _scan_component_index(
        self,
        pm: ProcessMemory,
    ) -> dict[int, dict[str, tuple[int, int]]]:
        _al = current_profile().section("layouts")
        components_by_owner: dict[int, dict[str, tuple[int, int]]] = {}
        patterns = tuple(
            (struct.pack("<Q", tag), tag, name)
            for tag, name in self.COMPONENT_NAMES.items()
        )
        tail_len = 7
        for region in pm.regions():
            if region.typ != MEM_PRIVATE or region.size > 16 * 1024 * 1024:
                continue
            offset = 0
            tail = b""
            while offset < region.size:
                size = min(4 * 1024 * 1024, region.size - offset)
                try:
                    block = tail + pm.read(region.base + offset, size)
                except OSError:
                    offset += size
                    tail = b""
                    continue
                block_base = region.base + offset - len(tail)
                for pattern, expected_tag, name in patterns:
                    search = 0
                    while True:
                        index = block.find(pattern, search)
                        if index < 0:
                            break
                        search = index + 1
                        tag_address = block_base + index
                        if tag_address < region.base:
                            continue
                        wrapper = tag_address - _al["component_list"]["tag"]
                        try:
                            vtable = pm.read_u64(wrapper)
                            tag = pm.read_u64(wrapper + _al["component_list"]["tag"])
                            owner = pm.read_u64(wrapper + _al["component_list"]["owner"])
                            data = pm.read_u64(wrapper + _al["component_list"]["data"])
                        except OSError:
                            continue
                        if tag != expected_tag or not self._sane_heap_ptr(owner):
                            continue
                        if not self._looks_like_vtable(vtable) or not self._sane_heap_ptr(data):
                            continue
                        try:
                            data_vtable = pm.read_u64(data)
                        except OSError:
                            continue
                        if not self._looks_like_vtable(data_vtable):
                            continue
                        components_by_owner.setdefault(owner, {}).setdefault(name, (wrapper, data))
                tail = block[-tail_len:]
                offset += size
        return components_by_owner

    def _scan_component_index_win10(
        self,
        pm: ProcessMemory,
    ) -> dict[int, dict[str, tuple[int, int]]]:
        _al = current_profile().section("layouts")
        # The backup reader overrides the host method with this very fallback.
        # Use the base parser explicitly to avoid re-entering it.
        components_by_owner = ComponentReaders._scan_component_index(self, pm)
        if components_by_owner:
            return components_by_owner

        pm.regions(force_refresh=True)
        patterns = tuple(
            (struct.pack("<Q", tag), tag, name)
            for tag, name in self.COMPONENT_NAMES.items()
        )
        for region in pm.regions():
            if region.typ != MEM_PRIVATE:
                continue
            tail = b""
            previous_end = 0
            for block_address, block in self._iter_readable_blocks_win10(
                pm,
                region.base,
                region.size,
            ):
                if previous_end != block_address:
                    tail = b""
                data = tail + block
                data_base = block_address - len(tail)
                for pattern, expected_tag, name in patterns:
                    search = 0
                    while True:
                        index = data.find(pattern, search)
                        if index < 0:
                            break
                        search = index + 1
                        tag_address = data_base + index
                        if tag_address < region.base:
                            continue
                        wrapper = tag_address - _al["component_list"]["tag"]
                        try:
                            vtable = pm.read_u64(wrapper)
                            tag = pm.read_u64(wrapper + _al["component_list"]["tag"])
                            owner = pm.read_u64(wrapper + _al["component_list"]["owner"])
                            component_data = pm.read_u64(wrapper + _al["component_list"]["data"])
                        except OSError:
                            continue
                        if tag != expected_tag or not self._sane_heap_ptr(owner):
                            continue
                        if (
                            not self._looks_like_vtable(vtable)
                            or not self._sane_heap_ptr(component_data)
                        ):
                            continue
                        try:
                            data_vtable = pm.read_u64(component_data)
                        except OSError:
                            continue
                        if not self._looks_like_vtable(data_vtable):
                            continue
                        components_by_owner.setdefault(owner, {}).setdefault(
                            name,
                            (wrapper, component_data),
                        )
                tail = data[-7:]
                previous_end = block_address + len(block)
        return components_by_owner

    def _iter_owner_component_wrappers(
        self,
        pm: ProcessMemory,
        owner: int,
    ) -> Iterable[tuple[str, int, int]]:
        _al = current_profile().section("layouts")
        start = owner - self.COMPONENT_WRAPPER_SCAN_BACK
        end = owner + self.COMPONENT_WRAPPER_SCAN_FORWARD
        for region in pm.regions():
            region_start = max(start, region.base)
            region_end = min(end, region.base + region.size)
            if region_end <= region_start:
                continue
            try:
                block = pm.read(region_start, region_end - region_start)
            except OSError:
                continue
            for tag, name in self.COMPONENT_NAMES.items():
                pattern = struct.pack("<Q", tag)
                search = 0
                while True:
                    index = block.find(pattern, search)
                    if index < 0:
                        break
                    search = index + 1
                    wrapper = region_start + index - _al["component_list"]["tag"]
                    if wrapper < start or wrapper >= end:
                        continue
                    try:
                        vtable = pm.read_u64(wrapper)
                        wrapper_owner = pm.read_u64(wrapper + _al["component_list"]["owner"])
                        data = pm.read_u64(wrapper + _al["component_list"]["data"])
                    except OSError:
                        continue
                    if wrapper_owner != owner:
                        continue
                    if not self._looks_like_vtable(vtable) or not self._sane_heap_ptr(data):
                        continue
                    try:
                        data_vtable = pm.read_u64(data)
                    except OSError:
                        continue
                    if not self._looks_like_vtable(data_vtable):
                        continue
                    yield name, wrapper, data

    def _iter_indexed_owner_component_wrappers(
        self,
        pm: ProcessMemory,
        owner: int,
    ) -> Iterable[tuple[str, int, int]]:
        from war3_adapter.runtime.object_registry import ObjectRegistry24268
        from war3_adapter.runtime.unit_components import read_unit_components
        if not owner:
            return
        registry = self._classic_object_registry or ObjectRegistry24268.attach(pm)
        self._classic_object_registry = registry
        for name, (wrapper, data) in read_unit_components(pm, registry, owner, self.COMPONENT_NAMES).items():
            yield name, wrapper, data

    def _components_from_unit_object(
        self,
        pm: ProcessMemory,
        owner: int,
    ) -> dict[str, tuple[int, int]]:
        identity = self._owner_component_identity(pm, owner)
        if identity is None:
            return {}
        _owner, _handle, unit = identity

        components: dict[str, tuple[int, int]] = {}
        for name, offset in self.UNIT_COMPONENT_DATA_OFFSETS.items():
            if name=='attack' and getattr(self,'_game_session',None) is not None:
                # The shared method consumes the already verified, per-build
                # native attack-component offset rather than the legacy layout.
                offset=self._game_session.profile.section('bridge_layout')['unit_attack']
            try:
                data = pm.read_u64(unit + offset)
                data_vtable = pm.read_u64(data) if self._sane_heap_ptr(data) else 0
            except OSError:
                continue
            if self._looks_like_vtable(data_vtable):
                components[name] = (0, data)
        return components

    def _unit_component_layout_matches_process(self, pm: ProcessMemory) -> bool:
        if self._unit_component_layout_confirmed:
            return True
        found_names: set[str] = set()
        for owner in self._unit_owner_index.values():
            direct = self._components_from_unit_object(pm, owner)
            if not direct:
                continue
            wrappers = {
                name: (wrapper, data)
                for name, wrapper, data in self._iter_owner_component_wrappers(pm, owner)
            }
            for name, (_wrapper, data) in direct.items():
                if wrappers.get(name, (0, 0))[1] == data:
                    found_names.add(name)
            if len(found_names) >= 2:
                self._unit_component_layout_confirmed = True
                return True
        return False

    def _owner_component_identity(
        self,
        pm: ProcessMemory,
        owner: int,
    ) -> tuple[int, int, int] | None:
        _al = current_profile().section("layouts")
        try:
            if pm.read_u64(owner + _al["component_list"]["tag"]) != self.UNIT_OWNER_TAG:
                return None
            handle = pm.read_u64(owner + _al["component_list"]["handle"])
            unit = pm.read_u64(owner + _al["component_list"]["data"])
            if not self._sane_heap_ptr(unit) or pm.read_u64(unit + _al["unit"]["full_handle"]) != handle:
                return None
        except OSError:
            return None
        return owner, handle, unit
