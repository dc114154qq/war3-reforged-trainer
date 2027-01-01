"""Fixed operation catalog: protocol ABI, capability and success semantics.

Compiled wrappers still own the native machine ABI. Packs cannot import modules.
"""

from dataclasses import dataclass
from functools import lru_cache
from importlib import import_module
import struct


@dataclass(frozen=True)
class OperationSpec:
    kind: str
    protocol: str | None
    marker: bytes
    query: bytes
    diagnostic: bool = False
    readback: bool = False
    backend: str = "game_thread"
    replay: str = "only_if_callback_never_started_and_cleanup_complete"


OPERATIONS = {
    'inspect_fields': OperationSpec('inspect_fields', 'war3_protocols.inspect_fields',
        b'inspect_abi', b'BridgeInspectQuery', False, True),
    'hidden_skills': OperationSpec('hidden_skills', 'war3_protocols.hidden_skills',
        b'hidden_skills_abi', b'BridgeHiddenSkillsQuery', False, True),
    'effect_group': OperationSpec('effect_group', 'war3_protocols.effect_group',
        b'effect_group_abi', b'BridgeEffectGroupQuery', False, True),
    'batch_write': OperationSpec('batch_write', 'war3_protocols.batch_write',
        b'batch_write_abi', b'BridgeBatchWriteQuery', False, True),
    'panel_read': OperationSpec('panel_read', 'war3_protocols.panel_read',
        b'panel_read_abi', b'BridgePanelReadQuery', False, True),
    'instant_move': OperationSpec('instant_move', 'war3_protocols.instant_move',
        b'instant_move_abi', b'BridgeInstantMoveQuery', False, True),
    'production_template': OperationSpec('production_template', 'war3_protocols.production_template',
        b'production_template_abi', b'BridgeProductionTemplateQuery', False, True),
    'ashen_verdict': OperationSpec('ashen_verdict', 'war3_protocols.ashen_verdict',
        b'ashen_verdict_abi', b'BridgeAshenVerdictQuery', False, True),
    'ability_definition': OperationSpec('ability_definition','war3_protocols.ability_definition',b'ability_definition_abi',b'BridgeAbilityDefinitionQuery'),
    'unit_field': OperationSpec('unit_field','war3_protocols.unit_field',b'unit_field_abi',b'BridgeUnitFieldQuery',False,True),
    'unit_field_hero_int': OperationSpec('unit_field_hero_int','war3_protocols.unit_field_hero_int',b'unit_field_hero_int_abi',b'BridgeUnitFieldHeroIntQuery',False,True),
    'clone_state': OperationSpec('clone_state','war3_protocols.clone_state',b'clone_state_abi',b'BridgeCloneStateQuery',False,True),
    "gold_mine": OperationSpec("gold_mine", "war3_protocols.gold_mine", b"gold_mine_abi", b"BridgeGoldMineQuery", False, True),
    "item_effect": OperationSpec("item_effect", "war3_protocols.item_effect", b"item_effect_abi", b"BridgeItemEffectQuery", False, True),
    "item_ability": OperationSpec("item_ability", "war3_protocols.item_ability",
        b"item_ability_abi", b"BridgeItemAbilityQuery", False, True),
    "item_safety": OperationSpec("item_safety", "war3_protocols.item_safety",
        b"item_safety_abi", b"BridgeItemSafetyQuery", False, True),
    "equipment_effect": OperationSpec("equipment_effect", "war3_protocols.equipment_effect",
        b"equipment_effect_abi", b"BridgeEquipmentEffectQuery", False, True),
    "legacy_equipment_probe": OperationSpec("legacy_equipment_probe",
        "war3_protocols.legacy_equipment_probe", b"extension_batch_abi",
        b"BridgeExtensionQuery", True, False),
    "game_speed": OperationSpec("game_speed", "war3_protocols.game_speed",
        b"game_speed_abi", b"BridgeGameSpeedQuery", False, True),
    "direct_cast": OperationSpec("direct_cast", "war3_protocols.direct_cast",
        b"direct_cast_abi", b"BridgeDirectCastQuery", False, False),
    "talent_icon_control": OperationSpec(
        "talent_icon_control",
        "war3_protocols.talent_icon_control",
        b"talent_icon_control_abi",
        b"BridgeTalentIconControl",
        False,
        False,
    ),
    "hero": OperationSpec(
        "hero", "war3_protocols.hero", b"bridge_abi", b"BridgeHeroQuery", False, True
    ),
    "hero_attributes": OperationSpec(
        "hero_attributes",
        "war3_protocols.hero_attributes",
        b"hero_attributes_batch_abi",
        b"BridgeHeroAttributesQuery",
        False,
        True,
    ),
    "attack_speed": OperationSpec(
        "attack_speed",
        "war3_protocols.attack_speed",
        b"attack_speed_batch_abi",
        b"BridgeAttackSpeedQuery",
        False,
        True,
    ),
    "unit_stats": OperationSpec(
        "unit_stats",
        "war3_protocols.unit_stats",
        b"unit_stats_batch_abi",
        b"BridgeUnitStatsQuery",
        False,
        True,
    ),
    "talent_order": OperationSpec(
        "talent_order",
        "war3_protocols.talent_order",
        b"talent_order_abi",
        b"BridgeTalentOrderQuery",
        False,
        False,
    ),
    "talent_probe": OperationSpec(
        "talent_probe",
        "war3_protocols.talent_probe",
        b"talent_probe_abi",
        b"BridgeTalentProbeQuery",
        True,
        False,
    ),
    "stat_details": OperationSpec(
        "stat_details",
        "war3_protocols.stat_details",
        b"stat_details_batch_abi",
        b"BridgeStatDetailsQuery",
        False,
        True,
    ),
    "ability": OperationSpec(
        "ability",
        "war3_protocols.ability",
        b"ability_batch_abi",
        b"BridgeAbilityQuery",
        False,
        False,
    ),
    "ability_field": OperationSpec(
        "ability_field",
        "war3_protocols.ability_field",
        b"ability_field_batch_abi",
        b"BridgeAbilityFieldQuery",
        False,
        True,
    ),
    "item": OperationSpec(
        "item",
        "war3_protocols.item",
        b"item_batch_abi",
        b"BridgeItemQuery",
        False,
        False,
    ),
    "item_catalog": OperationSpec(
        "item_catalog",
        "war3_protocols.item_catalog",
        b"item_catalog_batch_abi",
        b"BridgeItemCatalogQuery",
        False,
        False,
    ),
    "item_field": OperationSpec(
        "item_field",
        "war3_protocols.item_field",
        b"item_field_batch_abi",
        b"BridgeItemFieldQuery",
        False,
        True,
    ),
    "clone": OperationSpec(
        "clone",
        "war3_protocols.clone",
        b"clone_batch_abi",
        b"BridgeCloneQuery",
        False,
        False,
    ),
    "unit_action": OperationSpec(
        "unit_action",
        "war3_protocols.unit_action",
        b"unit_action_batch_abi",
        b"BridgeUnitActionQuery",
        False,
        False,
    ),
    "clone_bound": OperationSpec(
        "clone_bound", "war3_protocols.clone_bound",
        b"clone_bound_abi", b"BridgeCloneBoundQuery", False, False,
    ),
    "unit_bindings": OperationSpec(
        "unit_bindings", "war3_protocols.unit_bindings",
        b"unit_bindings_abi", b"BridgeUnitBindingsQuery", False, True,
    ),
    "world": OperationSpec(
        "world",
        "war3_protocols.world",
        b"world_batch_abi",
        b"BridgeWorldQuery",
        False,
        True,
    ),
    "bulk": OperationSpec(
        "bulk",
        "war3_protocols.bulk",
        b"bulk_batch_abi",
        b"BridgeBulkQuery",
        False,
        False,
    ),
    "effect": OperationSpec(
        "effect",
        "war3_protocols.effect",
        b"effect_batch_abi",
        b"BridgeEffectQuery",
        False,
        False,
    ),
    "world_effect": OperationSpec(
        "world_effect",
        "war3_protocols.world_effect",
        b"world_effect_batch_abi",
        b"BridgeWorldEffectQuery",
        False,
        False,
    ),
    "world_cast": OperationSpec(
        "world_cast",
        "war3_protocols.world_cast",
        b"world_cast_abi",
        b"BridgeWorldCastQuery",
        False,
        False,
    ),
    "spawn": OperationSpec(
        "spawn",
        "war3_protocols.spawn",
        b"spawn_batch_abi",
        b"BridgeSpawnQuery",
        False,
        False,
    ),
    "mouse": OperationSpec(
        "mouse",
        "war3_protocols.mouse",
        b"mouse_batch_abi",
        b"BridgeMouseQuery",
        False,
        True,
    ),
    "screen_mouse": OperationSpec(
        "screen_mouse",
        "war3_protocols.screen",
        b"screen_mouse_batch_abi",
        b"BridgeScreenMouseQuery",
        False,
        True,
    ),
    "camera": OperationSpec(
        "camera",
        "war3_protocols.camera",
        b"camera_batch_abi",
        b"BridgeCameraQuery",
        False,
        True,
    ),
    "position": OperationSpec(
        "position",
        "war3_protocols.position",
        b"position_batch_abi",
        b"BridgePositionQuery",
        False,
        True,
    ),
    "position_target": OperationSpec(
        "position_target",
        "war3_protocols.position_target",
        b"position_batch_abi",
        b"BridgePositionQuery",
        False,
        True,
    ),
    "terrain": OperationSpec(
        "terrain",
        "war3_protocols.terrain",
        b"terrain_batch_abi",
        b"BridgeTerrainQuery",
        False,
        True,
    ),
    "equipment": OperationSpec(
        "equipment",
        "war3_protocols.equipment",
        b"equipment_batch_abi",
        b"BridgeEquipmentQuery",
        False,
        True,
    ),
    "equipment_probe": OperationSpec(
        "equipment_probe",
        None,
        b"equipment_probe_abi",
        b"BridgeEquipmentProbeQuery",
        True,
        False,
    ),
    "cooldown_probe": OperationSpec(
        "cooldown_probe",
        None,
        b"cooldown_probe_abi",
        b"BridgeCooldownProbeQuery",
        True,
        False,
    ),
    "extension": OperationSpec(
        "extension",
        "war3_protocols.extension",
        b"extension_batch_abi",
        b"BridgeExtensionQuery",
        False,
        True,
    ),
    "map_bounds": OperationSpec(
        "map_bounds",
        "war3_protocols.map_bounds",
        b"map_bounds_batch_abi",
        b"BridgeMapBoundsQuery",
        False,
        True,
    ),
}


@lru_cache(maxsize=None)
def protocol(kind):
    spec = OPERATIONS.get(kind)
    if spec is None:
        raise ValueError("Unknown current-engine batch kind")
    return spec, import_module(spec.protocol) if spec.protocol else None


def prepare_operation(kind, payload):
    spec, module = protocol(kind)
    if module is not None:
        module.validate_work(payload)
        abi = module.ABI
    else:
        # Diagnostic probes have a separate fixed ABI; no runtime code loading.
        magic, size = {
            "equipment_probe": (0x24268043, 3816),
            "cooldown_probe": (0x24268044, 648),
        }[kind]
        if len(payload) != size:
            raise ValueError("Invalid diagnostic payload size")
        abi = struct.pack("<3I", magic, 216, size)
    return abi, spec.marker, spec.query


def is_read_query(kind, request):
    """Classify only fixed production queries, never trust a caller's label."""
    if kind == 'instant_move':
        return request.get('preview') is True
    if kind == 'production_template':
        return request.get('action') in (1, 2, 3)
    if kind in ('camera','terrain','map_bounds','mouse','screen_mouse','unit_bindings','panel_read','inspect_fields','ability_definition'):
        return True
    if kind=='hero':return request.get('target')==0
    if kind=='hero_attributes':return request.get('target') is None
    if kind=='attack_speed':return request.get('target_aps')==0
    if kind in ('unit_field','unit_field_hero_int','gold_mine','unit_stats','stat_details','ability','ability_field','item','item_field','item_ability','item_effect','extension','game_speed'):
        return request.get('action')==0
    return False
