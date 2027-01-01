from __future__ import annotations

import struct
from functools import cached_property

from .base import LayoutProvider


class ItemAdapter(LayoutProvider):
    @cached_property
    def layout(self):
        return self.profile.section("layouts")["item"]

    @cached_property
    def inventory_layout(self):
        return self.profile.section("layouts")["inventory"]

    @cached_property
    def component_layout(self):
        return self.profile.section("layouts")["component_list"]

    def inventory_record(self, memory, candidate, data, rawcode, indexed=False):
        if not data or not candidate.unit_address:
            return 0
        layout = self.inventory_layout
        if indexed:
            if memory.read_u64(data + layout["owner"]) != candidate.unit_address:
                raise RuntimeError("Inventory component changed unit")
            capacity = memory.read_u64(data + layout["capacity"])
            count = memory.read_u64(data + layout["count"])
            if capacity != layout["slot_count"] or count != layout["slot_count"]:
                raise RuntimeError("Inventory slot layout differs from verified six-slot record")
            return data
        for offset in range(0, layout["scan_limit"], layout["scan_stride"]):
            record = data + offset
            try:
                if (memory.read_u64(record + layout["owner"]) == candidate.unit_address
                        and memory.read_u32(record + layout["rawcode"]) == rawcode):
                    return record
            except OSError:
                continue
        return 0

    def valid_item(self, memory, item, handle, sane_ptr, rawcode_check, vtable_check,
                   require_heap=True):
        layout = self.layout
        return bool(
            (not require_heap or sane_ptr(item))
            and vtable_check(memory.read_u64(item))
            and memory.read_u64(item + layout["full_handle"]) == handle
            and rawcode_check(memory.read_u32(item + layout["rawcode"]))
            and memory.read_u32(item + layout["rawcode"]) == memory.read_u32(item + layout["rawcode_mirror"])
        )

    def item_data_near_owner(self, memory, owner, handle, sane_ptr, rawcode_check, vtable_check):
        layout, component = self.layout, self.component_layout
        if not handle or handle == 0xFFFFFFFFFFFFFFFF:
            return 0
        if owner:
            for offset in range(-layout["owner_scan_radius"], layout["owner_scan_radius"], layout["owner_scan_stride"]):
                wrapper = owner + offset
                try:
                    if memory.read_u64(wrapper + component["tag"]) != layout["owner_tag"]:
                        continue
                    if memory.read_u64(wrapper + component["handle"]) != handle:
                        continue
                    item = memory.read_u64(wrapper + component["data"])
                    if self.valid_item(memory, item, handle, sane_ptr, rawcode_check, vtable_check):
                        return item
                except OSError:
                    continue
        # Compatibility callers retain their original bounded private-memory fallback.
        # Managed native selection never enters this scan path.
        for address in memory.scan_bytes_private(struct.pack("<Q", handle), max_region_size=1024 * 1024):
            item = address - layout["full_handle"]
            try:
                if self.valid_item(memory, item, handle, sane_ptr, rawcode_check, vtable_check, False):
                    return item
            except OSError:
                continue
        return 0

    def fields(self, memory, item, rawcode_check):
        values = {}
        for name, offset, reader, predicate in (
            ("rawcode", self.layout["rawcode"], memory.read_u32, None),
            ("mirror_rawcode", self.layout["rawcode_mirror"], memory.read_u32, rawcode_check),
            ("ability_rawcode", self.layout["ability_rawcode"], memory.read_u32, rawcode_check),
            ("charges", self.layout["charges"], memory.read_i32, lambda n: 0 <= n <= 999),
        ):
            address = item + offset
            try:
                value = reader(address)
                if predicate is not None and not predicate(value):
                    value = address = 0
            except OSError:
                value = address = 0
            values[name], values[name + "_address"] = value, address
        return values
