from __future__ import annotations

from functools import cached_property

from .base import LayoutProvider


class EquipmentAdapter(LayoutProvider):
    @cached_property
    def layout(self):
        return self.profile.section("equipment_runtime")

    @cached_property
    def record_layout(self):
        return self.profile.section("layouts")["equipment_record"]

    def inventory_records(self, memory, unit_address, instances, codes, pointer):
        by_rawcode = {}
        rawcode_offset = self.profile.section("layouts")["ability"]["rawcode"]
        for instance in instances:
            data = int(instance.data_address)
            by_rawcode.setdefault(int(memory.read_u32(data + rawcode_offset)), []).append(data)
        if any(len(by_rawcode.get(code, ())) != 1 for code in codes.values()):
            raise RuntimeError("当前单位没有唯一的 AIni 扩展背包和 AEqu 装备组件")
        result = {}
        for name, count in (("AIni", 30), ("AEqu", 9)):
            data = by_rawcode[codes[name]][0]
            if (int(memory.read_u64(data + self.layout["ability_owner"])) != int(unit_address)
                    or int(memory.read_u64(data + self.layout["equipment_count"])) != count
                    or int(memory.read_u64(data + self.layout["equipment_capacity"])) < count):
                raise RuntimeError(f"{name} 组件身份或槽位数量已经变化")
            records = int(memory.read_u64(data + self.layout["equipment_records"]))
            if not pointer(records):
                raise RuntimeError(f"{name} 槽位记录地址无效")
            result[name] = records
        return result

    def records_pointer(self, memory, component):
        return int(memory.read_u64(component + self.layout["equipment_records"]))

    def record_handle(self, memory, records, index):
        return int(memory.read_u64(records + index * self.record_layout["stride"]))

    def read_records(self, memory, records, count):
        stride, state = self.record_layout["stride"], self.record_layout["state"]
        return tuple((memory.read_u64(records + index * stride),
                      memory.read_u32(records + index * stride + state))
                     for index in range(count))

    def move_record(self, memory, records, source, target, full_handle, state):
        stride, offset = self.record_layout["stride"], self.record_layout["state"]
        memory.write_u64(records + source * stride, 0xFFFFFFFFFFFFFFFF)
        memory.write_u32(records + source * stride + offset, 0)
        memory.write_u64(records + target * stride, full_handle)
        memory.write_u32(records + target * stride + offset, state)

    def restore_records(self, memory, records, values):
        stride, state = self.record_layout["stride"], self.record_layout["state"]
        for index, (value, flags) in enumerate(values):
            memory.write_u64(records + index * stride, value)
            memory.write_u32(records + index * stride + state, flags)

    def item_object(self, memory, owner, full_handle, rawcode, pointer):
        registry = self.profile.section("registry")
        address = int(memory.read_u64(owner + registry["owner_data"]))
        if (not pointer(address)
                or memory.read_u64(address + registry["object_handle"]) != full_handle
                or memory.read_u32(address + registry["object_rawcode"]) != rawcode):
            raise RuntimeError("原生来源槽物品身份与背包目标不一致")
        return address
