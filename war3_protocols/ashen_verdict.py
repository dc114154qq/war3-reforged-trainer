"""Campaign effects and game-time damage pulses on a single timed caster."""
import math
import struct

SIGNATURES = (
    ('GetLocalPlayer', '()Hplayer;'),
    ('CreateUnit', '(Hplayer;IRRR)Hunit;'),
    ('RemoveUnit', '(Hunit;)V'),
    ('GetUnitTypeId', '(Hunit;)I'),
    ('GetOwningPlayer', '(Hunit;)Hplayer;'),
    ('SetUnitVertexColor', '(Hunit;IIII)V'),
    ('SetUnitPathing', '(Hunit;B)V'),
    ('SetUnitUseFood', '(Hunit;B)V'),
    ('SetUnitInvulnerable', '(Hunit;B)V'),
    ('SetUnitExploded', '(Hunit;B)V'),
    ('SetUnitX', '(Hunit;R)V'),
    ('SetUnitY', '(Hunit;R)V'),
    ('GetUnitX', '(Hunit;)R'),
    ('GetUnitY', '(Hunit;)R'),
    ('UnitApplyTimedLife', '(Hunit;IR)V'),
    ('UnitAddAbility', '(Hunit;I)B'),
    ('GetUnitAbilityLevel', '(Hunit;I)I'),
    ('BlzGetUnitAbility', '(Hunit;I)Hability;'),
    ('BlzGetAbilityId', '(Hability;)I'),
    ('BlzSetAbilityRealLevelField', '(Hability;Habilityreallevelfield;IR)B'),
    ('BlzGetAbilityRealLevelField', '(Hability;Habilityreallevelfield;I)R'),
    ('BlzSetAbilityIntegerLevelField', '(Hability;Habilityintegerlevelfield;II)B'),
    ('BlzGetAbilityIntegerLevelField', '(Hability;Habilityintegerlevelfield;I)I'),
    ('BlzStartUnitAbilityCooldown', '(Hunit;IR)V'),
    ('BlzGetUnitAbilityCooldownRemaining', '(Hunit;I)R'),
    ('StringLength', '(S)I'),
    ('AddSpecialEffect', '(SRR)Heffect;'),
    ('DestroyEffect', '(Heffect;)V'),
    ('CreateGroup', '()Hgroup;'),
    ('GroupEnumUnitsInRange', '(Hgroup;RRRHboolexpr;)V'),
    ('FirstOfGroup', '(Hgroup;)Hunit;'),
    ('GroupRemoveUnit', '(Hgroup;Hunit;)B'),
    ('DestroyGroup', '(Hgroup;)V'),
    ('IsUnitEnemy', '(Hunit;Hplayer;)B'),
    ('GetWidgetLife', '(Hwidget;)R'),
    ('IsUnitHidden', '(Hunit;)B'),
    ('IsUnitType', '(Hunit;Hunittype;)B'),
    ('BlzIsUnitInvulnerable', '(Hunit;)B'),
    ('UnitDamageTarget', '(Hunit;Hwidget;RBBHattacktype;Hdamagetype;Hweapontype;)B'),
    ('SetUnitAcquireRange', '(Hunit;R)V'),
)
WORK_SIZE = 456
ABI = struct.pack('<3I', 0x2426808E, 216, WORK_SIZE)
DAMAGE = 99999.0
DURATION = 16.0


def build_work(entries, tls, x, y, radius, *, resolver, state=None):
    pointers = []
    for name, signature in SIGNATURES:
        entry = entries.get(name)
        if entry is None or (entry.name, entry.signature) != (name, signature):
            raise ValueError('Ashen Verdict native signature differs: ' + name)
        pointers.append(entry.handler)
    acquire_range = pointers.pop()
    data = bytearray(struct.pack('<40Q3f76x2Q32x', *pointers, tls, x, y, radius, resolver, acquire_range))
    if state is not None:
        struct.pack_into('<2Q', data, 344, state['caster'], state['skill'])
        struct.pack_into('<2QI', data, 424, state['unit_full'], state['unit_address'], state['pulse'])
    validate_work(data)
    return bytes(data)


def validate_work(data):
    if len(data) != WORK_SIZE:
        raise ValueError('Invalid Ashen Verdict payload size')
    *handlers, tls, x, y, radius = struct.unpack_from('<40Q3f', data)
    resolver, acquire_range, full, address, previous = struct.unpack_from('<4QI', data, 408)
    handlers.extend((resolver, acquire_range))
    caster, skill = struct.unpack_from('<2Q', data, 344)
    if previous:
        if not (previous <= 65 and caster and skill and full and 0x10000 <= address < 0x800000000000 and address % 8 == 0):
            raise ValueError('Invalid Ashen Verdict continuation')
    elif caster or skill or full or address:
        raise ValueError('Unexpected Ashen Verdict caster')
    if (len(set(handlers)) != len(handlers) or tls % 8 or
            any(not 0x10000 <= p < 0x800000000000 for p in (*handlers, tls)) or
            not all(math.isfinite(n) and abs(n) <= 100000 for n in (x, y, radius)) or
            radius < 1 or any(data[332:344]) or any(data[360:408]) or any(data[444:])):
        raise ValueError('Invalid Ashen Verdict request')


def decode_work(data, result):
    if len(data) != WORK_SIZE:
        raise ValueError('Truncated Ashen Verdict response')
    (x, y, radius, error, completed, fired, caster, skill, actual_x, actual_y, damage,
     area, duration, timed, pulse, targets, hits, origin, accepted, defeated) = struct.unpack_from('<3f3I2Q5f7I', data, 320)
    full, address, previous, finished, interval, remaining = struct.unpack_from('<2Q2I2f', data, 424)
    if error or result != 1 or completed != 1:
        raise ValueError(f'Ashen Verdict verification failed: {error}, pulse={pulse}')
    if previous and finished == 1 and not fired and not targets:
        return dict(finished=True, fired=False)
    if (finished or not caster or not skill or not full or not address or
            not 0.25 <= interval <= DURATION or not 0 < remaining <= DURATION+0.01 or
            not 1 <= pulse <= 65 or pulse < previous or fired != int(pulse > previous) or
            (damage, area, duration) != (DAMAGE, radius, DURATION) or timed != 1 or
            not all(math.isfinite(v) for v in (actual_x, actual_y)) or
            (not previous and math.hypot(actual_x-x, actual_y-y) > 2) or origin != fired or hits > targets or
            (not fired and targets) or
            accepted > targets or defeated > targets or (targets and not hits)):
        raise ValueError(f'Ashen Verdict pulse verification failed: {pulse}')
    return dict(caster=caster, skill=skill, point=(x, y), caster_point=(actual_x, actual_y), damage=damage, radius=area,
                duration=duration, pulse=pulse, timed=timed, targets=targets, hits=hits, fired=bool(fired),
                unit_full=full, unit_address=address, interval=interval, remaining=remaining, finished=False,
                accepted=accepted, defeated=defeated)

