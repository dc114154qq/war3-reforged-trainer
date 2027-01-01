"""Keep the standard effect list and reporting order, even after partial success."""
from war3_protocols.effect_group import MODES, MAX_PAIRS
from war3_adapter.session import selection_read_scope


def standard_actions(host, codes):
    session = getattr(host, '_game_session', None)
    engine = host._engine_instance_24268() if session is not None else None
    if getattr(engine, '_supports_bound_operation', lambda _:False)('effect_group') is not True:
        return tuple((code, host.apply_direct_immediate_ability if code in ('Aroa','Absk')
                      else host.apply_direct_ability_to_selected_unit) for code in codes)
    results = {}
    refs = None

    def run(code):
        nonlocal refs
        if code not in results:
            with selection_read_scope(host,session):
                if refs is None:
                    refs = host._capture_unit_refs_24268()
                start = codes.index(code)
                part = codes[start:start + min(11, MAX_PAIRS//len(refs))]
                raw = tuple(int.from_bytes(k.encode(),'big') for k in part)
                for value in raw:
                    session.profile.adapter.effects.vtable_for(MODES[value])
                report = engine.bound_skill_group('effect_group',refs,raw)
                for key,row in zip(part,report['rows']):
                    results[key] = row['changed']
                if report['error']:
                    error = RuntimeError('Standard effect group stopped')
                    error.report = dict(operation='effect' if report['reason'] else 'effect_group',
                        failure_observation=dict(error=report['reason'] or report['error']),result=report)
                    results[part[report['completed']]] = error
        value = results[code]
        if isinstance(value, Exception):
            raise value
        return value

    return tuple((code,run) for code in codes)
