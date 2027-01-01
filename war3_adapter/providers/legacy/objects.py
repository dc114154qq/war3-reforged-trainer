from __future__ import annotations

from dataclasses import replace
import struct
from typing import Iterable

from war3_adapter.models import MEM_PRIVATE, AbilityInstance, UnitCandidate
from war3_adapter.profile import current_profile


class ObjectReaders:
    def _near_ability_instances_from_candidate(
        self,
        pm: ProcessMemory,
        candidate: UnitCandidate,
        component_rawcodes: set[int],
    ) -> tuple[list[AbilityInstance], set[int]]:
        _al = current_profile().section("layouts")
        start = candidate.owner_address - self.ABILITY_WRAPPER_SCAN_BACK
        end = candidate.owner_address + self.ABILITY_WRAPPER_SCAN_FORWARD
        instances: list[AbilityInstance] = []
        seen_wrappers: set[int] = set()
        for region in pm.regions():
            region_start = max(start, region.base)
            region_end = min(end, region.base + region.size)
            if region_end - region_start < 0x98:
                continue
            try:
                data = pm.read(region_start, region_end - region_start)
            except OSError:
                continue
            first = (8 - ((region_start - candidate.owner_address) & 7)) & 7
            for offset in range(first, len(data) - (_al["component_list"]["data"] + 7), 8):
                wrapper = region_start + offset
                try:
                    vtable = struct.unpack_from("<Q", data, offset)[0]
                    tag = struct.unpack_from("<Q", data, offset + _al["component_list"]["tag"])[0]
                    owner = struct.unpack_from("<Q", data, offset + _al["component_list"]["owner"])[0]
                    ability_data = struct.unpack_from("<Q", data, offset + _al["component_list"]["data"])[0]
                except struct.error:
                    continue
                if owner != candidate.owner_address:
                    continue
                if not self._looks_like_vtable(vtable) or not self._sane_heap_ptr(ability_data):
                    continue
                class_rawcode = (tag >> 32) & 0xFFFFFFFF
                if class_rawcode in component_rawcodes or not self._looks_like_rawcode(class_rawcode):
                    continue
                instance = self._ability_instance_from_wrapper(pm, candidate, wrapper, component_rawcodes)
                if instance is None:
                    continue
                seen_wrappers.add(wrapper)
                instances.append(instance)
        return instances, seen_wrappers

    def _item_objects_from_handles(
        self,
        pm: ProcessMemory,
        handles: Iterable[int],
        owner: int = 0,
    ) -> dict[int, int]:
        _al = current_profile().section("layouts")
        adapter = current_profile().adapter.items
        item_layout = adapter.layout
        component_layout = adapter.component_layout
        wanted = {
            int(handle)
            for handle in handles
            if int(handle) and int(handle) != 0xFFFFFFFFFFFFFFFF
        }
        if not wanted:
            return {}
        found: dict[int, int] = {}
        session = getattr(self,"_game_session",None)
        if session is not None:
            from war3_adapter.session import FullHandle
            registry = self._classic_object_registry
            if registry is None:raise RuntimeError("物品解析会话尚未完成校验")
            for handle in wanted:
                try:
                    ref=session.bind_item(pm,registry,FullHandle(handle))
                    found[handle]=session.resolve(pm,registry,ref)
                except (OSError,RuntimeError,ValueError):continue
            return found
        # 3.0 inventory entries contain the full object handle. Resolve it
        # through the verified engine registry before considering any legacy
        # owner-local or process-region search.
        registry = getattr(self, "_classic_object_registry", None)
        if registry is not None:
            for handle in tuple(wanted):
                try:
                    owner_address = registry.resolve_handle(pm, handle)
                    if (
                        pm.read_u64(owner_address + component_layout["tag"]) == self.ITEM_OWNER_TAG
                        and pm.read_u64(owner_address + component_layout["handle"]) == handle
                    ):
                        item = pm.read_u64(owner_address + component_layout["data"])
                        if (
                            self._sane_heap_ptr(item)
                            and self._looks_like_vtable(pm.read_u64(item))
                            and pm.read_u64(item + item_layout["full_handle"]) == handle
                            and self._looks_like_item_rawcode(pm.read_u32(item + item_layout["rawcode"]))
                            and pm.read_u32(item + item_layout["rawcode"]) == pm.read_u32(item + item_layout["rawcode_mirror"])
                        ):
                            found[handle] = item
                            self._item_object_cache[handle] = item
                            wanted.remove(handle)
                except (OSError, RuntimeError):
                    continue
            # A verified 3.0 registry is authoritative. Falling through to
            # legacy region scans would reintroduce stale-handle ambiguity.
            return found
        if not wanted:
            return found
        for handle in list(wanted):
            item = self._item_object_cache.get(handle, 0)
            if not item:
                continue
            try:
                if self._looks_like_vtable(pm.read_u64(item)) and pm.read_u64(item + item_layout["full_handle"]) == handle:
                    found[handle] = item
                else:
                    self._item_object_cache.pop(handle, None)
            except OSError:
                self._item_object_cache.pop(handle, None)
        missing = wanted.difference(found)
        if not missing:
            return found
        if owner:
            start = owner - _al["item"]["owner_scan_radius"]
            end = owner + _al["item"]["owner_scan_radius"]
            for region in pm.regions():
                if not missing:
                    break
                region_start = max(start, region.base)
                region_end = min(end, region.base + region.size)
                if region_end - region_start < 0x98:
                    continue
                try:
                    data = pm.read(region_start, region_end - region_start)
                except OSError:
                    continue
                first = (8 - ((region_start - owner) & 7)) & 7
                for offset in range(first, len(data) - (_al["component_list"]["data"] + 7), 8):
                    if not missing:
                        break
                    try:
                        tag = struct.unpack_from("<Q", data, offset + component_layout["tag"])[0]
                        handle = struct.unpack_from("<Q", data, offset + component_layout["handle"])[0]
                        item = struct.unpack_from("<Q", data, offset + component_layout["data"])[0]
                    except struct.error:
                        continue
                    if tag != self.ITEM_OWNER_TAG or handle not in missing:
                        continue
                    try:
                        if (
                            self._sane_heap_ptr(item)
                            and self._looks_like_vtable(pm.read_u64(item))
                            and pm.read_u64(item + item_layout["full_handle"]) == handle
                            and self._looks_like_rawcode(pm.read_u32(item + item_layout["rawcode"]))
                            and pm.read_u32(item + item_layout["rawcode"]) == pm.read_u32(item + item_layout["rawcode_mirror"])
                        ):
                            found[handle] = item
                            self._item_object_cache[handle] = item
                            missing.remove(handle)
                    except OSError:
                        continue
        if not missing:
            return found
        patterns = {struct.pack("<Q", handle): handle for handle in missing}
        tail_len = 7
        for region in pm.regions():
            if len(found) == len(wanted):
                break
            if region.typ != MEM_PRIVATE or region.size > 1024 * 1024:
                continue
            offset = 0
            tail = b""
            while offset < region.size and len(found) < len(wanted):
                size = min(4 * 1024 * 1024, region.size - offset)
                try:
                    data = tail + pm.read(region.base + offset, size)
                except OSError:
                    offset += size
                    tail = b""
                    continue
                base = region.base + offset - len(tail)
                for pattern, handle in patterns.items():
                    if handle in found:
                        continue
                    start = 0
                    while True:
                        idx = data.find(pattern, start)
                        if idx < 0:
                            break
                        address = base + idx
                        if address >= region.base:
                            item = address - component_layout["tag"]
                            try:
                                if (
                                    self._looks_like_vtable(pm.read_u64(item))
                                    and pm.read_u64(item + item_layout["full_handle"]) == handle
                                    and self._looks_like_rawcode(pm.read_u32(item + item_layout["rawcode"]))
                                    and pm.read_u32(item + item_layout["rawcode"]) == pm.read_u32(item + item_layout["rawcode_mirror"])
                                ):
                                    found[handle] = item
                                    self._item_object_cache[handle] = item
                                    break
                            except OSError:
                                pass
                        start = idx + 1
                tail = data[-tail_len:]
                offset += size
        return found

    def _find_ability_runtime_template(
        self,
        pm: ProcessMemory,
        rawcode: int,
        *,
        excluded_wrappers: set[int] | None = None,
        excluded_data: set[int] | None = None,
    ) -> AbilityInstance | None:
        _al = current_profile().section("layouts")
        excluded_wrappers = excluded_wrappers or set()
        excluded_data = excluded_data or set()
        component_rawcodes = {tag >> 32 for tag in self.COMPONENT_TAGS.values()}
        seen_data: set[int] = set()
        seen_wrappers: set[int] = set()
        rawcode_pattern = struct.pack("<I", rawcode & 0xFFFFFFFF)
        for rawcode_address in pm.scan_bytes_private(rawcode_pattern, max_region_size=8 * 1024 * 1024):
            data = rawcode_address - _al["ability"]["rawcode"]
            if data in seen_data or data in excluded_data:
                continue
            seen_data.add(data)
            try:
                data_vtable = pm.read_u64(data)
                unit = pm.read_u64(data + _al["ability"]["unit_owner"])
                data_rawcode = pm.read_u32(data + _al["ability"]["rawcode"])
                mirror_rawcode = pm.read_u32(data + _al["ability"]["mirror_rawcode"])
                data_cache_pointer = pm.read_u64(data + _al["ability"]["data_cache"])
            except OSError:
                continue
            if data_rawcode != rawcode or mirror_rawcode != rawcode:
                continue
            if not self._looks_like_vtable(data_vtable) or not self._sane_heap_ptr(unit):
                continue
            for data_ref in pm.scan_bytes_private(struct.pack("<Q", data), max_region_size=8 * 1024 * 1024):
                wrapper = data_ref - _al["component_list"]["data"]
                if wrapper in seen_wrappers or wrapper in excluded_wrappers:
                    continue
                seen_wrappers.add(wrapper)
                try:
                    wrapper_vtable = pm.read_u64(wrapper)
                    tag = pm.read_u64(wrapper + _al["component_list"]["tag"])
                    owner = pm.read_u64(wrapper + _al["component_list"]["owner"])
                    wrapper_data = pm.read_u64(wrapper + _al["component_list"]["data"])
                    handle = pm.read_u64(wrapper + _al["component_list"]["handle"])
                except OSError:
                    continue
                if wrapper_data != data:
                    continue
                if not self._looks_like_vtable(wrapper_vtable) or not self._sane_heap_ptr(owner):
                    continue
                source_candidate = self._ability_template_source_candidate(pm, owner, unit)
                if source_candidate is None:
                    continue
                if self._find_engine_ability_data(pm, source_candidate, rawcode) != data:
                    continue
                class_rawcode = (tag >> 32) & 0xFFFFFFFF
                if class_rawcode in component_rawcodes or not self._looks_like_rawcode(class_rawcode):
                    continue
                return AbilityInstance(
                    slot=0,
                    wrapper_address=wrapper,
                    data_address=data,
                    wrapper_vtable=wrapper_vtable,
                    data_vtable=data_vtable,
                    wrapper_tag_address=wrapper + _al["component_list"]["tag"],
                    wrapper_tag=tag,
                    handle=handle,
                    class_rawcode=class_rawcode,
                    rawcode=rawcode,
                    rawcode_address=data + _al["ability"]["rawcode"],
                    mirror_rawcode_address=data + _al["ability"]["mirror_rawcode"],
                    data_cache_address=data + _al["ability"]["data_cache"],
                    data_cache_pointer=data_cache_pointer if self._sane_heap_ptr(data_cache_pointer) else 0,
                )
        return None

    def _ability_instance_from_data_for_candidate(
        self,
        pm: ProcessMemory,
        candidate: UnitCandidate,
        data_address: int,
        rawcode: int,
    ) -> AbilityInstance | None:
        _al = current_profile().section("layouts")
        if self._native_snapshot_for_candidate(candidate) is not None:
            instance, _, _ = self._native_ability_metadata(candidate, rawcode)
            return instance if instance.data_address == data_address else None
        if self._ability_data_instance_for_candidate(
            pm,
            candidate,
            data_address,
            rawcode,
        ) is None:
            return None
        component_rawcodes = {tag >> 32 for tag in self.COMPONENT_TAGS.values()}
        cache_key = (candidate.handle, data_address, rawcode)
        cached = self._ability_instance_by_data.get(cache_key)
        if cached is not None:
            refreshed = self._ability_instance_from_wrapper(
                pm,
                candidate,
                cached.wrapper_address,
                component_rawcodes,
            )
            if (
                refreshed is not None
                and refreshed.data_address == data_address
                and refreshed.rawcode == rawcode
            ):
                return replace(refreshed, slot=cached.slot)
            self._ability_instance_by_data.pop(cache_key, None)

        data_pattern = struct.pack("<Q", data_address)
        near_start = max(0, candidate.owner_address - 0x05000000)
        near_end = candidate.owner_address + 0x00800000
        near_refs = self._scan_bytes_private_between(pm, data_pattern, near_start, near_end)
        if not near_refs and self._persistent_native_initialized:
            # A persistent native unit must never widen an instance lookup
            # after the bounded owner-local search fails.
            return None
        all_refs = near_refs or pm.scan_bytes_private(data_pattern, max_region_size=8 * 1024 * 1024)
        for data_ref in all_refs:
            wrapper = data_ref - _al["component_list"]["data"]
            instance = self._ability_instance_from_wrapper(pm, candidate, wrapper, component_rawcodes)
            if instance is None:
                continue
            if instance.data_address == data_address and instance.rawcode == rawcode:
                self._ability_instance_by_data[cache_key] = instance
                return instance
        return None
