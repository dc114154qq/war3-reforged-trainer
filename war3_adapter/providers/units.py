from __future__ import annotations

import struct
from functools import cached_property

from .base import LayoutProvider


class UnitAdapter(LayoutProvider):
    def type_code_addresses(self, address):
        """The runtime type is one ID, as read by GetUnitTypeId."""
        offset = self.layout['rawcode']
        if type(offset) is not int or offset <= 0 or offset % 4:
            raise RuntimeError('当前适配包的单位类型代码布局不完整')
        return (address + offset,)

    def skin_code_address(self, address):
        # The existing profile key predates native semantic verification.
        # BlzGetUnitSkin reads this separate value; it is not a type-ID mirror.
        return address + self.layout['rawcode_mirror']

    @cached_property
    def layout(self):
        return self.profile.section("layouts")["unit"]

    @cached_property
    def hero_layout(self):
        return self.profile.section("layouts")["hero"]

    def candidate_position_addresses(self, unit, position_property):
        x, y = self.layout['position_x'], self.layout['position_y']
        if x and y:
            return (unit + x, unit + y) if unit else (0, 0)
        prop = self.profile.section('layouts')['property']
        return ((position_property + prop['position_x'], position_property + prop['position_y'])
                if position_property else (0, 0))

    def populate_field_snapshot(self, target, candidate, values):
        layout = self.profile.section("layouts")
        if (len(values) != 293 or values[:3] != (
                candidate.unit_address, candidate.handle, candidate.owner_address)
                or values[3] & ~15 or values[14] not in (0, 1)):
            raise RuntimeError("DLL 单位字段快照长度或身份异常")
        target.components: dict[str, tuple[int, int]] = {}
        target.component_identities: dict[str, tuple[int, int]] = {
            "unit": (candidate.unit_address, candidate.handle)}
        target.inventory_items: list[InventoryItem] = []
        target.attack2 = bool(values[14])
        target._blocks: dict[int, bytes] = {}

        def block(address: int, start: int, end: int) -> None:
            target._blocks[address] = struct.pack(f"<{end-start}Q", *values[start:end])

        block(candidate.unit_address + layout["unit"]["armor"], 4, 6)
        for index, name in enumerate(("inventory", "hero", "move", "attack")):
            data, wrapper = values[6 + index*2:8 + index*2]
            present = bool(values[3] & (1 << index))
            if (present and (not data or not wrapper)) or (not present and (data or wrapper)):
                raise RuntimeError("DLL 单位组件身份不完整")
            if present:
                target.components[name] = (wrapper, data)
        if "hero" in target.components:
            block(target.components["hero"][1] + layout["hero"]["xp"], 15, 51)
        if "attack" in target.components:
            data = target.components["attack"][1]
            block(data, 51, 172)
            if target.attack2:
                block(data + layout["attack"]["second_component"], 172, 293)
        elif target.attack2:
            raise RuntimeError("DLL 第二攻击快照缺少所属组件")


class SelectionAdapter(LayoutProvider):
    @cached_property
    def layout(self):
        return self.profile.section("layouts")["selection"]

    @cached_property
    def property_layout(self):
        return self.profile.section("layouts")["property"]
