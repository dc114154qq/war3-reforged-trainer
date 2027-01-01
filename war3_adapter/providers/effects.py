from __future__ import annotations

from functools import cached_property

from .base import LayoutProvider


class EffectAdapter(LayoutProvider):
    @cached_property
    def callback_layout(self):
        return self.profile.section("layouts")["effect"]

    def vtable_for(self, effect_kind):
        return self.callback_layout[
            {1: "target_vtable", 2: "immediate_vtable", 3: "point_vtable",
             4: "noarg_vtable", 5: "buff_vtable"}[int(effect_kind)]
        ]


class StatAdapter(LayoutProvider):
    @cached_property
    def runtime_layout(self):
        return self.profile.section("stat_runtime")

    @cached_property
    def ability_layout(self):
        return self.profile.section("layouts")["ability"]

    def instance_is_effective(self, memory, data):
        return memory.read_u32(data + self.ability_layout["flags"]) & self.ability_layout["excluded_flags"] == 0


class IconAdapter(LayoutProvider):
    @cached_property
    def addresses(self):
        return self.profile.section("module_addresses")

    def site(self, module_base):
        return module_base + self.addresses["talent_icon_site"]

    def resolver(self, module_base):
        return module_base + self.addresses["talent_icon_resolver"]
