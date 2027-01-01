"""Bound standard effects. Point, held and toggle effects remain independent."""
import struct
from war3_protocols import effect, unit_bindings

BUFFS = ('Aams','Ainf','Ablo','Auhf','Afzy','Alsh','Arej','Aivs','ACfa','Aroa','Absk')
DEBUFFS = ('Acrs','Aply','Aslo','Acri','Afae','ANso','AEer','ANdo')
MODES = {int.from_bytes(code.encode(),'big'): (2 if code in ('Aroa','Absk') else 1)
         for code in BUFFS+DEBUFFS}
MAX_PAIRS = 48
START = 1296
WORK_SIZE = START + 11*effect.WORK_SIZE
ABI = struct.pack('<3I',0x242680A6,216,WORK_SIZE)
SIGNATURES = unit_bindings.SIGNATURES + effect.SIGNATURES


def build_work(entries,tls,*,base,unit_resolver,refs,skills):
    if not 1<=len(skills)<=11 or len(refs)*len(skills)>MAX_PAIRS:
        raise ValueError('Invalid effect group')
    data = bytearray(unit_bindings.build_work(entries,tls,base=base,unit_resolver=unit_resolver,refs=refs))
    data.extend(struct.pack('<4I',len(skills),0,0,0))
    for code in skills:
        if code not in MODES:
            raise ValueError('Unknown standard effect')
        data.extend(effect.build_work(entries,tls,code,MODES[code],0,1,resolver=base))
    data.extend(bytes(WORK_SIZE-len(data)))
    validate_work(data)
    return bytes(data)


def validate_work(data):
    if len(data)!=WORK_SIZE:
        raise ValueError('Invalid effect group size')
    unit_bindings.validate_work(data[:1280])
    base,=struct.unpack_from('<Q',data,480)
    n,strict=struct.unpack_from('<2I',data,496)
    m,=struct.unpack_from('<I',data,1280)
    end=START+m*effect.WORK_SIZE
    if not strict or not 1<=m<=11 or n*m>MAX_PAIRS or any(data[1284:START]) or any(data[end:]):
        raise ValueError('Invalid effect group header')
    seen=set()
    for pos in range(START,end,effect.WORK_SIZE):
        block=data[pos:pos+effect.WORK_SIZE]
        effect.validate_work(block)
        code,mode,x,y=struct.unpack_from('<4I',block,560)
        if (code in seen or MODES.get(code)!=mode or x or y!=1 or any(block[592:])
                or struct.unpack_from('<Q',block,488)[0]!=base or block[:560]!=data[START:START+560]):
            raise ValueError('Invalid standard effect request')
        seen.add(code)


def decode_work(data,count,*,refs,skills):
    if len(data)!=WORK_SIZE:
        raise ValueError('Incomplete effect group')
    unit_bindings.decode_work(data[:1280],count,expected_sources=refs)
    m,error,completed,changed=struct.unpack_from('<4I',data,1280)
    if (m!=len(skills) or count!=len(refs) or completed>m or
            (not error and (completed!=m or changed!=m*count))):
        raise ValueError('Inconsistent effect group')
    rows=[]
    for j in range(completed):
        pos=START+j*effect.WORK_SIZE
        result=effect.decode_work(data[pos:pos+effect.WORK_SIZE],count)
        if (data[pos:pos+480]!=data[:480] or result['rawcode']!=skills[j]
                or result['action']!=MODES[skills[j]]):
            raise ValueError('Standard effect selection changed')
        rows.append(result)
    reason=struct.unpack_from('<I',data,START+completed*effect.WORK_SIZE+580)[0] if error and completed<m else 0
    return dict(rows=rows,error=error,reason=reason,completed=completed,changed=changed,count=count)
