/* Building-bound production and upgrade templates. Never modify recruitment stock. */
typedef struct ProductionUnit {
    uint64_t unit, full, object, owner;
    uint32_t code, nearby;
} ProductionUnit;
typedef struct ProductionTemplateWork {
    UnitFieldWork fields;
    uint64_t (*owner)(uint64_t);
    void (*enumerate)(uint64_t,uint64_t,uint64_t);
    uint32_t (*x)(uint64_t), (*y)(uint64_t);
    uint8_t (*is_type)(uint64_t,uint32_t);
    uint32_t (*life)(uint64_t);
    uint8_t (*add)(uint64_t,uint32_t);
    int32_t (*level)(uint64_t,uint32_t), (*set_level)(uint64_t,uint32_t,int32_t);
    void (*cooldown)(uint64_t,float*,int32_t);
    EffectUnitResolveFn resolve;
    uint64_t building, owner_id, building_full, building_object;
    uint32_t action, building_code, skill, level_target, count, error, skipped, changed;
    float radius;
    uint32_t structure;
    ProductionUnit rows[512];
} ProductionTemplateWork;
_Static_assert(sizeof(ProductionTemplateWork)==28040,"Production template ABI");
__declspec(dllexport) const uint32_t production_template_abi[3]={0x24268122u,216u,28040u};
enum { PT_BIND=1, PT_SCAN=2, PT_UPGRADE=3, PT_APPLY=4 };

static int PTRead(ProductionTemplateWork *w, uint64_t unit, ProductionUnit *row) {
    uint32_t code=w->fields.selection.unit_type_id(unit);
    if (!code || !BridgeWorldEffectLive(w->life(unit))) return 0;
    uint64_t object=w->resolve(unit);
    if (!BridgeEffectReadable(object,bridge_profile.object_handle+8)) return 0;
    row->unit=unit;
    row->full=*(uint64_t *)(object+bridge_profile.object_handle);
    row->object=object;
    row->owner=w->owner(unit);
    row->code=code;
    row->nearby=0;
    return row->full && row->owner;
}

static int PTMatches(ProductionTemplateWork *w, ProductionUnit *expected) {
    ProductionUnit current;
    return PTRead(w,expected->unit,&current) && current.full==expected->full &&
        current.object==expected->object && current.owner==expected->owner &&
        current.code==w->fields.rawcode && !!w->is_type(current.unit,2)==w->structure;
}

static void PTScan(ProductionTemplateWork *w, uint64_t group) {
    SelectionWork *s=&w->fields.selection;
    ProductionUnit source;
    if (!PTRead(w,w->building,&source) || source.full!=w->building_full || source.object!=w->building_object ||
        source.owner!=w->owner_id || source.code!=w->building_code || !w->is_type(w->building,2)) {
        w->error=2;
        return;
    }
    RangeValue bx={.bits=w->x(w->building)}, by={.bits=w->y(w->building)};
    w->enumerate(group,w->owner_id,0);
    for (uint32_t i=0;i<100000;++i) {
        uint64_t unit=s->first_of_group(group);
        if (!unit) return;
        s->remove_from_group(group,unit);
        if (s->unit_type_id(unit)!=w->fields.rawcode || w->is_type(unit,2)) continue;
        ProductionUnit row;
        if (!PTRead(w,unit,&row) || row.owner!=source.owner) continue;
        if (w->count>=512) break;
        RangeValue x={.bits=w->x(unit)}, y={.bits=w->y(unit)};
        float dx=x.real-bx.real, dy=y.real-by.real;
        row.nearby=dx*dx+dy*dy<=w->radius*w->radius;
        w->rows[w->count++]=row;
    }
    w->error=4;
}

static void PTApply(ProductionTemplateWork *w) {
    UnitFieldWork *f=&w->fields;
    ProductionUnit *row=w->rows;
    uint64_t unit=row->unit;
    for (uint32_t j=0;j<f->count;++j) {
        if (!PTMatches(w,row)) {w->error=5;return;}
        UnitFieldSpec *field=&f->fields[j];
        if (field->kind>2 || field->weapon>2) {w->error=9;return;}
        uint32_t before=UnitFieldRead(f,unit,field);
        if (before==field->target) continue;
        if (field->kind==2 && (before&0x7f800000u)==0x7f800000u) {++w->skipped;continue;}
        if (field->id==0x75613163u) { /* ua1c: never use the generic weapon setter */
            RangeValue value={.bits=field->target}, old={.bits=before};
            if (!(old.real>0 && value.real>=0.001f && value.real<=1000)) {++w->skipped;continue;}
            w->cooldown(unit,&value.real,field->weapon-1);
        } else {
            UnitFieldWrite(f,unit,field,field->target);
        }
        if (!PTMatches(w,row)) {w->error=5;return;}
        uint32_t actual=UnitFieldRead(f,unit,field);
        if (actual==field->target) {++w->changed;continue;}
        if (actual!=before) {
            if (field->id==0x75613163u) {
                RangeValue old={.bits=before};
                w->cooldown(unit,&old.real,field->weapon-1);
            } else UnitFieldWrite(f,unit,field,before);
            if (!PTMatches(w,row) || UnitFieldRead(f,unit,field)!=before) {w->error=7;return;}
        }
        ++w->skipped;
    }
    if (w->skill) {
        if (!PTMatches(w,row)) {w->error=5;return;}
        int32_t old=w->level(unit,w->skill);
        if (!old) w->add(unit,w->skill);
        if (!PTMatches(w,row)) {w->error=5;return;}
        if (w->level(unit,w->skill)>0 && w->level(unit,w->skill)!=w->level_target)
            w->set_level(unit,w->skill,w->level_target);
        if (!PTMatches(w,row) || w->level(unit,w->skill)!=w->level_target) {w->error=8;return;}
        if (old!=w->level_target) ++w->changed;
    }
}

__declspec(dllexport) uint64_t BridgeProductionTemplateQuery(void) {
    ProductionTemplateWork *w=(ProductionTemplateWork *)g_dispatch->work;
    if (!w || w->fields.expected_tls!=g_dispatch->tls_value || w->fields.count>32 || w->count>24) return 0;
    SelectionWork *s=&w->fields.selection;
    uint64_t group=0;
    __try {
        if (w->action==PT_BIND) {
            uint32_t n=(uint32_t)BridgeSelect();
            if (!n || n>24 || s->error || !s->destroyed) {w->error=1;__leave;}
            for (uint32_t i=0;i<n;++i) {
                uint64_t unit=s->rows[i].unit;
                if (!!w->is_type(unit,2)!=w->structure || !PTRead(w,unit,&w->rows[i])) {w->error=10;__leave;}
            }
            w->count=n;
        } else if (w->action==PT_SCAN) {
            group=s->create_group();
            if (!group) {w->error=3;__leave;}
            PTScan(w,group);
        } else if (w->action==PT_UPGRADE) {
            uint32_t n=w->count;
            w->count=0;
            for (uint32_t i=0;i<n;++i) {
                if (PTMatches(w,&w->rows[i])) w->rows[w->count++]=w->rows[i];
            }
        } else if (w->action==PT_APPLY && w->count==1) PTApply(w);
        else w->error=9;
    } __except(EXCEPTION_EXECUTE_HANDLER) {w->error=11;}
    __try {if (group) s->destroy_group(group);} __except(EXCEPTION_EXECUTE_HANDLER) {w->error=3;}
    return w->error ? 0 : 1;
}
