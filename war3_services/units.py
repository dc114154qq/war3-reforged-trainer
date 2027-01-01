"""units operations; transport and lifecycle belong to GameSession."""
from war3_protocols.selection import SIGNATURES
from war3_protocols.hero import SIGNATURES as HERO_SIGNATURES, build_work, decode_work

class UnitsService:
    def instant_move(self, viewport, *, preview=False):
        from war3_protocols import instant_move
        names = tuple(name for name, _ in instant_move.SIGNATURES)
        return self._execute(
            'instant_move', names,
            lambda entries, tls: instant_move.build_work(entries, tls, viewport, preview=preview),
            lambda payload, count: instant_move.decode_work(payload, count, preview=preview),
            dict(viewport=viewport, preview=preview),
        )

    def production_template(self, *, action, epoch, **params):
        from war3_protocols.production_template import SIGNATURES, build_work, decode_work

        def build(entries, tls):
            session = self.session
            if session.epoch != epoch:
                raise ValueError('Stale production template session')
            resolver = session.profile.section('addresses')['unit_resolver']
            if not resolver:
                raise ValueError('Missing production unit resolver')
            return build_work(entries, tls, session.identity.module_base + resolver, action=action, **params)

        return self._execute('production_template', tuple(n for n, _ in SIGNATURES), build, decode_work,
                             dict(action=action, epoch=epoch, code=params.get('code')))

    def unit_field_hero_int(self,fields,action=0,target_unit=0,rawcode=0):
        from war3_protocols.unit_field_hero_int import SIGNATURES as INT_SIGNATURES,enabled_for,build_work,decode_work,details
        if not enabled_for(self.session.profile):
            raise ValueError('此智力兼容路径仅适用于精确匹配的 3.0.1.24342')
        fields=tuple(fields)
        names=tuple(n for n,_ in SIGNATURES)+tuple(n for n,_ in (INT_SIGNATURES if action else INT_SIGNATURES[:1]))
        def builder(entries,tls):
            if not enabled_for(self.session.profile):raise RuntimeError('智力兼容目标版本已变化')
            return build_work(entries,tls,fields,action,target_unit,rawcode)
        def decoder(payload,count):
            from war3_services.operation_trace import record_operation_phase
            record_operation_phase(self,'hero_intelligence_readback',compatibility='3.0.1.24342',
                                   requested_fields=fields,action=action,details=details(payload))
            return decode_work(payload,count)
        return self._execute('unit_field_hero_int',names,builder,decoder,
            dict(fields=fields,action=action,target_unit=target_unit,rawcode=rawcode,compatibility='3.0.1.24342'))

    def unit_fields(self,fields,action=0,target_unit=0,rawcode=0,*,range_ref=None):
        from war3_protocols.unit_field import (field_signatures, build_work, decode_work,
                                              handler_indices, has_range_adjuster, SECONDARY_RANGE)
        fields=tuple(fields)
        FIELD_SIGNATURES=field_signatures(fields)
        names=tuple(n for n,_ in SIGNATURES)+tuple(FIELD_SIGNATURES[i][0] for i in sorted(handler_indices(fields,action)))

        def builder(entries, tls):
            binding = None
            if range_ref is not None:
                from war3_adapter.session import UnitRef
                if (type(range_ref) is not UnitRef or range_ref.rawcode != rawcode
                        or not action or len(fields) != 1 or fields[0][:3] != SECONDARY_RANGE):
                    raise ValueError('武器范围目标已变化，请重新读取')
                with self.memory_factory(self.pid) as memory:
                    registry, _, _ = self.session.prepare(memory)
                    self.session.resolve(memory, registry, range_ref)
                    profile = self.session.profile
                    if not has_range_adjuster(profile):
                        raise RuntimeError('游戏会话已变化，请重新读取')
                    obj = range_ref.address.value
                    attack = memory.read_u64(obj + profile.bridge_layout['unit_attack'])
                    binding = (registry.base, obj, range_ref.handle.value, attack)
            return build_work(entries, tls, fields, action, target_unit, rawcode, range_binding=binding)

        return self._execute('unit_field', names, builder, decode_work,
            dict(fields=fields,action=action,target_unit=target_unit,rawcode=rawcode))

    def clone_state(self, *, expected_sources, **options):
        from war3_protocols.clone_state import SIGNATURES as STATE_SIGNATURES, build_work, decode_work
        from war3_protocols.clone import SIGNATURES as CLONE_SIGNATURES, CLONE_KEEP, CLONE_COPY_ABILITIES, CLONE_COPY_ITEMS, CLONE_PRESERVE_OWNER, CLONE_USE_SPAWN, CLONE_ALLOW_PARTIAL_ABILITIES
        from war3_protocols.clone_bound import validate_expected_sources
        validate_expected_sources(expected_sources)
        flags=CLONE_COPY_ABILITIES|CLONE_COPY_ITEMS
        if options.get('keep'):flags|=CLONE_KEEP
        if options.get('preserve_owner'):flags|=CLONE_PRESERVE_OWNER
        if options.get('spawn'):flags|=CLONE_USE_SPAWN
        if options.get('allow_partial_abilities'):flags|=CLONE_ALLOW_PARTIAL_ABILITIES
        names=tuple(dict.fromkeys(name for name,_ in SIGNATURES+CLONE_SIGNATURES+STATE_SIGNATURES))
        def builder(entries,tls):
            with self.memory_factory(self.pid) as memory:
                registry,_,_=self.session.prepare(memory);self.session.require_write()
                for _,ref in expected_sources:self.session.resolve(memory,registry,ref)
                image_size=self.session.profile.section('fingerprint')['image_size']
                return build_work(entries,tls,base=registry.base,
                    unit_resolver=registry.base+self.session.profile.section('addresses')['unit_resolver'],
                    image_size=image_size,
                    expected_sources=expected_sources,layout=self.session.profile.adapter.talents.clone_layout(),flags=flags,
                    spawn_x_bits=options.get('spawn_x_bits',0),spawn_y_bits=options.get('spawn_y_bits',0))
        request=dict(options,expected_sources=tuple(dict(native_handle=n.value,full_handle=r.handle.value,
            object_address=r.address.value,rawcode=r.rawcode) for n,r in expected_sources))
        return self._execute('clone_state',names,builder,
            lambda payload,count:decode_work(payload,count,expected_sources=expected_sources),request)

    def hero_progress(self,target=0):
        if isinstance(target,bool) or not isinstance(target,int) or not 0<=target<=100000:
            raise ValueError('Hero level must be integer 1..100000; 0 means read-only query')
        names=tuple(n for n,_ in SIGNATURES)+tuple(n for n,_ in HERO_SIGNATURES)
        return self._execute('hero',names,lambda entries,tls:build_work(entries,tls,target),decode_work,dict(target=target))


    def hero_attributes(self, target=None):
        from war3_protocols.hero_attributes import (
            SIGNATURES as ATTRIBUTE_SIGNATURES,
            build_work as build,
            decode_work as decode,
        )
        if target is not None:
            values = (target,) * 3 if isinstance(target, int) and not isinstance(target, bool) else tuple(target)
            if len(values) != 3 or any(
                isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 1_000_000_000
                for value in values
            ):
                raise ValueError('Hero attributes must contain three integers in 0..1000000000')
        names = tuple(name for name, _signature in SIGNATURES + ATTRIBUTE_SIGNATURES)
        return self._execute(
            'hero_attributes', names,
            lambda entries, tls: build(entries, tls, target),
            decode,
            dict(target=target),
        )


    def attack_speed(self, unit_object, attack, full_handle,
                     rawcode, target_aps=0.0, weapon=0):
        from war3_protocols.attack_speed import (
            SIGNATURES as ATTACK_SPEED_SIGNATURES,
            build_work as build,
            decode_work as decode,
        )
        values = (unit_object, attack, full_handle, rawcode, weapon)
        if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
            raise ValueError('Attack-speed identities must be integers')
        if not all(values[:4]) or weapon not in (0, 1):
            raise ValueError('Invalid attack-speed identity')
        target_aps = float(target_aps)
        if not 0.0 <= target_aps <= 1000.0:
            raise ValueError('True attack speed must be in 0..1000 attacks per second')
        names = tuple(name for name, _signature in SIGNATURES + ATTACK_SPEED_SIGNATURES)
        return self._execute(
            'attack_speed', names,
            lambda entries, tls: build(
                entries, tls, unit_object, attack, full_handle,
                rawcode, self._attack_speed_module_base, target_aps, weapon,
            ),
            decode,
            dict(unit_object=unit_object, attack=attack, full_handle=full_handle,
                 rawcode=rawcode, target_aps=target_aps, weapon=weapon),
        )


    def bind_unit_refs(self, refs, strict_selection=True):
        """Resolve exact external identities into the Native handle namespace."""
        return self._bound_read(refs, strict_selection)

    def supports_panel_read(self):
        return self._supports_bound_operation('panel_read')

    def supports_pause_toggle(self):
        from war3_engine_transport import bridge_metadata
        from war3_protocols.unit_action import TOGGLE_ABI
        pe, exports, _ = bridge_metadata(self.image.read_bytes())
        marker = exports.get(b'unit_pause_toggle_abi')
        return marker is not None and pe.get_data(marker, len(TOGGLE_ABI)) == TOGGLE_ABI

    def _supports_bound_operation(self, kind):
        from war3_adapter.capabilities import CapabilitySet
        from war3_engine_transport import bridge_metadata
        from war3_operations import protocol
        if not CapabilitySet(self.session.profile).check(kind).available:
            return False
        spec, module = protocol(kind)
        pe, exports, _ = bridge_metadata(self.image.read_bytes())
        marker = exports.get(spec.marker)
        return (marker is not None and spec.query in exports
                and pe.get_data(marker, len(module.ABI)) == module.ABI)

    def write_bound_fields(self, refs, expected, edits):
        from war3_protocols import batch_write
        from war3_protocols.unit_field import has_range_adjuster
        refs = batch_write.unit_bindings.validate_refs(refs)
        def builder(entries, tls):
            with self.memory_factory(self.pid) as memory:
                registry, _, _ = self.session.prepare(memory)
                self.session.require_write()
                profile = self.session.profile
                adjusted = 'attack2_range' in dict(edits) and has_range_adjuster(profile)
                attacks = []
                for ref in refs:
                    self.session.resolve(memory, registry, ref)
                    attack = 0
                    if adjusted:
                        attack = memory.read_u64(ref.address.value + profile.bridge_layout['unit_attack'])
                        if not attack:
                            raise RuntimeError('武器范围目标已变化，请重新读取')
                    attacks.append(attack)
                return batch_write.build_work(entries, tls, base=registry.base,
                    unit_resolver=registry.base + profile.section('addresses')['unit_resolver'],
                    refs=refs, expected=expected, attacks=attacks, edits=edits)
        return self._execute('batch_write', batch_write.names_for(edits), builder,
            lambda data, count: batch_write.decode_work(data, count, refs=refs, expected=expected, edits=edits),
            dict(expected_count=len(refs), edits=edits))

    def panel_read(self, refs, groups, *, strict_selection, panel=True):
        return self._bound_read(refs, strict_selection, groups=groups, panel=panel)

    def inspect_fields(self, refs, mode, **options):
        from war3_protocols import inspect_fields as protocol
        refs = protocol.unit_bindings.validate_refs(refs)
        params = dict(refs=refs, mode=mode, **options)
        names = tuple(n for n,_ in SIGNATURES + protocol.MODULES[mode].SIGNATURES)
        def build(entries, tls):
            with self.memory_factory(self.pid) as memory:
                registry, _, _ = self.session.prepare(memory)
                for ref in refs:
                    self.session.resolve(memory, registry, ref)
                return protocol.build_work(entries, tls, base=registry.base,
                    resolver=registry.base+self.session.profile.section('addresses')['unit_resolver'], **params)
        return self._execute('inspect_fields', names, build,
            lambda data,count: protocol.decode_work(data,count,**params),
            dict(mode=mode, expected_count=len(refs)))

    def _bound_read(self, refs, strict_selection, *, groups=None, panel=False):
        from war3_adapter.session import FullHandle, ObjectAddress, UnitRef
        if type(strict_selection) is not bool:
            raise TypeError('Unit binding selection mode must be boolean')
        if type(refs) is not tuple or not 1 <= len(refs) <= 24:
            raise ValueError('Unit binding requires a tuple of 1..24 UnitRef objects')
        if any(type(ref) is not UnitRef or type(ref.handle) is not FullHandle
               or type(ref.address) is not ObjectAddress for ref in refs):
            raise TypeError('Unit binding requires UnitRef with full handles and object addresses')
        if (len({ref.handle.value for ref in refs}) != len(refs)
                or len({ref.address.value for ref in refs}) != len(refs)):
            raise ValueError('Unit binding contains duplicate object identities')
        if any((ref.session, ref.epoch) != (refs[0].session, refs[0].epoch) for ref in refs):
            raise ValueError('Unit binding sources belong to different sessions or epochs')
        if groups is None:
            from war3_protocols.unit_bindings import build_work as build, decode_work as decode
            kind = 'unit_bindings'
            names = tuple(name for name, _ in SIGNATURES)
            build_options = {}
            decode_options = dict(expected_sources=refs)
        else:
            from war3_protocols.panel_read import build_work as build, decode_work as decode, names_for
            kind = 'panel_read'
            names = names_for(groups, panel)
            build_options = dict(groups=groups, panel=panel)
            decode_options = dict(refs=refs, strict_selection=strict_selection, **build_options)

        def builder(entries, tls):
            with self.memory_factory(self.pid) as memory:
                registry, _, _ = self.session.prepare(memory)
                for ref in refs:
                    self.session.resolve(memory, registry, ref)
                resolver_rva = self.session.profile.section('addresses')['unit_resolver']
                if not resolver_rva:
                    raise ValueError('Unit binding resolver has not been adapted')
                return build(entries, tls, base=registry.base,
                             unit_resolver=registry.base + resolver_rva,
                             refs=refs, strict_selection=strict_selection, **build_options)

        def decoder(payload,count):
            bindings=decode(payload,count,**decode_options)
            with self.memory_factory(self.pid) as memory:
                registry,_,_=self.session.prepare(memory)
                for ref in refs:self.session.resolve(memory,registry,ref)
            return bindings

        return self._execute(
            kind, names, builder,
            decoder,
            dict(strict_selection=strict_selection, expected_count=len(refs),
                 sources=tuple(dict(full_handle=ref.handle.value,
                                    object_address=ref.address.value, rawcode=ref.rawcode)
                               for ref in refs)),
        )


    def clone_batch(self, *, keep=False, preserve_owner=False,
                    copy_abilities=True, copy_items=True,
                    spawn=False, spawn_x_bits=0, spawn_y_bits=0,
                    expected_sources=None, allow_partial_abilities=False):
        from war3_protocols.clone import (
            SIGNATURES as CLONE_SIGNATURES,
            CLONE_COPY_ABILITIES, CLONE_COPY_ITEMS, CLONE_KEEP,
            CLONE_PRESERVE_OWNER, CLONE_USE_SPAWN, CLONE_ALLOW_PARTIAL_ABILITIES,
            build_work as build, decode_work as decode,
        )
        flags = 0
        if keep: flags |= CLONE_KEEP
        if preserve_owner: flags |= CLONE_PRESERVE_OWNER
        if copy_abilities: flags |= CLONE_COPY_ABILITIES
        if copy_items: flags |= CLONE_COPY_ITEMS
        if spawn: flags |= CLONE_USE_SPAWN
        if allow_partial_abilities: flags |= CLONE_ALLOW_PARTIAL_ABILITIES
        names = tuple(n for n, _ in SIGNATURES + CLONE_SIGNATURES)
        request = dict(keep=keep, preserve_owner=preserve_owner,
                       copy_abilities=copy_abilities, copy_items=copy_items,
                       spawn=spawn, spawn_x_bits=spawn_x_bits, spawn_y_bits=spawn_y_bits,
                       allow_partial_abilities=allow_partial_abilities)
        if expected_sources is None:
            return self._execute(
                'clone', names,
                lambda entries, tls: build(entries, tls, flags=flags,
                                           spawn_x_bits=spawn_x_bits,
                                           spawn_y_bits=spawn_y_bits),
                decode, request,
            )
        from war3_protocols.clone_bound import (
            build_work as build_bound, decode_work as decode_bound,
            validate_expected_sources,
        )
        validate_expected_sources(expected_sources)
        request['expected_sources'] = tuple(dict(
            native_handle=native.value, full_handle=ref.handle.value,
            object_address=ref.address.value, rawcode=ref.rawcode,
        ) for native, ref in expected_sources)

        def builder(entries, tls):
            # Reopen and verify the process/map and every original object on
            # each iteration. Never rebuild the bindings from current selection.
            with self.memory_factory(self.pid) as memory:
                registry, _, _ = self.session.prepare(memory)
                self.session.require_write()
                for _, ref in expected_sources:
                    self.session.resolve(memory, registry, ref)
                resolver_rva = self.session.profile.section('addresses')['unit_resolver']
                if not resolver_rva:
                    raise ValueError('Bound clone unit resolver has not been adapted')
                return build_bound(
                    entries, tls, base=registry.base,
                    unit_resolver=registry.base + resolver_rva,
                    expected_sources=expected_sources, flags=flags,
                    spawn_x_bits=spawn_x_bits, spawn_y_bits=spawn_y_bits,
                )

        return self._execute(
            'clone_bound', names, builder,
            lambda payload, count: decode_bound(payload, count, expected_sources=expected_sources),
            request,
        )


    def unit_action_batch(self, action, *, value=0, x_bits=0, y_bits=0,
                          scale_x_bits=0, scale_y_bits=0, scale_z_bits=0):
        from war3_protocols.unit_action import required_names, build_work as build, decode_work as decode
        if not isinstance(action, int) or isinstance(action, bool):
            raise ValueError('Invalid current-engine unit action')
        names = tuple(n for n, _ in SIGNATURES) + required_names(action)
        return self._execute(
            'unit_action', names,
            lambda entries, tls: build(
                entries, tls, action, value=value, x_bits=x_bits, y_bits=y_bits,
                scale_x_bits=scale_x_bits, scale_y_bits=scale_y_bits,
                scale_z_bits=scale_z_bits,
            ),
            decode,
            dict(action=action, value=value, x_bits=x_bits, y_bits=y_bits,
                 scale_x_bits=scale_x_bits, scale_y_bits=scale_y_bits,
                 scale_z_bits=scale_z_bits),
        )


    def unit_stats(self, action=0, value=0, target_unit=0):
        from war3_protocols.unit_stats import (
            SIGNATURES as UNIT_STATS_SIGNATURES,
            build_work as build,
            decode_work as decode,
        )
        names = tuple(name for name, _signature in SIGNATURES + UNIT_STATS_SIGNATURES)
        return self._execute(
            'unit_stats', names,
            lambda entries, tls: build(entries, tls, int(action), value, int(target_unit)),
            decode,
            dict(action=int(action), value=value, target_unit=int(target_unit)),
        )


    def position_batch(self, x_bits, y_bits):
        from war3_protocols.position import SIGNATURES as POSITION_SIGNATURES, build_work as build, decode_work as decode
        if (isinstance(x_bits, bool) or not isinstance(x_bits, int)
                or isinstance(y_bits, bool) or not isinstance(y_bits, int)):
            raise ValueError('Position bits must be integers')
        names = tuple(n for n, _ in SIGNATURES + POSITION_SIGNATURES)
        return self._execute(
            'position', names,
            lambda entries, tls: build(entries, tls, x_bits, y_bits),
            decode,
            dict(x_bits=x_bits, y_bits=y_bits),
        )


    def position_target_batch(self, target_unit, x_bits, y_bits):
        from war3_protocols.position_target import (
            SIGNATURES as POSITION_SIGNATURES,
            build_work as build,
            decode_work as decode,
        )
        if (isinstance(target_unit, bool) or not isinstance(target_unit, int)
                or not 0 < target_unit <= 0xFFFFFFFFFFFFFFFF
                or isinstance(x_bits, bool) or not isinstance(x_bits, int)
                or isinstance(y_bits, bool) or not isinstance(y_bits, int)):
            raise ValueError('Invalid targeted position operation')
        names = tuple(n for n, _ in SIGNATURES + POSITION_SIGNATURES)
        return self._execute(
            'position_target', names,
            lambda entries, tls: build(entries, tls, target_unit, x_bits, y_bits),
            decode,
            dict(target_unit=target_unit, x_bits=x_bits, y_bits=y_bits),
        )


    def spawn_batch(self, rawcode, x_bits=0, y_bits=0, facing_bits=0):
        from war3_protocols.spawn import SIGNATURES as SPAWN_SIGNATURES, build_work as build, decode_work as decode
        values = (rawcode, x_bits, y_bits, facing_bits)
        if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
            raise ValueError('Spawn arguments must be integers')
        if not 0 < rawcode <= 0xFFFFFFFF or any(not 0 <= value <= 0xFFFFFFFF for value in values[1:]):
            raise ValueError('Invalid current-engine spawn operation')
        names = tuple(n for n, _ in SPAWN_SIGNATURES)
        return self._execute(
            'spawn', names,
            lambda entries, tls: build(entries, tls, rawcode, x_bits, y_bits, facing_bits),
            decode,
            dict(rawcode=rawcode, x_bits=x_bits, y_bits=y_bits, facing_bits=facing_bits),
        )
