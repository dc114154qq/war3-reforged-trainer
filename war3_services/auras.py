"""Hidden auras and passives. Only edit instances added in this map session."""
from war3_game_session import selection_read_scope, SessionError
from war3_services.ability_bundle import run_indexed_bundle


# Retain the original Ctrl+Num1 set and its level caps. AOr2 is the four-rank aura.
AURA_LEVELS = {'AHab': 3, 'AHad': 3, 'AOr2': 4, 'AUau': 3, 'AUav': 3,
               'AEar': 3, 'AEah': 3, 'Aabr': 1, 'ACac': 1}
SELF_BUFFS = {'AHab': 'BHab', 'AHad': 'BHad', 'AOr2': 'BOae', 'AUau': 'BUau',
              'AUav': 'BUav', 'AEar': 'BEar', 'AEah': 'BEah', 'Aabr': 'Babr', 'ACac': 'BOac'}
PASSIVE_LEVELS = {'AHbh': 3, 'AOcr': 3, 'Acdb': 4, 'ACce': 1, 'ACes': 1, 'ACrn': 1, 'ACpv': 1}


def aura_entries(code, level, remove, *, passive=False):
    limits = PASSIVE_LEVELS if passive else AURA_LEVELS
    if code == 'all':
        return tuple((key, 0 if remove else cap) for key, cap in limits.items())
    if not isinstance(code, str) or code not in limits:
        if passive:
            raise ValueError('请选择被动技能')
        raise ValueError('请选择光环')
    if remove:
        return ((code, 0),)
    if str(level) not in {str(n) for n in range(1, limits[code] + 1)}:
        if passive:
            raise ValueError('被动技能等级超出可选范围')
        raise ValueError('光环等级超出可选范围')
    return ((code, int(level)),)


def edit_auras(host, code, level, *, remove=False, passive=False):
    entries = aura_entries(code, level, remove, passive=passive)
    bundle = tuple((int.from_bytes(key.encode('ascii'), 'big'), rank) for key, rank in entries)
    engine = host._engine_instance_24268()
    session = engine.session
    with selection_read_scope(host, session):
        refs = host._capture_unit_refs_24268()
        bindings = engine.bind_unit_refs(refs, strict_selection=True)
        owned = session.cache.setdefault('hidden_passives' if passive else 'hidden_auras', {})
        counts = dict(changed=0, skipped=0, unchanged=0)

        def apply_entry(rawcode, rank):
            if remove and not any((ref, rawcode) in owned for _, ref in bindings):
                counts['skipped'] += len(bindings)
                return dict(changed=0)
            rows = {row['handle']: row for row in engine.ability_batch(rawcode)['rows']}
            if len(rows) != len(bindings) or any(rows.get(native.value, {}).get('rawcode') != ref.rawcode
                                                 for native, ref in bindings):
                raise SessionError('选中单位已变化，请重新读取')
            changed = 0
            buff_code = 0
            if not passive:
                buff = SELF_BUFFS[rawcode.to_bytes(4, 'big').decode('ascii')]
                buff_code = int.from_bytes(buff.encode('ascii'), 'big')
            for native, ref in bindings:
                key = (ref, rawcode)
                row = rows[native.value]
                current = row['after_handle']
                expected, buff_handle = owned.get(key, (0, 0))
                if current != expected:
                    owned.pop(key, None)
                    buff_handle = 0
                # A map skill can have an instance at level zero, or a level
                # without an accessible instance. Both belong to the map.
                if key not in owned and (remove or current or row['after']):
                    counts['skipped'] += 1
                    continue
                if not remove and current and row['after'] == rank:
                    counts['unchanged'] += 1
                    continue
                with host._process_memory() as memory:
                    registry, _, _ = session.prepare(memory)
                    session.resolve(memory, registry, ref)
                binding = (current, ref.rawcode, buff_code, buff_handle)
                result = engine.ability_batch(rawcode, 2 if remove else 1, rank, native.value, aura=binding)
                target, = (r for r in result['rows'] if r['handle'] == native.value)
                if target['rawcode'] != ref.rawcode or target['before_handle'] != current:
                    raise SessionError('选中单位已变化，请重新读取')
                if remove:
                    owned.pop(key, None)
                else:
                    owned[key] = (target['after_handle'], result['self_buff'])
                changed += result['changed']
                counts['changed'] += result['changed']
            return dict(changed=changed)

        result = run_indexed_bundle(host, bundle, apply_entry=apply_entry)
        return result, counts
