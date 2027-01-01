from __future__ import annotations

import struct

from war3_adapter.models import MEM_PRIVATE, NativeAbilityInternals


class NativeReaders:
    def _discover_native_hero_int_internals(self, pm: ProcessMemory) -> tuple[int, int]:
        if self._native_hero_int_set_address and self._native_hero_int_get_address:
            regions = pm.regions()
            if (
                self._is_executable_image_address(regions, self._native_hero_int_set_address)
                and self._is_executable_image_address(regions, self._native_hero_int_get_address)
            ):
                return self._native_hero_int_set_address, self._native_hero_int_get_address

        wanted = {"SetHeroInt", "GetHeroInt"}
        handlers = {
            name: self._native_handlers[name]
            for name in wanted
            if name in self._native_handlers
        }
        if set(handlers) != wanted:
            regions = pm.regions()
            table_region = self._find_native_table_region(pm, regions)
            nearby_regions = [
                region
                for region in regions
                if region.typ == MEM_PRIVATE
                and region.size <= 0x40000
                and region.base < 0x700000000000
                and abs(region.base - table_region.base) <= 0x200000
            ]
            nearby_regions.sort(key=lambda region: (abs(region.base - table_region.base), -region.base))
            for region in nearby_regions:
                missing = wanted.difference(handlers)
                if not missing:
                    break
                try:
                    blob = self._native_table_blob_for_region(pm, region)
                except OSError:
                    continue
                handlers.update(
                    self._find_native_handlers_in_table_blob(
                        pm,
                        regions,
                        blob,
                        region.base,
                        missing,
                    )
                )
            self._native_handlers.update(handlers)
        if set(handlers) != wanted:
            handlers = self._discover_native_handlers(pm, wanted)
        set_calls = self._rel32_calls_in_function(pm, handlers["SetHeroInt"].handler_address, max_bytes=0x80)
        get_jumps = self._rel32_jumps_in_function(pm, handlers["GetHeroInt"].handler_address, max_bytes=0x80)
        if len(set_calls) < 3:
            raise RuntimeError("未能从 SetHeroInt handler 定位内部智力写入函数")
        if not get_jumps:
            raise RuntimeError("未能从 GetHeroInt handler 定位内部智力读取函数")

        set_address = set_calls[-1]
        get_address = get_jumps[-1]
        regions = pm.regions()
        if not self._is_executable_image_address(regions, set_address):
            raise RuntimeError(f"内部智力写入函数地址不可执行：0x{set_address:x}")
        if not self._is_executable_image_address(regions, get_address):
            raise RuntimeError(f"内部智力读取函数地址不可执行：0x{get_address:x}")
        self._native_hero_int_set_address = set_address
        self._native_hero_int_get_address = get_address
        return set_address, get_address

    def _discover_native_ability_internals(self, pm: ProcessMemory) -> NativeAbilityInternals:
        handlers = self._discover_native_handlers(pm, ("UnitAddAbility", "UnitRemoveAbility"))
        add_handler = handlers["UnitAddAbility"].handler_address
        remove_handler = handlers["UnitRemoveAbility"].handler_address
        add_calls = self._rel32_calls_in_function(pm, add_handler)
        remove_calls = self._rel32_calls_in_function(pm, remove_handler)
        if len(add_calls) < 6:
            raise RuntimeError(
                f"UnitAddAbility 内部调用数量异常：{len(add_calls)}，不能安全创建技能"
            )
        if len(remove_calls) < 4:
            raise RuntimeError(
                f"UnitRemoveAbility 内部调用数量异常：{len(remove_calls)}，不能安全删除技能"
            )
        internals = NativeAbilityInternals(
            find_address=add_calls[1],
            begin_address=add_calls[2],
            add_address=add_calls[3],
            end_address=add_calls[4],
            refresh_address=add_calls[5],
            remove_address=remove_calls[2],
        )
        remove_find = remove_calls[1]
        if remove_find != internals.find_address:
            raise RuntimeError("UnitAddAbility/UnitRemoveAbility 使用的内部查找函数不一致")
        if remove_calls[3] != internals.refresh_address:
            raise RuntimeError("UnitAddAbility/UnitRemoveAbility 使用的刷新函数不一致")
        regions = pm.regions()
        for name, address in (
            ("find", internals.find_address),
            ("begin", internals.begin_address),
            ("add", internals.add_address),
            ("end", internals.end_address),
            ("refresh", internals.refresh_address),
            ("remove", internals.remove_address),
        ):
            if not self._is_executable_image_address(regions, address):
                raise RuntimeError(f"内部 ability 函数 {name} 地址不可执行：0x{address:x}")
        return internals

    def _inventory_native_internals(self, pm, handlers):
        item_in_slot_calls = self._rel32_calls_in_function(
            pm,
            handlers["UnitItemInSlot"].handler_address,
            max_bytes=0x80,
        )
        add_item_calls = self._rel32_calls_in_function(
            pm,
            handlers["UnitAddItemToSlotById"].handler_address,
            max_bytes=0x180,
        )
        add_by_id_calls = self._rel32_calls_in_function(
            pm,
            handlers["UnitAddItemById"].handler_address,
            max_bytes=0x120,
        )
        remove_item_calls = self._rel32_calls_in_function(
            pm,
            handlers["UnitRemoveItem"].handler_address,
            max_bytes=0x80,
        )
        if len(item_in_slot_calls) < 3 or len(add_item_calls) != 8 or len(add_by_id_calls) < 8 or len(remove_item_calls) < 4:
            raise RuntimeError("未能从物品 native handler 中定位内部物品栏函数")
        item_in_slot_internal = item_in_slot_calls[2]
        add_exact_slot_internal = add_item_calls[-1]
        create_item_internal = add_by_id_calls[2]
        if add_item_calls[2] != create_item_internal:
            raise RuntimeError("物品创建函数交叉校验失败")
        remove_item_internal = remove_item_calls[3]
        regions = pm.regions()
        for name, address in (
            ("item_in_slot", item_in_slot_internal),
            ("create_item", create_item_internal),
            ("add_exact_slot", add_exact_slot_internal),
            ("remove_item", remove_item_internal),
        ):
            if not self._is_executable_image_address(regions, address):
                raise RuntimeError(f"内部物品栏函数 {name} 地址不可执行：0x{address:x}")
        return item_in_slot_internal, create_item_internal, add_exact_slot_internal, remove_item_internal

    def _discover_jass_unit_resolver(self, pm: ProcessMemory) -> int:
        if self._jass_unit_resolver_address:
            if self._is_executable_image_address(pm.regions(), self._jass_unit_resolver_address):
                return self._jass_unit_resolver_address
            self._jass_unit_resolver_address = 0
        add_handler = self._elephant_handlers(pm, ("UnitAddAbility",))["UnitAddAbility"].handler_address
        calls = self._rel32_calls_in_function(pm, add_handler)
        if len(calls) < 2:
            raise RuntimeError("UnitAddAbility 未暴露可验证的单位句柄解析函数")
        resolver = calls[0]
        if not self._is_executable_image_address(pm.regions(), resolver):
            raise RuntimeError("单位句柄解析函数不在游戏可执行代码段")
        self._jass_unit_resolver_address = resolver
        return resolver

    def _discover_jass_unit_resolver_win10(self, pm: ProcessMemory) -> int:
        if self._jass_unit_resolver_address:
            if self._is_executable_image_address(pm.regions(), self._jass_unit_resolver_address):
                return self._jass_unit_resolver_address
            self._jass_unit_resolver_address = 0
        handler = self._discover_native_handlers(pm, ("UnitAddAbility",))["UnitAddAbility"]
        calls = self._rel32_calls_in_function(pm, handler.handler_address)
        if len(calls) < 2:
            raise RuntimeError("备用读取未能从 UnitAddAbility 定位单位句柄解析函数")
        resolver = calls[0]
        if not self._is_executable_image_address(pm.regions(), resolver):
            raise RuntimeError("备用读取的单位句柄解析函数不在游戏可执行代码段")
        self._jass_unit_resolver_address = resolver
        return resolver

    @staticmethod
    def _selection_manager_offsets_from_code(code: bytes) -> list[int]:
        offsets: list[int] = []
        for index in range(0, max(0, len(code) - 6)):
            if code[index : index + 2] != b"\x48\x8b":
                continue
            # mov r64, qword ptr [rax + disp32], used after player-handle resolver.
            if code[index + 2] not in {0x88, 0x98}:
                continue
            disp = struct.unpack_from("<I", code, index + 3)[0]
            if 0x40 <= disp <= 0x800 and disp not in offsets:
                offsets.append(disp)
        return offsets

    @staticmethod
    def _selection_list_offsets_from_code(code: bytes) -> list[int]:
        offsets: list[int] = [0]
        for index in range(0, max(0, len(code) - 6)):
            # add rcx, disp32
            if code[index : index + 3] != b"\x48\x81\xc1":
                continue
            disp = struct.unpack_from("<I", code, index + 3)[0]
            if 0 < disp <= 0x1000 and disp not in offsets:
                offsets.append(disp)
        return offsets

    def _discover_native_selection_layout(self, pm: ProcessMemory) -> tuple[int, int, int, dict[str, NativeHandler]]:
        handlers = self._discover_native_handlers(pm, self.NATIVE_SELECTION_HANDLER_NAMES)
        manager_votes: dict[int, int] = {}
        for handler in handlers.values():
            try:
                code = pm.read(handler.handler_address, 0x240)
            except OSError:
                continue
            for offset in self._selection_manager_offsets_from_code(code):
                manager_votes[offset] = manager_votes.get(offset, 0) + 1
        if not manager_votes:
            raise RuntimeError("native selection handler 中没有找到 CPlayer selection manager 偏移")
        selection_manager_offset = max(
            manager_votes,
            key=lambda offset: (manager_votes[offset], offset == self.CPLAYER_SELECTION_MANAGER_OFFSET),
        )

        list_offsets: list[int] = [0]
        for call in self._rel32_calls_in_function(pm, handlers["IsUnitSelected"].handler_address, max_bytes=0x120):
            try:
                code = pm.read(call, 0x80)
            except OSError:
                continue
            for offset in self._selection_list_offsets_from_code(code):
                if offset not in list_offsets:
                    list_offsets.append(offset)
            for jump in self._rel32_jumps_in_function(pm, call, max_bytes=0x80):
                try:
                    jump_code = pm.read(jump, 0x80)
                except OSError:
                    continue
                for offset in self._selection_list_offsets_from_code(jump_code):
                    if offset not in list_offsets:
                        list_offsets.append(offset)
        alternate = self.SELECTION_MANAGER_ALT_LIST_OFFSET
        if alternate not in list_offsets:
            alternate = next((offset for offset in list_offsets if offset), self.SELECTION_MANAGER_ALT_LIST_OFFSET)
        return selection_manager_offset, 0, alternate, handlers

    def _item_charge_notifier(self, pm, handlers):
        set_charges_handler = handlers["SetItemCharges"].handler_address
        jumps = self._rel32_jumps_in_function(pm, set_charges_handler)
        notify_candidates = {
            target
            for target in jumps
            if jumps.count(target) >= 2
        }
        if len(notify_candidates) != 1:
            raise RuntimeError("未能从 SetItemCharges handler 中唯一定位物品数量通知函数")
        notify_handler = next(iter(notify_candidates))
        return notify_handler
