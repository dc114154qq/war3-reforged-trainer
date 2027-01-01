from __future__ import annotations

from .base import LayoutProvider


class AbilityAdapter(LayoutProvider):
    def instance_is_current(self, memory, data):
        ability = self.profile.section("layouts")["ability"]
        # Retired abilities can remain linked to their unit after native
        # removal. Hidden/disabled live abilities still belong in the list.
        return not memory.read_u32(data + ability["flags"]) & ability["retired_mask"]

    def instance(self, host, pm, candidate, wrapper, component_rawcodes, instance_type):
        component = self.profile.section("layouts")["component_list"]
        ability = self.profile.section("layouts")["ability"]
        try:
            vtable = pm.read_u64(wrapper)
            tag = pm.read_u64(wrapper + component["tag"])
            wrapper_owner = pm.read_u64(wrapper + component["owner"])
            data = pm.read_u64(wrapper + component["data"])
        except OSError:
            return None
        if wrapper_owner != candidate.owner_address:
            return None
        if not host._looks_like_vtable(vtable) or not host._sane_heap_ptr(data):
            return None
        class_rawcode = (tag >> 32) & 0xFFFFFFFF
        if class_rawcode in component_rawcodes:
            return None
        if not host._looks_like_rawcode(class_rawcode):
            return None
        try:
            data_vtable = pm.read_u64(data)
            unit = pm.read_u64(data + ability["unit_owner"])
            rawcode = pm.read_u32(data + ability["rawcode"])
            mirror_rawcode = pm.read_u32(data + ability["mirror_rawcode"])
            handle = pm.read_u64(wrapper + component["handle"])
            data_cache_pointer = pm.read_u64(data + ability["data_cache"])
            if not self.instance_is_current(pm, data):
                return None
        except OSError:
            return None
        if not host._looks_like_vtable(data_vtable):
            return None
        if unit != candidate.unit_address:
            return None
        if rawcode != mirror_rawcode or not host._looks_like_item_rawcode(rawcode):
            return None
        return instance_type(
            slot=0,
            wrapper_address=wrapper,
            data_address=data,
            wrapper_vtable=vtable,
            data_vtable=data_vtable,
            wrapper_tag_address=wrapper + component["tag"],
            wrapper_tag=tag,
            handle=handle,
            class_rawcode=class_rawcode,
            rawcode=rawcode,
            rawcode_address=data + ability["rawcode"],
            mirror_rawcode_address=data + ability["mirror_rawcode"],
            data_cache_address=data + ability["data_cache"],
            data_cache_pointer=data_cache_pointer if host._sane_heap_ptr(data_cache_pointer) else 0,
        )
