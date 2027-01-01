/* Unit/weapon field enum handles are FourCC scalars, like ability fields. */
typedef struct UnitFieldSpec {uint32_t id,kind,weapon,target;} UnitFieldSpec;
typedef struct UnitFieldWork {
    SelectionWork selection;uintptr_t handlers[12];void *expected_tls;
    uint64_t target_unit;
    uint32_t rawcode,action,count,completed,error,changed;UnitFieldSpec fields[32];
    uint32_t statuses[24],before[24*32],after[24*32];
    uint64_t base, object, full_handle, attack;
} UnitFieldWork;
_Static_assert(sizeof(UnitFieldWork)==7400,"UnitFieldWork ABI");
__declspec(dllexport) const uint32_t unit_field_abi[3]={0x24268086u,216u,sizeof(UnitFieldWork)};
static uint32_t UnitFieldRead(UnitFieldWork *w,uint64_t unit,UnitFieldSpec *f) {
    if(f->id==0x736b696eu)return ((uint32_t (*)(uint64_t))w->handlers[1])(unit);
    uintptr_t h=w->handlers[f->kind+(f->weapon?3u:0u)];uint64_t r;
    if(f->weapon)r=((uint64_t (*)(uint64_t,uint32_t,int32_t))h)(unit,f->id,(int32_t)f->weapon-1);
    else r=((uint64_t (*)(uint64_t,uint32_t))h)(unit,f->id);
    return f->kind==0u?(uint32_t)(uint8_t)r:(uint32_t)r;
}
typedef union RangeValue { uint32_t bits; float real; } RangeValue;
typedef void (*RangeAdjuster)(void *, float *, uint32_t);
typedef uint64_t (*RangeResolver)(uint64_t);
#ifdef BRIDGE_TEST
__declspec(dllexport) RangeAdjuster range_test_adjust;
__declspec(dllexport) RangeResolver range_test_resolve;
#endif

static int RangeObjectMatches(UnitFieldWork *w, uint64_t unit) {
    if (!w->base || !w->object || !w->full_handle || !w->attack ||
        bridge_profile.unit_attack != 0x778u) return 0;
#ifdef BRIDGE_TEST
    RangeResolver resolve = range_test_resolve;
    if (!resolve || !range_test_adjust) return 0;
#else
    /* Only the exact 24371 adapter binds this route. Verify the live
       registered getter and setter before using the matching game routines. */
    if (w->handlers[5] != w->base + 0xd16d80u || w->handlers[11] != w->base + 0xd660a0u) return 0;
    RangeResolver resolve = (RangeResolver)(w->base + 0x926680u);
#endif
    uint64_t owner = BridgeProfileResolveOwner(w->base, w->full_handle, 1);
    return owner && *(uint64_t *)(owner + bridge_profile.owner_data) == w->object &&
           resolve(unit) == w->object &&
           *(uint64_t *)(w->object + bridge_profile.object_handle) == w->full_handle &&
           *(uint32_t *)(w->object + bridge_profile.object_rawcode) == w->rawcode &&
           *(uint64_t *)(w->object + bridge_profile.unit_attack) == w->attack;
}

static int RangePair(UnitFieldWork *w, uint64_t unit, RangeValue pair[2]) {
    if (!RangeObjectMatches(w, unit)) return 0;
    for (uint32_t i = 0; i < 2; ++i) {
        UnitFieldSpec spec = {0x75613172u, 2, i + 1, 0};
        pair[i].bits = UnitFieldRead(w, unit, &spec);
        /* A temporary range override can mask the underlying weapon value. */
        if ((pair[i].bits & 0x7f800000u) == 0x7f800000u ||
            pair[i].bits != *(uint32_t *)(w->attack + 0x3c0u + i * 16u)) return 0;
    }
    return 1;
}

static uint8_t AdjustSecondaryRange(UnitFieldWork *w, uint64_t unit, uint32_t bits) {
    RangeValue before[2], current[2], target = {.bits = bits};
    if (!RangePair(w, unit, before) || target.real < 0 || target.real > 1000000.0f) {
        w->error = 919;
        return 0;
    }
    if (before[1].bits == bits) return 1;
#ifdef BRIDGE_TEST
    RangeAdjuster adjust = range_test_adjust;
#else
    RangeAdjuster adjust = (RangeAdjuster)(w->base + 0x524ed0u);
#endif
    /* This routine takes a bit mask and a delta. The public wrapper only
       accepts indices 0 and 1, so it cannot pass the second weapon mask. */
    float delta = target.real - before[1].real;
    if (before[1].real + delta != target.real) {
        w->error = 917;
        return 0;
    }
    adjust((void *)w->attack, &delta, 2u);
    w->error = 918;
    if (!RangePair(w, unit, current)) return 0;
    if (current[0].bits == before[0].bits && current[1].bits == bits) {
        w->error = 0;
        return 1;
    }
    for (uint32_t i = 0; i < 2; ++i) {
        if (current[i].bits == before[i].bits) continue;
        delta = before[i].real - current[i].real;
        adjust((void *)w->attack, &delta, 1u << i);
        if (!RangePair(w, unit, current)) return 0;
    }
    if (current[0].bits == before[0].bits && current[1].bits == before[1].bits) w->error = 917;
    return 0;
}

static uint8_t UnitRangeWrite(UnitFieldWork *w,uint64_t unit,uint32_t weapon,uint32_t bits) {
    if (weapon == 2u && w->base) return AdjustSecondaryRange(w, unit, bits);
    UnitFieldSpec primary={0x75613172u,2,1,0}, secondary={0x75613172u,2,2,0}, alternate={0x75613272u,2,2,0};
    uint8_t (*set)(uint64_t,uint32_t,int32_t,float *)=(void *)w->handlers[11];
    union {uint32_t bits;float real;} first,second,value,restore,actual,other;
    first.bits=UnitFieldRead(w,unit,&primary);
    second.bits=UnitFieldRead(w,unit,&secondary);
    value.bits=bits;
    if((first.bits&0x7f800000u)==0x7f800000u || (second.bits&0x7f800000u)==0x7f800000u)return 0;
    if(weapon==2u && (second.real<=0 || UnitFieldRead(w,unit,&alternate)!=second.bits)){
        w->error=922;
        return 0;
    }
    if((weapon==1u?first.bits:second.bits)==bits)return 1;
    if(weapon==1u)value.real=value.real-first.real+second.real;
    uint8_t accepted=set(unit,weapon==1u?primary.id:alternate.id,1,&value.real);
    actual.bits=UnitFieldRead(w,unit,&primary);
    other.bits=UnitFieldRead(w,unit,&secondary);
    if(accepted && actual.bits==(weapon==1u?bits:first.bits) && other.bits==(weapon==2u?bits:second.bits))return 1;
    if(weapon==2u && (other.bits!=second.bits || UnitFieldRead(w,unit,&alternate)!=second.bits)){
        restore.bits=second.bits;
        set(unit,alternate.id,1,&restore.real);
        actual.bits=UnitFieldRead(w,unit,&primary);
        other.bits=UnitFieldRead(w,unit,&secondary);
    }
    if(actual.bits!=first.bits && (actual.bits&0x7f800000u)!=0x7f800000u && (other.bits&0x7f800000u)!=0x7f800000u){
        restore.real=first.real-actual.real+other.real;
        set(unit,primary.id,1,&restore.real);
    }
    if(UnitFieldRead(w,unit,&primary)!=first.bits || UnitFieldRead(w,unit,&secondary)!=second.bits ||
       (weapon==2u && UnitFieldRead(w,unit,&alternate)!=second.bits))w->error=918;
    else w->error=accepted?917u:916u;
    return 0;
}
static uint8_t SetSecondaryCooldown(UnitFieldWork *w, uint64_t unit, UnitFieldSpec *field, uint32_t bits) {
    UnitFieldSpec primary = {field->id, 2, 1, 0};
    RangeValue first = {.bits = UnitFieldRead(w, unit, &primary)};
    RangeValue second = {.bits = UnitFieldRead(w, unit, field)};
    RangeValue target = {.bits = bits};
    if (target.real < 0.001f || target.real > 1000.0f || second.real <= 0.0f ||
        (first.bits & 0x7f800000u) == 0x7f800000u) {
        w->error = 911;
        return 0;
    }
    if (bits == second.bits) return 1;
    /* BlzSetUnitAttackCooldown takes seconds and a zero-based index. */
    void (*set)(uint64_t, float *, int32_t) = (void *)w->handlers[11];
    set(unit, &target.real, 1);
    if (w->selection.unit_type_id(unit) != w->rawcode) {
        w->error = 913;
        return 0;
    }
    uint32_t current = UnitFieldRead(w, unit, field);
    uint32_t other = UnitFieldRead(w, unit, &primary);
    if (current == bits && other == first.bits) return 1;
    if (current != second.bits) set(unit, &second.real, 1);
    if (UnitFieldRead(w, unit, &primary) != first.bits) set(unit, &first.real, 0);
    w->error = (UnitFieldRead(w, unit, field) == second.bits &&
                UnitFieldRead(w, unit, &primary) == first.bits) ? 917u : 918u;
    return 0;
}

static uint8_t UnitFieldWrite(UnitFieldWork *w,uint64_t unit,UnitFieldSpec *f,uint32_t bits) {
    if (f->id == 0x75613163u && f->kind == 2u && f->weapon == 2u)
        return SetSecondaryCooldown(w, unit, f, bits);
    if(f->id==0x736b696eu){
        ((void (*)(uint64_t,uint32_t))w->handlers[7])(unit,bits);
        return 1;
    }
    uintptr_t h=w->handlers[6u+f->kind+(f->weapon?3u:0u)];union {uint32_t bits;float real;}v;v.bits=bits;
    if(f->id==0x75613172u && f->kind==2u && f->weapon){
        /* The wrapper subtracts getter(index), but passes index to an
           underlying bit-mask adder. Index 1 updates weapon 0 while it
           subtracts weapon 1. Compensate BOTH ranges, including nonzero
           secondary weapons; the commonly published delta-only workaround
           is sufficient only when the secondary range is zero. */
        return UnitRangeWrite(w,unit,f->weapon,bits);
    }
    if(f->weapon){
        if(f->kind==2u)return ((uint8_t (*)(uint64_t,uint32_t,int32_t,float *))h)(unit,f->id,(int32_t)f->weapon-1,&v.real);
        return ((uint8_t (*)(uint64_t,uint32_t,int32_t,uint32_t))h)(unit,f->id,(int32_t)f->weapon-1,bits);
    }
    if(f->kind==2u)return ((uint8_t (*)(uint64_t,uint32_t,float *))h)(unit,f->id,&v.real);
    return ((uint8_t (*)(uint64_t,uint32_t,uint32_t))h)(unit,f->id,bits);
}
static uint64_t RunUnitFields(UnitFieldWork *w, const SelectionWork *selected_units);
__declspec(dllexport) uint64_t BridgeUnitFieldQuery(void) {
    return RunUnitFields((UnitFieldWork *)g_dispatch->work, NULL);
}

static uint64_t RunUnitFields(UnitFieldWork *w, const SelectionWork *selected_units) {
    uint32_t count,i,j,matched=0;
    if(!w || w->expected_tls!=g_dispatch->tls_value || w->action>1u || !w->count || w->count>32u ||
       (!!w->target_unit!=!!w->rawcode) || (w->action && (!w->target_unit || w->count!=1u))){if(w)w->error=910;return 0;}
    for(j=0;j<w->count;++j){UnitFieldSpec *f=&w->fields[j];
        if(f->id==0x736b696eu && (w->count!=1u || f->kind!=1u || f->weapon)){w->error=911;return 0;}
        if(!f->id || f->kind>2u || f->weapon>2u || !w->handlers[f->kind+(f->weapon?3u:0u)] ||
           (w->action && !w->handlers[6u+f->kind+(f->weapon?3u:0u)])){w->error=911;return 0;}}
    if (selected_units) {
        count = CopyReadSelection(&w->selection, selected_units);
    } else count=(uint32_t)BridgeSelect();
    if(!count || w->selection.error || !w->selection.destroyed || count!=w->selection.count){w->error=912;return count;}
    for(i=0;i<count;++i){SelectionRow *row=&w->selection.rows[i];
        if(w->target_unit && row->unit!=w->target_unit){w->statuses[i]=2u;++w->completed;continue;}++matched;
        if(w->selection.unit_type_id(row->unit)!=row->rawcode || (w->rawcode && row->rawcode!=w->rawcode)){w->error=913;return count;}
        for(j=0;j<w->count;++j){UnitFieldSpec *f=&w->fields[j];uint32_t k=i*32u+j;
            w->before[k]=UnitFieldRead(w,row->unit,f);w->after[k]=w->before[k];if(w->error)return count;
            if(w->action){uint8_t accepted;
                if(f->kind==2u && ((w->before[k]&0x7f800000u)==0x7f800000u || (f->target&0x7f800000u)==0x7f800000u)){w->error=915;return count;}
                if(w->selection.unit_type_id(row->unit)!=row->rawcode){w->error=913;return count;}
                accepted=UnitFieldWrite(w,row->unit,f,f->target);w->after[k]=UnitFieldRead(w,row->unit,f);if(w->error)return count;
                if(w->selection.unit_type_id(row->unit)!=row->rawcode){w->error=913;return count;}
                if(!accepted || w->after[k]!=f->target){
                    if(w->after[k]==w->before[k])w->error=accepted?917u:916u;
                    else {UnitFieldWrite(w,row->unit,f,w->before[k]);w->after[k]=UnitFieldRead(w,row->unit,f);w->error=w->after[k]==w->before[k]?917u:918u;}
                    return count;}
                if(w->after[k]!=w->before[k])++w->changed;
            }
        }w->statuses[i]=1u;++w->completed;
    }if(w->target_unit && matched!=1u)w->error=914;return count;
}
#ifdef BRIDGE_TEST
__declspec(dllexport) uint64_t BridgeUnitFieldTestRun(UnitFieldWork *work) {
    BridgeCommand command;BridgeCommand *previous=g_dispatch;uint64_t result;
    memset(&command,0,sizeof(command));command.work=work;command.tls_value=work->expected_tls;
    g_dispatch=&command;result=BridgeUnitFieldQuery();g_dispatch=previous;return result;
}
#endif
