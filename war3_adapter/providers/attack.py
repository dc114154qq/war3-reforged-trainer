from __future__ import annotations

import math
from functools import cached_property

from .base import LayoutProvider


class AttackAdapter(LayoutProvider):
    @cached_property
    def layout(self):
        return self.profile.section("layouts")["attack"]

    def timing(self, memory, data):
        layout = self.layout
        kind = memory.read_i32(data + layout["kind"])
        cooldown = memory.read_f32(data + layout["cooldown"])
        if kind in {1, 64, 128, 256}:
            factor = 1.0
        else:
            factor = memory.read_f32(data + layout["speed_factor"])
            negative = memory.read_f32(data + layout["negative_modifier"])
            if negative < 0.0 and abs(negative) >= 0.001:
                factor += negative
            factor = min(5.0, max(0.2, factor))
        if (not math.isfinite(cooldown) or not 0.001 <= cooldown <= 1000.0
                or not math.isfinite(factor) or not 0.2 <= factor <= 5.0):
            raise RuntimeError("3.0 攻速运行时字段超出有效范围")
        interval = cooldown / factor
        return {"base_cooldown": cooldown, "speed_factor": factor,
                "after_effective_interval": interval, "after_true_aps": 1.0 / interval}


    def append_fields(self, host, pm, fields, key_prefix, label_prefix, data,
                      current_24268=False, timing_24268=None, field_type=None, *, requested=None):
        layout = self.layout
        damage_note = "运行时攻击组件字段；用于实际选中单位，面板黄字可能有缓存"
        timing_note = "运行时攻击组件字段；已按当前选中单位链读写验证"
        candidate_note = "经典版字段候选；当前样本稳定，但语义仍以游戏内效果为准"
        readonly_candidate_note = "经典版字段候选；只读展示，未开放写入"
        host._append_unit_field(pm, fields, f"{key_prefix}_multiplier", f"{label_prefix}倍率/骰面", "i32", data + layout["multiplier"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_multiplier_cache", f"{label_prefix}倍率缓存", "i32", data + layout["multiplier_cache"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_dice", f"{label_prefix}骰子", "i32", data + layout["dice"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_base1", f"{label_prefix}基础1(当前)", "i32", data + layout["base1"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_base2", f"{label_prefix}基础2(当前)", "i32", data + layout["base2"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_dice_cache", f"{label_prefix}骰子缓存", "i32", data + layout["dice_cache"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_internal_bonus1", f"{label_prefix}内部加成槽1", "i32", data + layout["internal_bonus1"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_internal_bonus2", f"{label_prefix}内部加成槽2", "i32", data + layout["internal_bonus2"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_sound", f"{label_prefix}攻击音效码", "i32", data + layout["sound"], "攻击", note=damage_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_damage_loss_factor", f"{label_prefix}丢失因子(候选只读)", "f32", data + layout["damage_loss_factor"], "攻击", writable=False, note=readonly_candidate_note)
        if getattr(host,'_game_session',None) is not None:
            # This historical offset can be an unrelated pointer in newer
            # builds. Only the native ua1t getter/setter authorizes this field.
            if requested is None or f'{key_prefix}_type' in requested:
                fields.append(field_type(key=f'{key_prefix}_type',label=f'{label_prefix}种类',
                    value_type='i32',value=0,address=0,category='攻击',write_address=0,write_type='',
                    note='攻击类型等待游戏原生接口确认'))
        else:
            host._append_unit_field(pm, fields, f"{key_prefix}_type", f"{label_prefix}种类", "i32", data + layout["type"], "攻击")
        host._append_unit_field(pm, fields, f"{key_prefix}_max_targets", f"{label_prefix}最大目标数(候选)", "i32", data + layout["max_targets"], "攻击", note=candidate_note)
        if current_24268:
            host._append_unit_field(
                pm, fields, f"{key_prefix}_interval", f"{label_prefix}基础间隔/冷却",
                "f32", data + layout["cooldown"], "攻击",
                note="3.0 当前武器基础冷却；不是敏捷和攻速加成后的最终攻击间隔",
            )
            if timing_24268 is not None:
                speed_factor = float(timing_24268["speed_factor"])
                effective_interval = float(timing_24268["after_effective_interval"])
                true_aps = float(timing_24268["after_true_aps"])
                exact_note = "按 3.0 游戏内部最终攻击间隔函数的等价公式从当前运行时组件读取"
                fields.extend((
                    field_type(
                        key=f"{key_prefix}_speed_factor",
                        label=f"{label_prefix}当前攻速倍率",
                        value_type="f32", value=speed_factor,
                        address=data + layout["speed_factor"], category="攻击",
                        write_address=0, write_type="", note=exact_note,
                    ),
                    field_type(
                        key=f"{key_prefix}_effective_interval",
                        label=f"{label_prefix}当前引擎实际攻击间隔(秒)",
                        value_type="f32", value=effective_interval,
                        address=data + layout["cooldown"], category="攻击",
                        write_address=0, write_type="", note=exact_note,
                    ),
                    field_type(
                        key=f"{key_prefix}_true_speed",
                        label=f"{label_prefix}当前引擎实际攻速(次/秒)",
                        value_type="f32", value=true_aps,
                        address=data + layout["cooldown"], category="攻击",
                        write_address=0, write_type="", native_write=True,
                        note=(
                            exact_note + "；这是当前游戏实际使用的数值，可能已经受换图敏捷 bug 影响；"
                            "可写：输入目标每秒攻击次数，修改器会通过游戏接口"
                            "反算基础冷却并以最终攻击间隔读回确认"
                        ),
                    ),
                ))
        else:
            host._append_unit_field(pm, fields, f"{key_prefix}_interval", f"{label_prefix}间隔/冷却", "f32", data + layout["legacy_interval"], "攻击", note=timing_note)
            host._append_unit_field(pm, fields, f"{key_prefix}_first_delay", f"{label_prefix}首次延时", "f32", data + layout["cooldown"], "攻击", note=timing_note)
        if current_24268 and getattr(host,'_game_session',None) is not None:
            fields.append(field_type(key='attack1_acquire_range',label='主动攻击范围（索敌距离）',value_type='f32',value=0,address=0,category='攻击'))
            fields.append(field_type(key='attack1_range',label='攻击1射程',value_type='f32',value=0,address=0,category='攻击'))
            # The old projectile and buffer offsets alias acquisition and range.
            fields.append(field_type(key='attack1_projectile_speed',label='攻击1投射物速度',value_type='f32',value=0,address=0,category='攻击'))
            return
        else:
            host._append_unit_field(pm, fields, f"{key_prefix}_acquire_range", f"{label_prefix}主动攻击范围", "f32", data + layout["acquire_range"], "攻击", note=timing_note)
            host._append_unit_field(pm, fields, f"{key_prefix}_range", f"{label_prefix}范围", "f32", data + layout["range"], "攻击", note=timing_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_projectile_speed", f"{label_prefix}投射物速度", "f32", data + layout["projectile_speed"], "攻击", note=timing_note)
        host._append_unit_field(pm, fields, f"{key_prefix}_range_buffer", f"{label_prefix}范围缓冲", "f32", data + layout["range_buffer"], "攻击", note=timing_note)
