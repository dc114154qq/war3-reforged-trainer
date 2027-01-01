"""abilities operations; transport and lifecycle belong to GameSession."""
from war3_protocols.selection import SIGNATURES

class AbilitiesService:
    def bound_skill_group(self, kind, refs, skills, **options):
        from war3_operations import protocol
        from war3_protocols.unit_bindings import validate_refs
        if kind not in ('hidden_skills','effect_group'):
            raise ValueError('Unknown skill group')
        refs=validate_refs(refs)
        _, module=protocol(kind)
        request=dict(refs=refs,skills=skills,**options)
        def build(entries,tls):
            with self.memory_factory(self.pid) as memory:
                registry,_,_=self.session.prepare(memory)
                self.session.require_write()
                for ref in refs:
                    self.session.resolve(memory,registry,ref)
                resolver=self.session.profile.section('addresses')['unit_resolver']
                return module.build_work(entries,tls,base=registry.base,
                    unit_resolver=registry.base+resolver,**request)
        return self._execute(kind,tuple(name for name,_ in module.SIGNATURES),build,
            lambda data,count:module.decode_work(data,count,**request),
            dict(skills=skills,expected_count=len(refs),remove=options.get('remove',False)))

    def ability_definitions(self, codes):
        from war3_protocols.ability_definition import SIGNATURES, build_work, decode_work
        codes = tuple(codes)
        return self._execute('ability_definition', tuple(n for n, _ in SIGNATURES),
            lambda entries, tls: build_work(entries, tls, codes), decode_work,
            dict(rawcodes=codes))

    def direct_cast(self, rawcode, action, *, mode=3, passes=1, area=100000.0, state=None):
        from war3_protocols.direct_cast import SIGNATURES as CAST, build_work, decode_work
        from war3_adapter.profile import current_profile
        def build(entries, tls):
            with self.memory_factory(self.pid) as memory:
                registry, _, _ = self.session.prepare(memory)
                self.session.require_write()
                base = registry.base
            return build_work(entries, tls, module_base=base,
                unit_resolver=base+current_profile().section('addresses')['unit_resolver'],
                action=action, rawcode=rawcode, mode=mode, passes=passes, area=area, state=state)
        return self._execute('direct_cast', tuple(n for n, _ in SIGNATURES+CAST),
            build, decode_work, dict(rawcode=rawcode, action=action, mode=mode, passes=passes))

    def ability_batch(self,rawcode,action=0,level=0,target_unit=0,*,aura=None):
        from war3_protocols.ability import AURA_SIGNATURES,SIGNATURES as ABILITIES,build_work as build,decode_work as decode
        if (isinstance(rawcode,bool) or not isinstance(rawcode,int) or not 0<rawcode<=0xffffffff
            or isinstance(action,bool) or not isinstance(action,int) or action not in range(6)
            or isinstance(level,bool) or not isinstance(level,int) or not 0<=level<=100000
            or (action in (3,4) and not level) or (action in (0,2,5) and level)):
            raise ValueError('Invalid current-engine ability operation')
        names=tuple(n for n,_ in SIGNATURES+ABILITIES+(AURA_SIGNATURES if aura is not None else ()))
        return self._execute('ability',names,lambda entries,tls:build(entries,tls,rawcode,action,level,target_unit,aura=aura),decode,
                             dict(rawcode=rawcode,action=action,level=level,target_unit=target_unit,aura=aura))


    def ability_field_batch(self, rawcode, level, action, fields, target_unit=0):
        from war3_protocols.ability_field import (
            SIGNATURES as FIELD_SIGNATURES,
            build_work as build,
            decode_work as decode,
        )
        if (isinstance(rawcode, bool) or not isinstance(rawcode, int) or not 0 < rawcode <= 0xFFFFFFFF
                or isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 1000
                or isinstance(action, bool) or action not in (0, 1)
                or isinstance(target_unit, bool) or not isinstance(target_unit, int)
                or not 0 <= target_unit <= 0xFFFFFFFFFFFFFFFF):
            raise ValueError('Invalid current-engine ability field operation')
        names = tuple(n for n, _ in SIGNATURES + FIELD_SIGNATURES)
        return self._execute(
            'ability_field',
            names,
            lambda entries, tls: build(
                entries, tls, rawcode, level, action, fields, target_unit,
            ),
            decode,
            dict(rawcode=rawcode, level=level, action=action,
                 field_count=len(fields), target_unit=target_unit),
        )


    def effect_batch(self, rawcode, action, x_bits=0, y_bits=0, *, area_bits=0, passes=1, use_unit_position=False):
        from war3_protocols.effect import SIGNATURES as EFFECT_SIGNATURES, build_work as build, decode_work as decode
        if (isinstance(rawcode, bool) or not isinstance(rawcode, int) or not 0 < rawcode <= 0xFFFFFFFF
                or isinstance(action, bool) or action not in range(1, 5)
                or any(isinstance(value, bool) or not isinstance(value, int)
                       for value in (x_bits, y_bits, area_bits, passes))
                or not 0 <= area_bits <= 0xFFFFFFFF or not 1 <= passes <= 255):
            raise ValueError('Invalid current-engine effect operation')
        wire_x = x_bits if action == 3 else area_bits
        wire_y = y_bits if action == 3 else passes
        names = tuple(n for n, _ in SIGNATURES + EFFECT_SIGNATURES)
        return self._execute(
            'effect', names,
            lambda entries, tls: build(
                entries, tls, rawcode, action, wire_x, wire_y, area_bits,
                resolver=self._effect_resolver,
                use_unit_position=use_unit_position,
                unit_map=self._effect_unit_map,
            ),
            decode,
            dict(rawcode=rawcode, action=action, x_bits=x_bits, y_bits=y_bits,
                 area_bits=area_bits, passes=passes),
        )


    def world_effect_batch(self, rawcode, action, success_limit=0):
        from war3_protocols.world_effect import (
            SIGNATURES as WORLD_EFFECT_SIGNATURES,
            build_work as build,
            decode_work as decode,
        )
        if (isinstance(rawcode, bool) or not isinstance(rawcode, int) or not 0 < rawcode <= 0xFFFFFFFF
                or isinstance(action, bool) or action not in (1, 2, 3)
                or isinstance(success_limit, bool) or not 0 <= success_limit <= 65535):
            raise ValueError('Invalid current-engine world effect operation')
        names = tuple(n for n, _ in WORLD_EFFECT_SIGNATURES)
        return self._execute(
            'world_effect', names,
            lambda entries, tls: build(
                entries, tls, rawcode, action, success_limit,
                resolver=self._effect_resolver,
            ),
            decode,
            dict(rawcode=rawcode, action=action, success_limit=success_limit),
        )


    def world_cast(self, rawcode, action, *, order_id=0, cast_kind=1, area=0.0,
                   source=0, ability_handle=0, target=0, prior_area=0, added=0):
        from war3_protocols.world_cast import (
            SIGNATURES as CAST_SIGNATURES, build_work, decode_work,
        )
        from war3_protocols.selection import SIGNATURES as SELECTION_SIGNATURES
        names = tuple(name for name, _ in SELECTION_SIGNATURES + CAST_SIGNATURES)
        return self._execute(
            'world_cast', names,
            lambda entries, tls: build_work(
                entries, tls, action=action, rawcode=rawcode,
                order_id=order_id, cast_kind=cast_kind, area=area, source=source,
                ability_handle=ability_handle, target=target,
                prior_area=prior_area, added=added,
            ),
            decode_work,
            dict(action=action, rawcode=rawcode, order_id=order_id,
                 cast_kind=cast_kind, area=area, source=source,
                 ability_handle=ability_handle, target=target,
                 prior_area=prior_area, added=added),
        )
