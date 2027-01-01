from __future__ import annotations

import struct
from functools import cached_property
from operator import itemgetter

from .base import LayoutProvider
from .attack import AttackAdapter
from .abilities import AbilityAdapter
from .items import ItemAdapter
from .units import SelectionAdapter, UnitAdapter


class ComponentAdapter(LayoutProvider):
    def frame_context_timeout_ms(self) -> int:
        return 250

    def allows_unreadable_code_check(self, name: str, error: BaseException) -> bool:
        """Preserve the released resolver's protected-page handling.

        Other checks stay strict unless a version adapter explicitly declares
        their protection behavior. Readable mismatches are never accepted.
        """
        return name == "resolver" and getattr(error, "winerror", None) == 299

    def decode_game_state(self, encoded):
        d = self.profile.section("decoder")
        mask = 0xFFFFFFFFFFFFFFFF
        value = ((encoded >> d["ror"]) | (encoded << (64 - d["ror"]))) & mask
        value = ((value << d["rol"]) | (value >> (64 - d["rol"]))) & mask
        value = ((value + d["add1"]) & mask) ^ d["xor"]
        return (value + d["add2"]) & mask

    @cached_property
    def _providers(self):
        return {}

    def subprovider(self, name):
        if name not in self._providers:
            from war3_adapter.providers.properties import PropertyAdapter
            from war3_adapter.providers.legacy import LegacyAdapterMethods
            factories = {"attack": AttackAdapter, "properties": PropertyAdapter,
                         "items": ItemAdapter, "abilities": AbilityAdapter,
                         "units": UnitAdapter, "selection": SelectionAdapter}
            self._providers[name] = (LegacyAdapterMethods if name == "legacy"
                                     else factories[name](self.profile))
        return self._providers[name]

    @cached_property
    def layout(self):
        return self.profile.section("layouts")["component_list"]

    @cached_property
    def snapshot_decoder(self):
        names = ("tag", "handle", "previous", "next", "owner", "data")
        ordered = sorted(names, key=self.layout.__getitem__)
        cursor = self.layout["snapshot_start"]
        parts = ["<"]
        for name in ordered:
            gap = self.layout[name] - cursor
            if gap:
                parts.append(str(gap) + "x")
            parts.append("Q")
            cursor = self.layout[name] + 8
        decoder = struct.Struct("".join(parts))
        indices = tuple(ordered.index(name) for name in names)
        reorder = None if indices == tuple(range(len(names))) else itemgetter(*indices)
        return decoder, reorder

    def nodes(self, memory, registry, owner):
        layout, object_layout = self.layout, self.profile.section("registry")
        decoder, reorder = self.snapshot_decoder

        def pointer(value):
            return 0x10000 <= value < 0x800000000000 and value % 8 == 0

        unit = memory.read_u64(owner + object_layout["owner_data"])
        handle, resolved_owner = registry.resolve_unit(memory, unit)
        if resolved_owner != owner:
            raise RuntimeError("Component owner mismatches unit registry")

        def traverse():
            head = memory.read_u64(owner + layout["head"])
            previous, node = owner + layout["sentinel"], head
            visited, identities, result = set(), [], []
            while node:
                if not pointer(node) or node in visited or len(visited) >= 4096:
                    raise RuntimeError("Invalid or cyclic unit component list")
                visited.add(node)
                wrapper = node - layout["node"]
                raw = memory.read(wrapper + layout["snapshot_start"], layout["snapshot_size"])
                values = decoder.unpack_from(raw)
                tag, full, prior, following, backlink, data = reorder(values) if reorder else values
                if prior != previous or backlink != owner:
                    raise RuntimeError("Unit component link changed or has wrong owner")
                if not verify and registry.resolve_handle(memory, full) != wrapper:
                    raise RuntimeError("Component handle mismatches registry")
                identities.append((wrapper, tag, full, prior, following, data))
                result.append((tag, wrapper, full, data))
                previous, node = node, following
            if verify:
                verify(memory, ((full, wrapper) for _, wrapper, full, _ in result))
            if memory.read_u64(owner + layout["head"]) != head:
                raise RuntimeError("Unit component head changed while reading")
            return head, identities, result

        verify = getattr(registry, 'verify_owners', None)
        last_error = None
        for _attempt in range(4):
            if _attempt and (memory.read_u64(owner + object_layout["owner_data"]) != unit
                             or registry.resolve_unit(memory, unit) != (handle, owner)):
                raise RuntimeError("Component owner mismatches unit registry")
            try:
                current_head, identities, result = traverse()
                # A retry is a fresh read of the same verified unit. The head
                # may legitimately differ from a discarded unstable attempt.
                # Require two equal traversals within this attempt, never an
                # obsolete head retained from the first failed attempt.
                second_head, second_ids, second_result = traverse()
                if (identities != second_ids or result != second_result
                        or current_head != second_head
                        or memory.read_u64(owner + object_layout["owner_data"]) != unit
                        or registry.resolve_unit(memory, unit) != (handle, owner)):
                    raise RuntimeError("Unit component identity changed while reading")
                return result
            except RuntimeError as exc:
                last_error = exc
                if "changed" not in str(exc):
                    raise
        raise RuntimeError("Unit component list remained unstable after retries") from last_error

    def components(self, memory, registry, owner, names):
        result = {}
        owner_data = self.profile.section("registry")["owner_data"]
        unit_offset = self.profile.section("layouts")["ability"]["unit_owner"]
        for tag, wrapper, handle, data in self.nodes(memory, registry, owner):
            name = names.get(tag)
            if name is not None:
                if not data or memory.read_u64(data + unit_offset) != memory.read_u64(owner + owner_data):
                    raise RuntimeError("Invalid component unit link")
                if name in result:
                    raise RuntimeError("Duplicate built-in unit component")
                result[name] = (wrapper, data)
        return result
