"""Grouped item-style auras and combat passives, bound to this selection."""
import struct
from war3_protocols import ability, unit_bindings

AURA_LEVELS = {'AHab': 3, 'AHad': 3, 'AOr2': 4, 'AUau': 3, 'AUav': 3,
               'AEar': 3, 'AEah': 3, 'Aabr': 1, 'ACac': 1}
SELF_BUFFS = {'AHab': 'BHab', 'AHad': 'BHad', 'AOr2': 'BOae', 'AUau': 'BUau',
              'AUav': 'BUav', 'AEar': 'BEar', 'AEah': 'BEah', 'Aabr': 'Babr', 'ACac': 'BOac'}
PASSIVE_LEVELS = {'AHbh': 3, 'AOcr': 3, 'Acdb': 4, 'ACce': 1, 'ACes': 1, 'ACrn': 1, 'ACpv': 1}
LIMITS = {int.from_bytes(k.encode(), 'big'): (v, int.from_bytes(SELF_BUFFS.get(k,'').encode(),'big'))
          for k,v in (AURA_LEVELS | PASSIVE_LEVELS).items()}
MAX_PAIRS = 54
SPEC = 1304
ROWS = SPEC + 9 * 16
ROW = struct.Struct('<5Q2i4I')
SCRATCH = ROWS + MAX_PAIRS * ROW.size
JOURNAL_OFFSET = SCRATCH + ability.JOURNAL_OFFSET
WORK_SIZE = SCRATCH + ability.WORK_SIZE
ABI = struct.pack('<3I', 0x242680A5, 216, WORK_SIZE)
SIGNATURES = unit_bindings.SIGNATURES + ability.SIGNATURES + ability.AURA_SIGNATURES


def build_work(entries, tls, *, base, unit_resolver, refs, skills, remove, ownership):
    if (type(remove) is not bool or not 1 <= len(skills) <= 9
            or len(ownership) != len(refs)*len(skills) or len(ownership) > MAX_PAIRS):
        raise ValueError('Invalid hidden skill group')
    data = bytearray(WORK_SIZE)
    data[:1280] = unit_bindings.build_work(entries,tls,base=base,unit_resolver=unit_resolver,refs=refs)
    struct.pack_into('<2I',data,1280,len(skills),remove)
    for j,(code,rank) in enumerate(skills):
        if code not in LIMITS or type(rank) is not int:
            raise ValueError('Invalid hidden skill')
        struct.pack_into('<3I',data,SPEC+16*j,code,rank,LIMITS[code][1])
    for i,(handle,buff) in enumerate(ownership):
        struct.pack_into('<2Q',data,ROWS+ROW.size*i,handle,buff)
    data[SCRATCH:] = ability.build_work(entries,tls,skills[0][0])
    for i,(name,signature) in enumerate(ability.AURA_SIGNATURES):
        entry = entries.get(name)
        if not entry or (entry.name,entry.signature)!=(name,signature):
            raise ValueError('Missing hidden skill handler: '+name)
        struct.pack_into('<Q',data,SCRATCH+ability.AURA_OFFSET+8*i,entry.handler)
    validate_work(data)
    return bytes(data)


def validate_work(data):
    if len(data)!=WORK_SIZE:
        raise ValueError('Invalid hidden skill size')
    unit_bindings.validate_work(data[:1280])
    n,strict=struct.unpack_from('<2I',data,496)
    m,remove=struct.unpack_from('<2I',data,1280)
    if (not strict or not 1<=m<=9 or n*m>MAX_PAIRS or remove>1 or any(data[1288:SPEC])
            or any(data[SPEC+16*m:ROWS]) or any(data[ROWS+ROW.size*n*m:SCRATCH])):
        raise ValueError('Invalid hidden skill dimensions')
    seen=set()
    for j in range(m):
        code,rank,buff,reserved=struct.unpack_from('<4I',data,SPEC+16*j)
        if (code in seen or code not in LIMITS or reserved or buff!=LIMITS[code][1]
                or (rank!=0 if remove else not 1<=rank<=LIMITS[code][0])):
            raise ValueError('Invalid hidden skill specification')
        seen.add(code)
        for i in range(n):
            expected,prior,*outputs=ROW.unpack_from(data,ROWS+(j*n+i)*ROW.size)
            if any(outputs) or (prior and (not expected or not buff)):
                raise ValueError('Invalid hidden skill owner')
    scratch=bytearray(data[SCRATCH:])
    ptrs=struct.unpack_from('<4Q',scratch,ability.AURA_OFFSET)
    if (len(set(ptrs))!=4 or not all(0x10000<=p<0x800000000000 for p in ptrs)
            or any(scratch[524:544]) or any(scratch[832:840])
            or any(scratch[ability.AURA_OFFSET+32:ability.JOURNAL_OFFSET])):
        raise ValueError('Invalid hidden skill template')
    scratch[ability.AURA_OFFSET:ability.AURA_OFFSET+32]=bytes(32)
    ability.validate_work(scratch)


def decode_work(data,count,*,refs,skills,remove,ownership):
    if len(data)!=WORK_SIZE:
        raise ValueError('Incomplete hidden skill response')
    binding=unit_bindings.decode_work(data[:1280],count,expected_sources=refs)
    m,mode,changed,error,completed,reserved=struct.unpack_from('<6I',data,1280)
    if (count!=len(refs) or m!=len(skills) or mode!=remove or reserved or completed>m*count
            or (not error and completed!=m*count)):
        raise ValueError('Incomplete hidden skill group')
    rows=[]
    for k in range(completed):
        j,i=divmod(k,count)
        code,rank=skills[j]
        if struct.unpack_from('<4I',data,SPEC+16*j)!=(code,rank,LIMITS[code][1],0):
            raise ValueError('Hidden skill changed during callback')
        expected,prior,before,after,buff,level,actual,activation,status,reason,added=ROW.unpack_from(data,ROWS+k*ROW.size)
        if ((expected,prior)!=ownership[k] or status not in (1,2,3,4) or bool(reason)!=(status==4)
                or (buff and (not LIMITS[code][1] or remove))):
            raise ValueError('Invalid hidden skill receipt')
        if status==1:
            if remove:
                valid=expected and before==expected and not after and not actual
            else:
                valid=(after and actual==rank and activation&64 and
                       (before==expected==after if before else not level and added==1))
            if not valid:
                raise ValueError('Hidden skill change not verified')
        if status==3 and (remove or not before or expected!=before or before!=after or level!=rank or actual!=rank):
            raise ValueError('Invalid unchanged skill receipt')
        rows.append(dict(index=i,code=code,rank=rank,before=before,after=after,buff=buff,
                         status=status,error=reason,activation=activation,level=actual))
    if sum(row['status']==1 for row in rows)!=changed:
        raise ValueError('Hidden skill change count mismatch')
    return dict(rows=rows,changed=changed,count=count,completed=completed,error=error,
                handles=tuple(handle.value for handle,_ in binding))
