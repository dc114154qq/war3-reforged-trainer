"""Capabilities are independently checked; matching registration is not ABI proof."""

from dataclasses import dataclass
from war3_adapter.implementations import BUILD_24371
from war3_adapter.profile import ProfileError


def is_exact_24371_r2(profile):
    """The range adjuster and verdict effect ABI were verified on this image."""
    return (
        profile is not None
        and profile.selection_report()["mode"] == "exact"
        and profile.id == "war3-3.0.1.24371-r2"
        and profile.fingerprint == BUILD_24371
    )


def uses_hero_intelligence_compatibility(profile):
    if profile is None:
        return False
    report = profile.selection_report()
    return (
        report.get("mode") == "exact"
        and report.get("actual_game_version") == "3.0.1.24342"
        and report.get("adapter_game_version") == "3.0.1.24342"
    )


@dataclass(frozen=True)
class Capability:
    name: str
    available: bool
    missing: tuple[str, ...]


# Modules with instruction/layout semantics remain pinned to a compiled adapter.
MODULES = {
    'clone_state': ('equipment','talents'),
    "direct_cast": ("direct_effect",),
    "extension": ("talents", "equipment"),
    "equipment": ("equipment",),
    "equipment_effect": ("equipment",),
    "item_safety": ("equipment",),
    "equipment_probe": ("equipment",),
    "legacy_equipment_probe": ("equipment",),
    "talent_order": ("talents",),
    "talent_icon_control": ("talent_icons",),
    "stat_details": ("stat_details",),
    "panel_read": ("stat_details",),
    "inspect_fields": ("stat_details",),
    "effect": ("direct_effect",),
    "effect_group": ("direct_effect",),
    "world_effect": ("direct_effect",),
    "basic_fields": ("legacy_layout",),
    "resources": ("legacy_layout",),
    "item_catalog": ("legacy_layout",),
}


class CapabilitySet:
    def __init__(self, profile, entries=None, common=()):
        self.profile = profile
        self.entries = entries or {}
        self.common = tuple(common)

    def check(self, name, signatures=(), request=None):
        missing = list(self.common)
        if self.profile.data["status"] == "discovered":
            # Exact packs do not load discovery code or scan on this path.
            try:
                self.profile.require_dependencies(name, request)
            except ProfileError as exc:
                missing.append(str(exc))
        if name in ('clone_state','clone_bound','unit_bindings','panel_read','batch_write',
                    'hidden_skills','effect_group','inspect_fields') and not self.profile.section('addresses')['unit_resolver']:
            missing.append('Bound clone unit resolver has not been adapted for this build')
        if name=='world' and request is not None and request.get('action') in (3,4):
            recovery=self.profile.section('fog_recovery')
            keys=('enabled_gate','masked_gate') if request['action']==3 else tuple(recovery)
            if any(not recovery[key] for key in keys):
                missing.append('当前游戏版本的迷雾恢复位置尚未确认；本次未调用迷雾功能')
        # Internal attack routines need separately located addresses; a generic
        # native handler table cannot make inherited/unknown RVAs executable.
        if name == "attack_speed" and any(self.profile.section("addresses")[key] == 0
                for key in ("speed_factor", "effective_interval", "unit_resolver")):
            missing.append("Attack timing internals have not been adapted for this build")
        modules = MODULES.get(name, ())
        if self.profile.data["status"] == "discovered" and name in ("equipment", "equipment_probe", "talent_order"):
            # These bridge actions use typed natives and common selection only.
            # External talent-record parsing is a different capability; merely
            # dispatching an explicit order does not consume that record layout.
            modules = ()
        if name == "extension" and request is not None:
            action = request.get("action", 0)
            if self.profile.data["status"] == "discovered":
                modules = (("talents",) if action == 10 else
                           ("equipment",) if action in (11, 12) else ())
            else:
                modules = (("talents",) if action in (7, 10) else
                           ("equipment",) if action in (2, 4, 9, 11, 12) else ())
        for module in modules:
            try:
                self.profile.require_module(module)
            except ProfileError as exc:
                missing.append(str(exc))
        for native, signature in signatures:
            entry = self.entries.get(native)
            if entry is None:
                missing.append("Missing native: " + native)
            elif entry.signature != signature:
                missing.append("Native signature differs: " + native)
        return Capability(name, not missing, tuple(missing))

    def require(self, name, signatures=(), request=None):
        result = self.check(name, signatures, request)
        if not result.available:
            if self.profile.data["status"] == "discovered":
                self.profile.require_dependencies(name, request)
            raise ProfileError("; ".join(result.missing))
        return result
