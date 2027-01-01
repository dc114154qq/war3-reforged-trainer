"""Bind selected identities and read extension, ability or stat blocks in one frame."""
import struct

from war3_protocols import unit_bindings, ability_field, extension, stat_details

BAG, SKILL, STATS = 1, 2, 3
START = unit_bindings.WORK_SIZE + 16
WORK_SIZE = START + 4 * ability_field.WORK_SIZE
ABI = struct.pack('<3I', 0x242680A7, 216, WORK_SIZE)
MODULES = {BAG: extension, SKILL: ability_field, STATS: stat_details}


def build_work(entries,tls,*,refs,base,resolver,mode,codes=(),target=0,rawcode=0,level=0,groups=()):
    data = bytearray(unit_bindings.build_work(entries,tls,base=base,unit_resolver=resolver,
                                             refs=refs,strict_selection=mode==BAG))
    data.extend(struct.pack('<4I',mode,len(groups) if mode==SKILL else 1,0,0))
    if mode == BAG:
        data.extend(extension.build_work(entries,tls,codes,target_unit=target,resolver=base))
    elif mode == SKILL:
        for fields in groups:
            data.extend(ability_field.build_work(entries,tls,rawcode,level,0,fields))
    elif mode == STATS:
        data.extend(stat_details.build_work(entries,tls,target_full_handle=refs[0].handle.value,resolver_base=base))
    data.extend(bytes(WORK_SIZE-len(data)))
    validate_work(data)
    return bytes(data)


def validate_work(data):
    if len(data)!=WORK_SIZE:
        raise ValueError('Invalid inspection size')
    unit_bindings.validate_work(data[:1280])
    n,strict=struct.unpack_from('<II',data,496)
    mode,blocks,error,completed=struct.unpack_from('<4I',data,1280)
    if (mode not in MODULES or strict!=(mode==BAG) or error or completed
            or mode!=BAG and n!=1 or not 1<=blocks<=4 or mode!=SKILL and blocks!=1):
        raise ValueError('Invalid inspection mode')
    size=MODULES[mode].WORK_SIZE
    if any(data[START+blocks*size:]):
        raise ValueError('Unexpected inspection output')
    base,=struct.unpack_from('<Q',data,480)
    for i in range(blocks):
        block=data[START+i*size:START+(i+1)*size]
        MODULES[mode].validate_work(block)
        if mode==BAG:
            valid=not any(block[672:692]) and struct.unpack_from('<Q',block,648)[0]==base
        elif mode==STATS:
            valid=not any(block[576:616]) and struct.unpack_from('<2Q',block,1016)==(
                struct.unpack_from('<Q',data,512)[0],base)
        else:
            valid=(block[:620]==data[START:START+620] and not any(block[616:620])
                   and not any(block[640:648]) and not any(block[ability_field.HANDLES_OFFSET:]))
        if not valid:
            raise ValueError('Inspection is read-only')


def decode_work(data,count,*,refs,mode,codes=(),target=0,rawcode=0,level=0,groups=()):
    if len(data)!=WORK_SIZE:
        raise ValueError('Incomplete inspection')
    bindings=unit_bindings.decode_work(data[:1280],count,expected_sources=refs)
    blocks=len(groups) if mode==SKILL else 1
    if struct.unpack_from('<4I',data,1280)!=(mode,blocks,0,blocks):
        raise ValueError('Inspection identity or fields changed')
    size=MODULES[mode].WORK_SIZE
    results=[]
    native=bindings[0][0].value
    for i in range(blocks):
        block=data[START+i*size:START+(i+1)*size]
        result=MODULES[mode].decode_work(block,count)
        if block[:480]!=data[:480] or result['action'] or result['changed']:
            raise ValueError('Inconsistent inspection selection')
        if mode==BAG:
            expected=target or result['selection']['rows'][0]['handle']
            if result['target_unit']!=expected or tuple(result['abilities'])!=codes:
                raise ValueError('Extension target or probes changed')
        elif result['target_unit']!=native:
            raise ValueError('Inspection target changed')
        elif mode==SKILL:
            row,=(row for row in result['rows'] if row['handle']==native)
            if (result['rawcode']!=rawcode or result['level']!=level or row['status']!=1
                    or row['rawcode']!=refs[0].rawcode or not row['ability_handle']
                    or tuple((v['field_id'],v['kind'],v['scope'],v['target']) for v in row['values'])!=groups[i]):
                raise ValueError('Ability field identity mismatch')
        results.append(result)
    return dict(bindings=bindings,results=results,count=count,changed=0,completed=blocks)


def failure_status(data):
    if len(data)!=WORK_SIZE:
        return None
    failure=unit_bindings.failure_status(data[:1280])
    if failure:
        return failure
    error,completed=struct.unpack_from('<2I',data,1288)
    count,failed,destroyed=struct.unpack_from('<3I',data,80)
    clean=bool(error and not failed and destroyed==1 and 0<count<=24)
    return dict(error=error,completed=completed,changed=0,cleanup=int(not clean),
                session_continuable=clean,read_only_rejection=True)
