"""Current-engine ability batch ABI: query/add/remove/level and reversible diagnostic."""
import struct
from war3_protocols.selection import build_work as selection_work,validate_work as selection_validate,decode_work as selection_result
from war3_native_journal import WORK_SIZE as JOURNAL_SIZE,build_work as journal_work,validate_work as validate_journal
AURA_OFFSET=1440
JOURNAL_OFFSET=AURA_OFFSET+64
WORK_SIZE=JOURNAL_OFFSET+JOURNAL_SIZE
ABI=struct.pack('<3I',0x24268089,216,WORK_SIZE)
SIGNATURES=(('UnitAddAbility','(Hunit;I)B'),('UnitRemoveAbility','(Hunit;I)B'),
 ('SetUnitAbilityLevel','(Hunit;II)I'),('GetUnitAbilityLevel','(Hunit;I)I'),
 ('BlzGetUnitAbility','(Hunit;I)Hability;'),('BlzGetAbilityId','(Hability;)I'),
 ('BlzGetUnitAbilityByIndex','(Hunit;I)Hability;'))
AURA_SIGNATURES=(('BlzGetAbilityBooleanField','(Hability;Habilitybooleanfield;)B'),
                 ('BlzSetAbilityBooleanField','(Hability;Habilitybooleanfield;B)B'),
                 ('BlzUnitDisableAbility','(Hunit;IBB)V'),('BlzUnitHideAbility','(Hunit;IB)V'))

def build_work(entries,tls,rawcode,action=0,level=0,target_unit=0,*,aura=None):
    pointers=[]
    for name,sig in SIGNATURES + (AURA_SIGNATURES if aura is not None else ()):
        entry=entries.get(name)
        if entry is None or entry.name!=name or entry.signature!=sig:raise ValueError('Ability signature differs: '+name)
        pointers.append(entry.handler)
    if isinstance(target_unit,bool) or not isinstance(target_unit,int) or not 0<=target_unit<=0xffffffffffffffff:
        raise ValueError('Invalid ability target')
    extra = bytes(64)
    if aura is not None:
        if len(aura) != 4 or any(type(v) is not int or v < 0 for v in aura):
            raise ValueError('Invalid aura binding')
        extra = struct.pack('<5Q2I2Q', *pointers[7:], *aura, 0)
    payload=(selection_work(entries)+struct.pack('<5Q6I',*pointers[:4],tls,rawcode,action,level,0,0,0)
             +bytes(288)+struct.pack('<4Q',target_unit,*pointers[4:7])+bytes(576)+extra+journal_work())
    validate_work(payload);return payload

def validate_work(payload):
    if len(payload)!=WORK_SIZE:raise ValueError(f'Ability work must contain {WORK_SIZE} bytes')
    selection_validate(payload[:480])
    validate_journal(payload[JOURNAL_OFFSET:])
    values=struct.unpack_from('<5Q6I',payload,480);ptrs=values[:4];tls=values[4]
    rawcode,action,level,changed,error,completed=values[5:]
    ptrs=ptrs+struct.unpack_from('<3Q',payload,840)
    if (any(not 0x10000<=p<0x800000000000 for p in ptrs) or len(set(ptrs))!=7
        or not 0x10000<=tls<0x800000000000 or tls%8 or not rawcode or action not in range(6)
        or not 0<=level<=100000 or (action in (3,4) and not level) or (action in (0,2,5) and level)
        or changed or error or completed or any(payload[544:832]) or any(payload[864:AURA_OFFSET])):raise ValueError('Invalid ability batch arguments')
    *handlers, expected = struct.unpack_from('<5Q', payload, AURA_OFFSET)
    unit_id, buff, prior_buff, observed = struct.unpack_from('<2I2Q', payload, AURA_OFFSET+40)
    if any(handlers) or expected or unit_id or buff or prior_buff or observed:
        if (any(not 0x10000 <= p < 0x800000000000 for p in handlers) or len(set(handlers)) != 4
                or not unit_id or buff==rawcode or observed or (prior_buff and (not expected or not buff))
                or not struct.unpack_from('<Q',payload,832)[0] or action not in (1,2)
                or (action == 1 and not 1 <= level <= 4) or (action == 2 and not expected)):
            raise ValueError('Invalid bound aura operation')

def decode_work(payload,count):
    if len(payload)!=WORK_SIZE:raise ValueError('Truncated ability work')
    selection=selection_result(payload[:480],count)
    rawcode,action,level,changed,error,completed=struct.unpack_from('<6I',payload,520)
    rows=[];valid=not error and completed==count and count>0
    target_unit=struct.unpack_from('<Q',payload,832)[0]
    aura, _, _, _, expected = struct.unpack_from('<5Q',payload,AURA_OFFSET)
    if target_unit and sum(row['handle']==target_unit for row in selection['rows'])!=1:valid=False
    for i,row in enumerate(selection['rows']):
        before,after=struct.unpack_from('<2i',payload,544+8*i)
        intermediate=struct.unpack_from('<i',payload,736+4*i)[0]
        before_handle,after_handle,add_return,activation=struct.unpack_from('<2Q2I',payload,864+24*i)
        ok=before>=0 and after>=0
        if target_unit and row['handle']!=target_unit:ok &= after==before and intermediate==before
        elif action==0:ok &= after==before
        elif action==1:ok &= after==(level or before or 1) and (bool(after_handle) or before>0)
        elif action==2:ok &= after==0 and not after_handle
        elif action==3:ok &= (bool(before_handle) or before>0) and after==level and after_handle==before_handle
        elif action==4:ok &= after==before and after_handle==before_handle and (before>0 or intermediate==level)
        elif action==5:ok &= after>0 and bool(after_handle)
        else:ok=False
        if aura and row['handle']==target_unit:
            ok &= before_handle == expected
            if action == 1:
                ok &= (bool(activation & 64) and bool(after_handle) and
                       (after_handle == expected if expected else bool(add_return) and before == 0))
        valid &= ok;rows.append(dict(row,before=before,after=after,intermediate=intermediate,
            before_handle=before_handle,after_handle=after_handle,add_return=add_return,
            activation=activation))
    if changed>count:valid=False
    if not valid:raise ValueError(f'Ability batch incomplete: error={error}, completed={completed}/{count}, changed={changed}')
    result = dict(rows=rows,rawcode=rawcode,action=action,changed=changed,count=count,target_unit=target_unit)
    if aura:
        result['self_buff'] = struct.unpack_from('<Q', payload, AURA_OFFSET+56)[0]
    return result
