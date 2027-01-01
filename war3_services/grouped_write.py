"""Plan and report native batch edits. Fall back only before dispatch."""
from dataclasses import replace
import time

from war3_error_messages import describe_error
from war3_native_error_messages import NATIVE_REASONS
from war3_protocols import batch_write


def _plan(host, units, targets, memory, registry):
    """Discard all old addresses. Only identity, permissions and type survive."""
    fields = []
    expected = []
    for unit in units:
        if registry.resolve_unit(memory, unit.ref.address.value) != (unit.ref.handle.value, unit.owner):
            return None
        candidate = host._candidate_from_display_identity(memory, *unit.identity, 'batch_write', 850)
        if candidate is None or candidate.unit_type_id != unit.ref.rawcode:
            return None
        if targets.keys() & batch_write.WEAPONS.keys():
            if 'attack' not in host._selected_components(memory, unit.owner):
                return None
        catalog = {field.key: field for field in unit.fields}
        native = None
        for key in targets:
            field = catalog.get(key)
            if not field or not field.native_write or not field.writable:
                return None
            handle, rawcode = field.native_component_identity
            if not handle or rawcode != unit.ref.rawcode or native not in (None, handle):
                return None
            native = handle
            fields.append(field)
        expected.append(native)
    if len(set(expected)) != len(expected):
        return None
    edits = []
    for field in fields[:len(targets)]:
        value = host._coerce_memory_value(field.value_type, targets[field.key])
        batch_write.bits_for(field.key, value)
        edits.append((field.key, value))
    return fields, tuple(expected), tuple(edits)


def apply_group(host, units, targets, memory, ensure_session, trace):
    from war3_services.batch_edit import BatchResult, FieldResult
    if not targets.keys() <= batch_write.KEYS:
        return None
    engine = host._engine_instance_24268()
    support = getattr(engine, '_supports_bound_operation', None)
    if not support or support('batch_write') is not True:
        return None
    try:
        registry = ensure_session()
        plan = _plan(host, units, targets, memory, registry)
    except (ValueError, TypeError, OverflowError, RuntimeError, OSError):
        # Existing per-field diagnostics identify unsupported units or bad inputs.
        return None
    if plan is None:
        return None
    fields, expected, edits = plan
    pairs = [(unit, key, value) for unit in units for key, value in edits]
    trace.record('group_validated', count=len(pairs), targets=edits, handles=expected)
    trace.checkpoint()
    started = time.perf_counter()
    results = []
    stopped = ''
    try:
        response = engine.write_bound_fields(tuple(u.ref for u in units), expected, edits)
        for receipt, (unit, key, value), field in zip(response['rows'], pairs, fields):
            code = receipt['error']
            if code:
                kind = 'unit_stats' if key in batch_write.STATS else 'unit_field'
                reason = NATIVE_REASONS.get((kind, code), ('写入读回与目标值不一致',))[0]
                result = FieldResult(unit, key, targets[key], 'failed', reason)
            else:
                actual = replace(field, value=value)
                result = FieldResult(unit, key, targets[key], 'success', actual=actual.value_text())
            results.append(result)
            trace.record('field_result', pair=len(results), ref=unit.ref, key=key, receipt=receipt,
                         status=result.status, actual=result.actual, reason=result.reason, replayed=False)
        if response['error']:
            stopped = NATIVE_REASONS['batch_write',response['error']][0]
        registry = ensure_session()
        for unit in units:
            engine.session.resolve(memory, registry, unit.ref)
    except Exception as exc:
        stopped = describe_error(exc, operation='batch_write_units')['reason']
        trace.record('session_stopped', exception=repr(exc), automatic_replay=False)
        # Unconfirmed writes must not be described as never attempted.
        if not results and (getattr(exc, 'report', {}) or {}).get('dispatch_attempted', True):
            results = [FieldResult(u,k,targets[k],'failed',stopped) for u,k,_ in pairs]
    results.extend(FieldResult(u,k,targets[k],'not_attempted',stopped) for u,k,_ in pairs[len(results):])
    report = BatchResult(tuple(results), trace.log_path or '', stopped)
    trace.record('batch_complete', success=report.count('success'), failed=report.count('failed'),
                 skipped=0, not_attempted=report.count('not_attempted'), stopped=stopped,
                 elapsed_ms=(time.perf_counter()-started)*1000)
    return report
