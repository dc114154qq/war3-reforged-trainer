"""Hidden auras and passives. Only edit instances added in this map session."""
from war3_adapter.session import selection_read_scope, SessionError
from war3_services.ability_bundle import run_indexed_bundle, AbilityBundleResult, BundleFailure
from war3_protocols.hidden_skills import AURA_LEVELS, SELF_BUFFS, PASSIVE_LEVELS, MAX_PAIRS


def _grouped(host, engine, refs, bundle, remove, owned, counts):
    from war3_backend import Win10ReadLogger
    from war3_services.operation_trace import SkillTrace
    from war3_error_messages import describe_error
    failures = {}
    width = min(9, MAX_PAIRS // len(refs))
    with SkillTrace(host, Win10ReadLogger, dict(operation='hidden_skills', entries=bundle,
                    remove=remove, units=len(refs))) as trace:
        trace.bind_engine(engine)
        for start in range(0, len(bundle), width):
            skills = bundle[start:start+width]
            ownership = tuple(owned.get((ref, code), (0,0)) for code, _ in skills for ref in refs)
            if remove and not any(pair[0] for pair in ownership):
                counts['skipped'] += len(ownership)
                continue
            result = engine.bound_skill_group('hidden_skills', refs, skills,
                                              remove=remove, ownership=ownership)
            for row in result['rows']:
                code = row['code']
                key = (refs[row['index']], code)
                if row['status'] == 1:
                    if remove:
                        owned.pop(key, None)
                    else:
                        owned[key] = (row['after'], row['buff'])
                    counts['changed'] += 1
                elif row['status'] == 2:
                    if row['before'] != owned.get(key,(0,0))[0]:
                        owned.pop(key, None)
                    counts['skipped'] += 1
                elif row['status'] == 3:
                    counts['unchanged'] += 1
                else:
                    error = RuntimeError('Ability verification failed')
                    error.report = dict(operation='ability', ability_status={'error':row['error']})
                    info = describe_error(error, 'zh')
                    failures[code] = BundleFailure(code, row['rank'], info['reason'], info['reason_en'],
                                                   row['error'], trace.log_path or '', info['reason_fr'])
            if result['error']:
                error = SessionError('进程、地图或执行状态已变化，本轮技能组合已停止，请重新读取目标。')
                error.report = dict(operation='hidden_skills', result=result, automatic_replay=False)
                raise error
        trace.finish(dict(counts, failures=list(failures.values()), automatic_replays=0))
        return AbilityBundleResult(counts['changed'],len(bundle),tuple(failures.values()),trace.log_path or ''),counts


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
        owned = session.cache.setdefault('hidden_passives' if passive else 'hidden_auras', {})
        counts = dict(changed=0, skipped=0, unchanged=0)
        if getattr(engine, '_supports_bound_operation', lambda _:False)('hidden_skills') is True:
            return _grouped(host,engine,refs,bundle,remove,owned,counts)
        bindings = engine.bind_unit_refs(refs, strict_selection=True)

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
