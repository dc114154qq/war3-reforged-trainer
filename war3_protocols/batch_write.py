"""Fixed whitelist of native setters. Validate each per-unit result without retrying any mutation."""
import struct

from war3_protocols import unit_bindings, unit_field, unit_stats

HEADER = unit_bindings.WORK_SIZE
EXPECTED = HEADER + 16
ATTACK = EXPECTED + 24 * 8
KINDS = ATTACK + 24 * 8
COLUMNS = KINDS + 40
RESULTS = COLUMNS + 9 * unit_field.WORK_SIZE
WORK_SIZE = RESULTS + 24 * 9 * 16
ABI = struct.pack('<3I', 0x242680A4, 216, WORK_SIZE)
STATS = {'armor': 1, 'armor_type': 2, 'intelligence_total': 3}
WEAPONS = {
    'attack1_acquire_range': (int.from_bytes(b'uacq','big'), 2, 0),
    'attack1_range': (int.from_bytes(b'ua1r','big'), 2, 1),
    'attack2_range': unit_field.SECONDARY_RANGE,
    'attack1_type': (int.from_bytes(b'ua1t','big'), 1, 1),
    'attack2_type': (int.from_bytes(b'ua1t','big'), 1, 2),
    'attack2_interval': unit_field.SECONDARY_COOLDOWN,
}
KEYS = STATS.keys() | WEAPONS.keys()


def bits_for(key, value):
    if key not in KEYS:
        raise ValueError('Unsupported grouped edit')
    if key in ('armor_type', 'intelligence_total') or key.endswith('_type'):
        limit = 7 if key == 'armor_type' else 1000000 if key == 'intelligence_total' else 6
        if type(value) is not int or not 0 <= value <= limit:
            raise ValueError('Invalid grouped integer')
        return value
    bits = unit_field.value_bits(2, value)
    if key == 'attack2_interval' and not .001 <= value <= 1000:
        raise ValueError('Invalid cooldown')
    if key.endswith('_range') and not 0 <= value <= 1000000:
        raise ValueError('Invalid range')
    return bits


def names_for(edits):
    signatures = list(unit_bindings.SIGNATURES)
    if any(key in STATS for key, _ in edits):
        signatures.extend(unit_stats.SIGNATURES)
    for key, value in edits:
        if key in WEAPONS:
            fields = ((*WEAPONS[key], bits_for(key, value)),)
            handlers = unit_field.field_signatures(fields)
            signatures.extend(handlers[i] for i in sorted(unit_field.handler_indices(fields, 1)))
    return tuple(dict.fromkeys(name for name, _ in signatures))


def build_work(entries, tls, *, base, unit_resolver, refs, expected, attacks, edits):
    if (len(refs) != len(expected) or len(attacks) != len(refs)
            or not 1 <= len(edits) <= 9 or len(dict(edits)) != len(edits)):
        raise ValueError('Invalid grouped edit dimensions')
    data = bytearray(WORK_SIZE)
    data[:HEADER] = unit_bindings.build_work(entries, tls, base=base, unit_resolver=unit_resolver,
                                            refs=refs, strict_selection=False)
    struct.pack_into('<I', data, HEADER, len(edits))
    struct.pack_into(f'<{len(refs)}Q', data, EXPECTED, *expected)
    struct.pack_into(f'<{len(refs)}Q', data, ATTACK, *attacks)
    for j, (key, value) in enumerate(edits):
        bits = bits_for(key, value)
        if key in STATS:
            block = unit_stats.build_work(entries, tls, STATS[key], value, expected[0])
            kind = 1
        else:
            block = unit_field.build_work(entries, tls, ((*WEAPONS[key], bits),), 1,
                                          expected[0], refs[0].rawcode)
            kind = 2
        struct.pack_into('<I', data, KINDS + 4*j, kind)
        start = COLUMNS + j * unit_field.WORK_SIZE
        data[start:start+len(block)] = block
    validate_work(data)
    return bytes(data)


def validate_work(data):
    if len(data) != WORK_SIZE:
        raise ValueError('Invalid grouped edit size')
    unit_bindings.validate_work(data[:HEADER])
    n, strict = struct.unpack_from('<II', data, 496)
    m, error, completed, changed = struct.unpack_from('<4I', data, HEADER)
    expected = struct.unpack_from('<24Q', data, EXPECTED)
    attacks = struct.unpack_from('<24Q', data, ATTACK)
    if (strict or not 1 <= m <= 9 or error or completed or changed or not all(expected[:n])
            or len(set(expected[:n])) != n or any(expected[n:]) or any(attacks[n:])
            or any(data[KINDS+4*m:COLUMNS]) or any(data[COLUMNS+m*unit_field.WORK_SIZE:])):
        raise ValueError('Invalid grouped edit header')
    tls = set()
    seen = set()
    for j in range(m):
        kind, = struct.unpack_from('<I', data, KINDS + 4*j)
        start = COLUMNS + j * unit_field.WORK_SIZE
        block = data[start:start+unit_field.WORK_SIZE]
        if kind == 1:
            unit_stats.validate_work(block[:unit_stats.WORK_SIZE])
            tls.add(struct.unpack_from('<Q', block, 536)[0])
            action, bits = struct.unpack_from('<II', block, 544)
            target, = struct.unpack_from('<Q', block, 568)
            key = next((k for k, v in STATS.items() if v == action), None)
            if any(block[unit_stats.WORK_SIZE:]):
                raise ValueError('Unexpected unit stats data')
        elif kind == 2:
            unit_field.validate_work(block)
            tls.add(struct.unpack_from('<Q', block, 576)[0])
            target, raw, action, count = struct.unpack_from('<Q3I', block, 584)
            if (raw != struct.unpack_from('<I', data, 528)[0] or action != 1 or count != 1
                    or any(block[unit_field.RANGE_BINDING:])):
                raise ValueError('Invalid grouped weapon edit')
            *spec, bits = struct.unpack_from('<4I', block, unit_field.FIELDS)
            key = next((k for k, v in WEAPONS.items() if v == tuple(spec)), None)
        else:
            raise ValueError('Invalid grouped edit type')
        if not key or key in seen or target != expected[0]:
            raise ValueError('Invalid grouped edit target')
        value = unit_field.decoded_value(2 if key == 'armor' or key in WEAPONS and WEAPONS[key][1] == 2 else 1, bits)
        bits_for(key, value)
        seen.add(key)
    if (len(tls) != 1 or (any(attacks) and 'attack2_range' not in seen)
            or any(attacks) and any(not 0x10000 <= a < 0x800000000000 or a % 8 for a in attacks[:n])):
        raise ValueError('Invalid grouped edit context')


def decode_work(data, count, *, refs, expected, edits):
    if len(data) != WORK_SIZE:
        raise ValueError('Incomplete grouped edit')
    bindings = unit_bindings.decode_work(data[:HEADER], count, expected_sources=refs)
    m, error, completed, changed = struct.unpack_from('<4I', data, HEADER)
    total = len(edits) * len(refs)
    if (m != len(edits) or completed > total or error not in (0, 6, 7, 9)
            or (not error and completed != total) or tuple(n.value for n, _ in bindings) != expected
            or struct.unpack_from(f'<{len(refs)}Q', data, EXPECTED) != expected
            or any(data[RESULTS+completed*16:])):
        raise ValueError('Inconsistent grouped edit response')
    rows = []
    actual_changes = 0
    for i in range(completed):
        key, value = edits[i % m]
        before, after, code, status = struct.unpack_from('<4I', data, RESULTS+16*i)
        if status != (2 if code else 1) or not code and after != bits_for(key, value):
            raise ValueError('Grouped edit readback mismatch')
        actual_changes += int(not code and before != after)
        rows.append(dict(unit=expected[i//m], key=key, before=before, after=after, error=code))
    if actual_changes != changed:
        raise ValueError('Grouped edit count mismatch')
    return dict(rows=rows, completed=completed, changed=changed, error=error, count=len(refs))


def failure_status(data):
    if len(data) == WORK_SIZE and not any(data[HEADER+8:HEADER+16]):
        return unit_bindings.failure_status(data[:HEADER])
    return None
