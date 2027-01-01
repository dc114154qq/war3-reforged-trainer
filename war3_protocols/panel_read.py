"""One read-only selection shared by the panel, batch list or field editor."""
import struct

from war3_protocols import stat_details, unit_bindings, unit_field, unit_stats

HEADER = unit_bindings.WORK_SIZE
STATS = HEADER + 16
DETAILS = STATS + unit_stats.WORK_SIZE
FIELDS = DETAILS + 24 * stat_details.WORK_SIZE
MAX_GROUPS = 5
WORK_SIZE = FIELDS + MAX_GROUPS * unit_field.WORK_SIZE
ABI = struct.pack('<3I', 0x242680A3, 216, WORK_SIZE)


def names_for(groups, panel):
    signatures = list(unit_bindings.SIGNATURES)
    if panel:
        signatures.extend(unit_stats.SIGNATURES + stat_details.SIGNATURES)
    for group in groups:
        handlers = unit_field.field_signatures(group)
        signatures.extend(handlers[i] for i in sorted(unit_field.handler_indices(group, 0)))
    return tuple(dict.fromkeys(name for name, _ in signatures))


def build_work(entries, tls, *, base, unit_resolver, refs, strict_selection, groups, panel):
    if type(panel) is not bool or not 1 <= len(groups) <= MAX_GROUPS:
        raise ValueError('Invalid panel request')
    data = bytearray(unit_bindings.build_work(entries, tls, base=base, unit_resolver=unit_resolver,
                                              refs=refs, strict_selection=strict_selection))
    data.extend(struct.pack('<4I', panel, len(groups), 0, 0))
    if panel:
        data.extend(unit_stats.build_work(entries, tls))
        for ref in refs:
            data.extend(stat_details.build_work(entries, tls, target_full_handle=ref.handle.value,
                                                resolver_base=base))
    data.extend(bytes(FIELDS - len(data)))
    for group in groups:
        data.extend(unit_field.build_work(entries, tls, group))
    data.extend(bytes(WORK_SIZE - len(data)))
    validate_work(data)
    return bytes(data)


def blocks(payload, offset, module, count):
    for i in range(count):
        start = offset + i * module.WORK_SIZE
        yield payload[start:start + module.WORK_SIZE]


def validate_work(payload):
    if len(payload) != WORK_SIZE:
        raise ValueError('Invalid panel size')
    unit_bindings.validate_work(payload[:HEADER])
    count, strict = struct.unpack_from('<2I', payload, 496)
    panel, groups, error, completed = struct.unpack_from('<4I', payload, HEADER)
    if (panel > 1 or not 1 <= groups <= MAX_GROUPS or error or completed
            or (not strict or not panel) and count != 1):
        raise ValueError('Invalid panel mode')
    tls = set()
    if panel:
        stats = payload[STATS:DETAILS]
        unit_stats.validate_work(stats)
        tls.add(struct.unpack_from('<Q', stats, 536)[0])
        if any(stats[544:576]):
            raise ValueError('Unit stats must be read-only')
        base, = struct.unpack_from('<Q', payload, 480)
        for i, block in enumerate(blocks(payload, DETAILS, stat_details, count)):
            stat_details.validate_work(block)
            tls.add(struct.unpack_from('<Q', block, 568)[0])
            full, = struct.unpack_from('<Q', payload, 512 + i * 24)
            if any(block[576:616]) or struct.unpack_from('<2Q', block, 1016) != (full, base):
                raise ValueError('Invalid stat detail source')
    unused = DETAILS + count * stat_details.WORK_SIZE if panel else STATS
    if any(payload[unused:FIELDS]) or any(payload[FIELDS + groups * unit_field.WORK_SIZE:]):
        raise ValueError('Unexpected panel data')
    for block in blocks(payload, FIELDS, unit_field, groups):
        unit_field.validate_work(block)
        tls.add(struct.unpack_from('<Q', block, 576)[0])
        if any(block[584:600]) or any(block[528:576]):
            raise ValueError('Unit fields must be read-only')
    if len(tls) != 1:
        raise ValueError('Mixed panel contexts')


def decode_work(payload, count, *, refs, strict_selection, groups, panel):
    if len(payload) != WORK_SIZE:
        raise ValueError('Incomplete panel response')
    bindings = unit_bindings.decode_work(payload[:HEADER], count, expected_sources=refs)
    if (struct.unpack_from('<I', payload, 500)[0] != strict_selection or
            struct.unpack_from('<4I', payload, HEADER) != (panel, len(groups), 0, len(refs))):
        raise ValueError('Panel read incomplete or selection changed')
    expected = {native.value: ref.rawcode for native, ref in bindings}
    target = 0 if strict_selection else bindings[0][0].value

    def verify(block, rows):
        if (block[:480] != payload[:480] or len(rows) != len(expected) or
                {r['unit']: r['rawcode'] for r in rows} != expected):
            raise ValueError('Inconsistent panel selection')
        return {r['unit']: r for r in rows}

    stats, details, fields = {}, {}, []
    if panel:
        block = payload[STATS:DETAILS]
        result = unit_stats.decode_work(block, count)
        if result['action'] or result['changed'] or result['target_unit'] != target:
            raise ValueError('Unexpected panel stats')
        stats = verify(block, [r for r in result['rows'] if r['status'] == 1])
        for (native, ref), block in zip(bindings, blocks(payload, DETAILS, stat_details, len(refs))):
            if (block[:480] != payload[:480] or struct.unpack_from('<QI', block, 576) != (native.value, 0)
                    or struct.unpack_from('<Q', block, 1016)[0] != ref.handle.value):
                raise ValueError('Stat detail target changed')
            details[native.value] = stat_details.decode_work(block, count)
    for group, block in zip(groups, blocks(payload, FIELDS, unit_field, len(groups))):
        if (struct.unpack_from('<Q3I', block, 584) != (target, expected.get(target, 0), 0, len(group))
                or any(struct.unpack_from('<4I', block, 616 + i * 16) != spec for i, spec in enumerate(group))):
            raise ValueError('Unit field response differs from request')
        result = unit_field.decode_work(block, count)
        if result['changed']:
            raise ValueError('Unexpected panel mutation')
        fields.append(verify(block, result['rows']))
    return dict(bindings=bindings, stats=stats, details=details, fields=fields,
                count=len(refs), completed=len(refs), changed=0)


def failure_status(payload):
    if len(payload) != WORK_SIZE:
        return None
    binding = unit_bindings.failure_status(payload[:HEADER])
    if binding:
        return binding
    error, completed = struct.unpack_from('<2I', payload, HEADER + 8)
    selected, failed, released = struct.unpack_from('<3I', payload, 80)
    clean = 0 < selected <= 24 and released == 1 and not failed and error in (9, 10, 11)
    return dict(error=error, completed=completed, changed=0, cleanup=int(not clean),
                session_continuable=clean, read_only_rejection=True)
