"""Building-bound production templates, with the current unit-field and selection ABIs."""
from dataclasses import dataclass
import struct

import war3_protocols.selection as selection
import war3_protocols.unit_field as fields
from war3_unit_fields import UNIT_FIELDS

BIND, SCAN, UPGRADE, APPLY = range(1, 5)
CODES = frozenset('udty uarm uhpr umpr udfc umvc uhpc umpc uacq ua1d ua1b ua1s utc1 ua1t ucs1 ua1p ua1g ubs1 udp1 ua1c udl1 uhd1 uqd1 usp1 usr1'.split())
KINDS = {'boolean': 0, 'integer': 1, 'real': 2}
ALLOWED = {(int.from_bytes(code.encode(), 'big'), KINDS[kind], slot)
           for code, _, kind, weapon, *_ in UNIT_FIELDS if code in CODES and kind in KINDS
           for slot in ((1, 2) if weapon else (0,))}
EXTRA = (
    ('GetOwningPlayer', '(Hunit;)Hplayer;'),
    ('GroupEnumUnitsOfPlayer', '(Hgroup;Hplayer;Hboolexpr;)V'),
    ('GetUnitX', '(Hunit;)R'), ('GetUnitY', '(Hunit;)R'),
    ('IsUnitType', '(Hunit;Hunittype;)B'), ('GetWidgetLife', '(Hwidget;)R'),
    ('UnitAddAbility', '(Hunit;I)B'), ('GetUnitAbilityLevel', '(Hunit;I)I'),
    ('SetUnitAbilityLevel', '(Hunit;II)I'), ('BlzSetUnitAttackCooldown', '(Hunit;RI)V'),
)
SIGNATURES = selection.SIGNATURES + fields.SIGNATURES + EXTRA
META = fields.WORK_SIZE + 88
ROWS = META + 72
WORK_SIZE = ROWS + 512 * 40
ABI = struct.pack('<3I', 0x24268122, 216, WORK_SIZE)


@dataclass(frozen=True)
class Unit:
    native: int
    full: int
    address: int
    owner: int
    code: int
    nearby: int = 0

    def identity(self):
        return self.native, self.full, self.address, self.owner


def read_unit(data, index):
    row = Unit(*struct.unpack_from('<4Q2I', data, ROWS + index * 40))
    if not (all(row.identity()) and row.code and row.nearby in (0, 1)
            and 0x10000 <= row.address < 0x800000000000 and not row.address % 8):
        raise ValueError('Invalid production unit identity')
    return row


def build_work(entries, tls, resolver, *, action, code=0, structure=False, building=None,
               radius=0, targets=(), values=(), skill=0, level=0):
    if len(values) > fields.MAX_FIELDS or len(targets) > selection.MAX_SELECTED:
        raise ValueError('Production template batch overflow')
    data = bytearray(WORK_SIZE)
    data[:480] = selection.build_work(entries)
    for offset, group in ((480, fields.SIGNATURES), (fields.WORK_SIZE, EXTRA)):
        for name, signature in group:
            entry = entries[name]
            if (entry.name, entry.signature) != (name, signature):
                raise ValueError('Production native signature mismatch: ' + name)
            struct.pack_into('<Q', data, offset, entry.handler)
            offset += 8
    struct.pack_into('<Q', data, 576, tls)
    struct.pack_into('<3I', data, 592, code, 0, len(values))
    for i, value in enumerate(values):
        struct.pack_into('<4I', data, fields.FIELDS + 16*i, *fields.descriptor(value))
    struct.pack_into('<Q', data, META-8, resolver)
    if building:
        struct.pack_into('<4Q', data, META, building.native, building.owner, building.full, building.address)
    struct.pack_into('<5I', data, META+32, action, building.code if building else 0, skill, level, len(targets))
    struct.pack_into('<fI', data, META+64, radius, structure)
    for i, unit in enumerate(targets):
        struct.pack_into('<4Q2I', data, ROWS+40*i, *unit.identity(), unit.code, 0)
    validate_work(data)
    return bytes(data)


def validate_work(data):
    if len(data) != WORK_SIZE:
        raise ValueError('Invalid production work size')
    selection.validate_work(data[:480])
    pointers = struct.unpack_from('<13Q', data, 480) + struct.unpack_from('<11Q', data, fields.WORK_SIZE)
    if any(not 0x10000 <= p < 0x800000000000 for p in pointers) or pointers[12] % 8:
        raise ValueError('Invalid production handlers')
    code, reserved, count = struct.unpack_from('<3I', data, 592)
    building = struct.unpack_from('<4Q', data, META)
    action, source, skill, level, n, error, skipped, changed, radius, structure = struct.unpack_from('<8IfI', data, META+32)
    if (action not in (BIND, SCAN, UPGRADE, APPLY) or structure > 1 or n > 24 or count > 32
            or reserved or error or skipped or changed or any(data[584:592]) or any(data[604:616])
            or any(data[fields.FIELDS+16*count:fields.WORK_SIZE]) or any(data[ROWS+n*40:])
            or bool(code) != (action != BIND) or bool(n) != (action in (UPGRADE, APPLY))
            or (action == APPLY and (n != 1 or not (count or skill)))
            or (action != APPLY and (count or skill)) or bool(skill) != bool(level) or level > 100000
            or (action == UPGRADE and not structure)):
        raise ValueError('Invalid production parameters')
    if action == SCAN:
        if not (all(building) and source and 64 <= radius <= 2000 and not structure):
            raise ValueError('Invalid production building')
    elif any(building) or source or radius:
        raise ValueError('Unexpected production building')
    for i in range(count):
        field = fields.descriptor(struct.unpack_from('<4I', data, fields.FIELDS+i*16))
        if field[:3] not in ALLOWED:
            raise ValueError('Unsupported production field')
    for i in range(n):
        if read_unit(data, i).code != code:
            raise ValueError('Production type mismatch')


def decode_work(data, success):
    if len(data) != WORK_SIZE:
        raise ValueError('Invalid production response size')
    n, error, skipped, changed = struct.unpack_from('<4I', data, META+48)
    if error or success != 1 or n > 512:
        raise ValueError(f'Production template failed: {error}')
    rows = tuple(read_unit(data, i) for i in range(n))
    if len({row.full for row in rows}) != n:
        raise ValueError('Duplicate production target')
    return dict(rows=rows, skipped=skipped, changed=changed)
