"""Identity-bound native unit fields and the shared weapon-range route."""
from dataclasses import replace
import math
from war3_adapter.session import selection_read_scope, session_scope
from war3_protocols.unit_field import SECONDARY_COOLDOWN, decoded_value, value_bits, has_range_adjuster
from war3_unit_fields import UNIT_FIELDS

KINDS={'boolean':0,'integer':1,'real':2}
CATEGORIES={'combat':'战斗','stats':'状态','art':'外观','move':'移动','text':'文本','path':'路径','sound':'音效','tech':'科技'}
RANGE_FIELDS=((int.from_bytes(b'ua1r','big'),2,1,0),(int.from_bytes(b'ua1r','big'),2,2,0))
ATTACK_TYPE_ID=int.from_bytes(b'ua1t','big')
ATTACK_TYPE_NOTE='攻击类型：0=法术，1=普通，2=穿刺，3=攻城，4=魔法，5=混乱，6=英雄；只修改对应武器，写后按游戏接口读回'
WEAPON_FIELDS={
    'attack1_acquire_range':(int.from_bytes(b'uacq','big'),2,0,0),
    'attack1_range':RANGE_FIELDS[0],'attack2_range':RANGE_FIELDS[1],
    'attack1_type':(ATTACK_TYPE_ID,1,1,0),'attack2_type':(ATTACK_TYPE_ID,1,2,0),
    'attack1_projectile_speed':(int.from_bytes(b'ua1z','big'),2,1,0),
    'attack2_projectile_speed':(int.from_bytes(b'ua1z','big'),2,2,0),
}
SECOND_ENABLED=(int.from_bytes(b'uaen','big'),0,2,0)
SECOND_RANGE=(int.from_bytes(b'ua2r','big'),2,2,0)
SECOND_COOLDOWN=(*SECONDARY_COOLDOWN,0)
COOLDOWN_NOTE='攻击 2 的基础冷却，单位为秒。数值越小，攻击越快。'
INACTIVE_COOLDOWN_NOTE='攻击 2 当前未启用。可修改基础冷却（秒），不会自动启用攻击 2。'
INACTIVE_RANGE_NOTE='攻击 2 当前未启用。修改射程后，需等游戏启用攻击 2 才会生效。'
RANGE_NOTE='写入后同时核对两把武器的射程'
SPEED_KEYS={'attack2_true_speed','attack2_speed_factor','attack2_effective_interval'}

def secondary_fields(host,candidate,attack,requested):
    from war3_contracts import UnitMemoryField
    keys={'attack2_range','attack2_type','attack2_projectile_speed','attack2_interval'} | SPEED_KEYS
    if requested is not None and not keys.intersection(requested):
        return []
    source,native=host._stat_target_24268(candidate)
    engine=host._engine_instance_24268()
    grouped = getattr(host, '_grouped_unit_row', None)
    specs = (SECOND_ENABLED, SECOND_COOLDOWN)
    if grouped:
        row = grouped(specs, native)
    else:
        row, = engine.unit_fields(specs, target_unit=native, rawcode=source.unit_type_id)['rows']
    values = row['fields']
    if ((row['unit'], row['rawcode']) != (native, source.unit_type_id)
            or len(values) != len(specs) or any(
                (value['field_id'], value['kind'], value['weapon']) != spec[:3]
                for spec, value in zip(specs, values))):
        raise RuntimeError('第二武器启用状态与读取目标不一致')
    identity=(native,source.unit_type_id)
    fields=[]
    enabled = values[0]['value']
    cooldown = values[1]['value']
    configured = math.isfinite(cooldown) and cooldown > 0
    if configured and (requested is None or 'attack2_interval' in requested):
        fields.append(UnitMemoryField('attack2_interval', '攻击2基础间隔/冷却', 'f32', cooldown, 0, '攻击',
            native_write=True, native_component_identity=identity,
            note=COOLDOWN_NOTE if enabled else INACTIVE_COOLDOWN_NOTE))
    if not enabled:
        if (configured and has_range_adjuster(host._game_session.profile)
                and (requested is None or 'attack2_range' in requested)):
            fields.append(UnitMemoryField('attack2_range','攻击2射程','f32',0,0,'攻击',note=INACTIVE_RANGE_NOTE))
        return fields
    for key,label,kind in [('attack2_range','攻击2射程','f32'),('attack2_type','攻击2种类','i32'),
                           ('attack2_projectile_speed','攻击2投射物速度','f32')]:
        if requested is None or key in requested:
            fields.append(UnitMemoryField(key,label,kind,0,0,'攻击'))
    if requested is not None and not SPEED_KEYS.intersection(requested):
        return fields
    try:
        speed=host.attack_speed_24268(candidate,attack,0.0,1)
    except (RuntimeError,ValueError,OSError):
        return fields
    if speed['weapon']!=1 or speed['rawcode']!=source.unit_type_id:
        raise RuntimeError('攻击2目标已变化，请重新读取')
    for key,label,attr in [('attack2_speed_factor','攻击2当前攻速倍率','speed_factor'),
                           ('attack2_effective_interval','攻击2当前引擎实际攻击间隔(秒)','after_effective_interval'),
                           ('attack2_true_speed','攻击2当前引擎实际攻速(次/秒)','after_true_aps')]:
        fields.append(UnitMemoryField(key,label,'f32',speed[attr],attack,'攻击',
            native_write=key=='attack2_true_speed',native_component_identity=identity))
    return fields

def write_secondary_cooldown(engine, native, rawcode, bits):
    target = decoded_value(2, bits)
    if not 0.001 <= target <= 1000:
        raise ValueError('攻击 2 基础冷却必须在 0.001 到 1000 秒之间')
    row, = engine.unit_fields(((*SECONDARY_COOLDOWN, bits),), 1, native, rawcode)['rows']
    field, = row['fields']
    if ((row['unit'], row['rawcode']) != (native, rawcode)
            or (field['field_id'], field['kind'], field['weapon']) != SECONDARY_COOLDOWN
            or field['value'] != target):
        raise RuntimeError('攻击 2 基础冷却写入后读回不一致')
    return field['value']


def attack_type_value(value):
    bits=value_bits(1,value)
    if not 0<=bits<=6:raise ValueError(ATTACK_TYPE_NOTE)
    return bits

def decode_weapon_fields(row,keys,partial=False):
    fields=row.get('fields',())
    if len(fields)!=len(keys):raise RuntimeError('原生武器字段数量不一致')
    values={}
    for key,field in zip(keys,fields):
        if (field.get('field_id'),field.get('kind'),field.get('weapon'))!=WEAPON_FIELDS[key][:3]:
            raise RuntimeError('原生武器字段身份不一致')
        value=field['value']
        try:
            if key.endswith('_type'):attack_type_value(value)
            elif not math.isfinite(value) or value<0:raise ValueError('原生武器射程无效')
        except ValueError:
            if partial:continue
            raise
        values[key]=value
    return values

def weapon_ranges(host,candidate):
    engine=host._engine_instance_24268()
    candidate,native=host._stat_target_24268(candidate)
    result=engine.unit_fields(RANGE_FIELDS,target_unit=native,rawcode=int(candidate.unit_type_id))
    return native,tuple(f['value'] for f in result['rows'][0]['fields'])

def replace_weapon_fields(host,candidate,fields):
    if not getattr(host,'pid',0) or not getattr(host,'hwnd',0) or getattr(host,'_game_session',None) is None:
        return fields
    keys=tuple(f.key for f in fields if f.key in WEAPON_FIELDS)
    if not keys:return fields
    try:
        getter=getattr(host,'_unit_weapon_fields_for_candidate_24268',None)
        if getter:native,replacements=getter(candidate)
        else:
            candidate,native=host._stat_target_24268(candidate)
            result=host._engine_instance_24268().unit_fields(tuple(WEAPON_FIELDS[k] for k in keys),target_unit=native,rawcode=candidate.unit_type_id)
            rows=result.get('rows',())
            if len(rows)!=1 or (rows[0]['unit'],rows[0]['rawcode'])!=(native,candidate.unit_type_id):
                raise RuntimeError('原生武器字段目标身份不一致')
            replacements=decode_weapon_fields(rows[0],keys,partial=True)
        updated=[]
        for field in fields:
            if field.key not in WEAPON_FIELDS:
                updated.append(field)
                continue
            if field.key not in replacements:
                updated.append(replace(field,value='不可用',value_type='text',address=0,write_address=0,
                    write_type='',extra_writes=(),native_write=False,note='游戏未返回有效的武器字段'))
                continue
            writable=True
            note=ATTACK_TYPE_NOTE if field.key.endswith('_type') else '游戏原生武器射程，写入后读回确认'
            if field.key=='attack1_acquire_range':
                note='单位自动寻找目标的距离，两把武器共用'
            if field.key.endswith('_projectile_speed'):
                writable=False
                note='投射物速度由游戏提供，当前只读'
            if field.key=='attack2_range':
                writable=secondary_range_available(host,native,candidate.unit_type_id,replacements[field.key])
                note=field.note or RANGE_NOTE
                if not writable:
                    note='当前游戏未确认独立的第二武器射程字段，只读显示'
            updated.append(replace(field,value=replacements[field.key],address=0,write_address=0,write_type='',
                extra_writes=(),native_write=writable,native_component_identity=(native,int(candidate.unit_type_id)),note=note))
        return updated
    except Exception as exc:
        # Old offsets are not a fallback for a failed authoritative query.
        return [replace(f,value='不可用',value_type='text',address=0,write_address=0,write_type='',extra_writes=(),native_write=False,
                        note='原生武器字段读取失败，未开放写入：'+str(exc))
                if f.key in WEAPON_FIELDS else f for f in fields]

def set_attack_type(host,candidate,field,value):
    bits=attack_type_value(value)
    native,expected=field.native_component_identity
    candidate,actual_native=host._stat_target_24268(candidate)
    if native!=actual_native or expected!=candidate.unit_type_id:raise RuntimeError('攻击类型目标已变化，请重新读取')
    actual=write_attack_type_verified(host._engine_instance_24268(),native,expected,
        1 if field.key=='attack1_type' else 2,bits)
    return replace(field,value=actual)

def write_attack_type_verified(engine,native,rawcode,weapon,value):
    if weapon not in (1,2):raise ValueError('攻击类型武器序号无效')
    value=attack_type_value(value)
    result=engine.unit_fields(((ATTACK_TYPE_ID,1,weapon,value),),1,native,rawcode)
    rows=result.get('rows',())
    if len(rows)!=1 or (rows[0]['unit'],rows[0]['rawcode'])!=(native,rawcode):
        raise RuntimeError('攻击类型写入后的目标身份不一致')
    actual=decode_weapon_fields(rows[0],(f'attack{weapon}_type',))[f'attack{weapon}_type']
    if actual!=value:raise RuntimeError('攻击类型写入后读回与目标不一致')
    return actual

def set_weapon_range(host,candidate,field,value):
    bits=value_bits(2,value)
    if not 0<=float(value)<=1000000:raise ValueError('攻击范围必须在 0 到 1000000 之间')
    native,expected=field.native_component_identity
    candidate,actual_native=host._stat_target_24268(candidate)
    if native!=actual_native or expected!=candidate.unit_type_id:raise RuntimeError('武器范围目标已变化，请重新读取')
    weapon=WEAPON_FIELDS[field.key][2]
    engine=host._engine_instance_24268()
    ref=None
    if weapon==2 and has_range_adjuster(host._game_session.profile):
        ref,=host._capture_unit_refs_24268((candidate,))
    result=write_range_verified(engine,native,expected,weapon,bits,ref=ref)
    return replace(field,value=result)

def secondary_range_available(host,native,rawcode,value):
    if value is None or not math.isfinite(value) or value<0:return False
    session=getattr(host,'_game_session',None)
    if has_range_adjuster(getattr(session,'profile',None)):return True
    if value==0:return False
    try:
        grouped=getattr(host,'_grouped_unit_row',None)
        if grouped:
            row=grouped((SECOND_RANGE,),native)
        else:
            row,=host._engine_instance_24268().unit_fields((SECOND_RANGE,),target_unit=native,rawcode=rawcode)['rows']
        field,=row['fields']
        return ((row['unit'],row['rawcode'])==(native,rawcode) and
                (field['field_id'],field['kind'],field['weapon'])==SECOND_RANGE[:3] and field['value']==value)
    except (RuntimeError,ValueError,OSError):
        return False

def write_range_verified(engine,native,rawcode,weapon,bits,*,ref=None):
    target=decoded_value(2,bits)
    if weapon not in (0,1,2) or not 0<=target<=1000000:
        raise ValueError('攻击范围必须在 0 到 1000000 之间')
    key='attack1_acquire_range' if weapon==0 else f'attack{weapon}_range'
    descriptor=WEAPON_FIELDS[key]
    kwargs={}
    if weapon==2 and has_range_adjuster(getattr(getattr(engine,'session',None),'profile',None)):
        if ref is None:raise RuntimeError('武器范围目标已变化，请重新读取')
        kwargs['range_ref']=ref
    result=engine.unit_fields(((*descriptor[:3],bits),),1,native,rawcode,**kwargs)
    row,=result['rows']
    if (row['unit'],row['rawcode'])!=(native,rawcode):
        raise RuntimeError('武器范围目标已变化，请重新读取')
    value=decode_weapon_fields(row,(key,))[key]
    if value!=target:raise RuntimeError('射程写入读回与目标不一致')
    return value



def catalogue():
    rows=[]
    for code,constant,kind,weapon,label,en,category in UNIT_FIELDS:
        for slot in ((1,2) if weapon else (0,)):
            name=label
            if weapon:
                name=label.replace('攻击 1','攻击 '+str(slot)).replace('攻击1','攻击'+str(slot))
                if '攻击 '+str(slot) not in name and '攻击'+str(slot) not in name:name=f'攻击 {slot} - {name}'
            rows.append(dict(key=f'{code}:{slot}',code=code,constant=constant,kind=kind,weapon=slot,
                label=name,labelEn=en,category=(f'攻击 {slot}' if slot else CATEGORIES.get(category,'其他')),
                writable=kind in KINDS and not (code=='ua1r' and slot==2), value=None,
                note=(ATTACK_TYPE_NOTE if code=='ua1t' else '该字段是文本定义；当前未提供经过验证的游戏字符串写入接口' if kind=='string' else '第二武器射程可读取；游戏现有原生接口无法可靠写入' if code=='ua1r' and slot==2 else '原生字段；写入以游戏接受且读回一致为准')))
    return rows


def field_descriptors(batch):
    return tuple((int.from_bytes(row['code'].encode(), 'big'), KINDS[row['kind']], row['weapon'], 0)
                 for row in batch)


def read_field_batch(engine, native, rawcode, batch):
    descriptors = field_descriptors(batch)
    try:
        result = engine.unit_fields(descriptors, target_unit=native, rawcode=rawcode)
    except Exception as exc:
        dispatch = (getattr(exc, 'report', None) or {}).get('dispatch') or {}
        fault = dispatch.get('fault') or {}
        if (dispatch.get('cleanup_verified') is not True or dispatch.get('allocations_retained')
                or fault.get('code') != '0xc0000005' or fault.get('access') != 0):
            raise
        if len(batch) == 1:
            batch[0].update(value=None, writable=False, note='当前单位无法读取该字段，已跳过')
            return []
        middle = len(batch) // 2
        return (read_field_batch(engine, native, rawcode, batch[:middle]) +
                read_field_batch(engine, native, rawcode, batch[middle:]))
    return list(zip(batch, result['rows'][0]['fields'], strict=True))


class UnitFieldsService:
    def __init__(self,host,logger_factory=None):
        self.host,self.logger_factory=host,logger_factory

    def read(self, only_codes=None):
        engine=self.host._engine_instance_24268();session=engine.session
        with selection_read_scope(self.host, session):
            candidate,_=getattr(self.host, '_first_read_context', self.host._direct_selected_context)()
            refs=self.host._capture_unit_refs_24268((candidate,))
            rows=catalogue()
            from war3_protocols.unit_field_hero_int import enabled_for,FIELD_IDS
            int_compat=enabled_for(session.profile)
            requested = [r for r in rows if only_codes is None or r['code'] in only_codes]
            intelligence=[r for r in requested if int_compat and int.from_bytes(r['code'].encode(),'big') in FIELD_IDS]
            supported=[r for r in requested if r['kind'] in KINDS and r not in intelligence]
            from war3_services.panel_read import try_read
            batches = [supported[start:start+32] for start in range(0,len(supported),32)]
            grouped = try_read(engine, refs, tuple(map(field_descriptors, batches)),
                               strict_selection=False, panel=False)
            if grouped is None:
                native,ref=engine.bind_unit_refs(refs,strict_selection=False)[0]
            else:
                (native,ref), = grouped['bindings']
            for index,batch in enumerate(batches):
                values = (read_field_batch(engine, native.value, ref.rawcode, batch) if grouped is None
                          else zip(batch, grouped['fields'][index][native.value]['fields'], strict=True))
                for row,value in values:
                    actual=value['value']
                    if isinstance(actual,float) and not math.isfinite(actual):
                        row.update(value=None,writable=False,note='游戏返回非有限实数，未开放写入')
                    else:row['value']=actual
            secondary=next(row for row in rows if row['key']=='ua1r:2')
            enabled=next(row for row in rows if row['key']=='uaen:2')['value']
            interval=next(row for row in rows if row['key']=='ua1c:2')
            interval['label']='攻击 2 - 基础间隔/冷却'
            cooldown=interval['value']
            if (cooldown or 0)>0:
                interval.update(note=COOLDOWN_NOTE if enabled else INACTIVE_COOLDOWN_NOTE)
            else:
                interval.update(writable=False,note='当前单位没有可用的攻击 2 基础冷却')
            if (enabled or (cooldown or 0)>0) and secondary_range_available(self.host,native.value,ref.rawcode,secondary['value']):
                secondary.update(writable=True,note=RANGE_NOTE if enabled else INACTIVE_RANGE_NOTE)
            if intelligence:
                result=engine.unit_field_hero_int(tuple((int.from_bytes(r['code'].encode(),'big'),1,0,0) for r in intelligence),
                                                  target_unit=native.value,rawcode=ref.rawcode)
                actual_rows=result.get('rows',())
                if len(actual_rows)!=1 or (actual_rows[0]['unit'],actual_rows[0]['rawcode'])!=(native.value,ref.rawcode):
                    raise RuntimeError('智力字段读取目标不一致，请重新读取')
                if len(actual_rows[0]['fields'])!=len(intelligence):raise RuntimeError('智力字段读回数量不一致')
                for row,value in zip(intelligence,actual_rows[0]['fields']):
                    if (value['field_id'],value['kind'],value['weapon'])!=(int.from_bytes(row['code'].encode(),'big'),1,0):
                        raise RuntimeError('智力字段读回类型不一致')
                    row.update(value=value['value'],note=('3.0.1.24342 兼容：输入目标总智力；保留装备与光环加成，自动换算基础智力并读回确认'
                        if row['code']=='uinb' else '3.0.1.24342 兼容：永久设置当前基础智力；保留装备与光环加成，并按英雄属性读回确认'))
                    if result['hero_intelligence_trace']['base_before']<0:
                        row.update(writable=False,note='当前单位不是英雄，没有英雄智力属性')
            with self.host._process_memory() as memory:
                registry,_,_=session.prepare(memory);session.resolve(memory,registry,ref)
            self.snapshot=(session,ref,native.value)
            self.unavailable = {r['key'] for r in requested if not r['writable']}
            self.secondary_writable=secondary['writable']
            self.secondary_cooldown_writable=interval['writable']
            return dict(success=True,rawcode=ref.rawcode,unitCode=ref.rawcode.to_bytes(4,'big').decode('ascii','replace'),
                        identity=f'{ref.handle.value}:{ref.address.value}',rows=requested)

    def write(self,key,value):
        if not hasattr(self,'snapshot'):raise ValueError('请先读取单位字段')
        if key=='ua1c:2' and not self.secondary_cooldown_writable:
            raise ValueError('当前单位没有可用的攻击 2 基础冷却')
        row=next((r for r in catalogue() if r['key']==key),None)
        if key in getattr(self, 'unavailable', ()) or not row or not (row['writable'] or (key=='ua1r:2' and getattr(self,'secondary_writable',False))):
            raise ValueError('此字段没有经过验证的写入接口')
        bits=attack_type_value(value) if row['code']=='ua1t' else value_bits(KINDS[row['kind']],value)
        session,ref,native=self.snapshot;engine=self.host._engine_instance_24268()
        with session.lock,session_scope(session):
            if engine.session is not session:raise RuntimeError('游戏会话已变化，请重新读取')
            with self.host._process_memory() as memory:
                registry,_,_=session.prepare(memory);session.resolve(memory,registry,ref)
            bindings=engine.bind_unit_refs((ref,),strict_selection=False)
            if bindings[0][0].value!=native or bindings[0][1]!=ref:raise RuntimeError('单位身份已变化，请重新读取')
            from war3_protocols.unit_field_hero_int import enabled_for,FIELD_IDS
            if enabled_for(session.profile) and int.from_bytes(row['code'].encode(),'big') in FIELD_IDS:
                result=engine.unit_field_hero_int(((int.from_bytes(row['code'].encode(),'big'),1,0,bits),),1,native,ref.rawcode)
                actual_rows=result.get('rows',())
                if len(actual_rows)!=1 or (actual_rows[0]['unit'],actual_rows[0]['rawcode'])!=(native,ref.rawcode):
                    raise RuntimeError('智力字段写入后的目标身份不一致')
                values=actual_rows[0]['fields']
                if len(values)!=1 or (values[0]['field_id'],values[0]['kind'],values[0]['weapon'])!=(int.from_bytes(row['code'].encode(),'big'),1,0) or values[0]['value']!=bits:
                    raise RuntimeError('智力字段写入后读回与目标不符')
                actual=values[0]['value']
            elif key=='ua1c:2':actual=write_secondary_cooldown(engine,native,ref.rawcode,bits)
            elif row['code'] in ('ua1r','uacq'):actual=write_range_verified(engine,native,ref.rawcode,row['weapon'],bits,ref=ref)
            elif row['code']=='ua1t':actual=write_attack_type_verified(engine,native,ref.rawcode,row['weapon'],bits)
            else:
                result=engine.unit_fields(((int.from_bytes(row['code'].encode(),'big'),KINDS[row['kind']],row['weapon'],bits),),1,native,ref.rawcode)
                actual=result['rows'][0]['fields'][0]['value']
            with self.host._process_memory() as memory:
                registry,_,_=session.prepare(memory);session.resolve(memory,registry,ref)
            return dict(success=True,key=key,value=actual)
