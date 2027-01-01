/* Only checked units are bound. Each column reuses the normal one-unit setter
   and its readback/rollback rules. No work survives this callback. */
typedef union EditColumn {
    UnitStatsWork stats;
    UnitFieldWork field;
} EditColumn;
typedef struct EditReceipt {
    uint32_t before, after, error, status;
} EditReceipt;
typedef struct BatchWriteWork {
    UnitBindingsWork bindings;
    uint32_t columns, error, completed, changed;
    uint64_t expected[24], attack[24];
    uint32_t kind[9], reserved;
    EditColumn input[9];
    EditReceipt receipts[24*9];
} BatchWriteWork;
_Static_assert(sizeof(BatchWriteWork)==71776, "BatchWriteWork ABI");
__declspec(dllexport) const uint32_t batch_write_abi[3]={0x242680A4u,216u,sizeof(BatchWriteWork)};

static int EditIdentity(const BatchWriteWork *w, uint32_t i) {
    const UnitBindingsWork *b=&w->bindings;
    const UnitBindingRef *r=&b->refs[i];
    return b->native_handles[i]==w->expected[i] && BindingStillMatches(b,i) &&
        (!w->attack[i] || *(uint64_t *)(uintptr_t)(r->object+bridge_profile.unit_attack)==w->attack[i]);
}

static int EditColumnValid(BatchWriteWork *w, uint32_t j) {
    if (w->kind[j]==1) {
        UnitStatsWork *s=&w->input[j].stats;
        return s->expected_tls==g_dispatch->tls_value && s->target_unit==w->expected[0] &&
               s->action>=1 && s->action<=3 && !s->changed && !s->completed && !s->error;
    }
    UnitFieldWork *f=&w->input[j].field;
    UnitFieldSpec *d=&f->fields[0];
    if (w->kind[j]!=2 || f->expected_tls!=g_dispatch->tls_value || f->action!=1 ||
        f->count!=1 || f->target_unit!=w->expected[0] || f->rawcode!=w->bindings.refs[0].rawcode ||
        f->changed || f->completed || f->error || d->weapon>2) return 0;
    if (d->id==0x75613174u) return d->kind==1 && d->weapon && d->target<=6;
    if (d->kind!=2 || !UnitStatsFinite(d->target)) return 0;
    float value=UnitStatsReal(d->target);
    if (d->id==0x75613163u) return d->weapon==2 && value>=.001f && value<=1000;
    return value>=0 && value<=1000000 &&
        ((d->id==0x75613172u && d->weapon) || (d->id==0x75616371u && !d->weapon));
}

static void ApplyEditColumn(BatchWriteWork *w, uint32_t i, uint32_t j,
                            SelectionWork *one, EditReceipt *out) {
    uint64_t native=w->bindings.native_handles[i];
    if (w->kind[j]==1) {
        UnitStatsWork *s=&w->input[j].stats;
        s->target_unit=native;
        s->changed=s->completed=s->error=0;
        UnitStatsRow *row=&s->rows[0];
        memset(row,0,sizeof(*row));
        if (RunUnitStats(s,one)!=1 || s->error || s->completed!=1 ||
            row->unit!=native || row->status!=1) { out->error=s->error?s->error:265; return; }
        if (s->action==UNIT_STATS_SET_ARMOR) {
            out->before=row->armor_before_bits; out->after=row->armor_after_bits;
        } else if (s->action==UNIT_STATS_SET_DEFENSE_TYPE) {
            out->before=row->defense_before; out->after=row->defense_after;
        } else {
            out->before=row->intelligence_total_before; out->after=row->intelligence_total_after;
        }
        if (out->after!=s->value_bits) out->error=264;
    } else {
        UnitFieldWork *f=&w->input[j].field;
        UnitBindingRef *ref=&w->bindings.refs[i];
        f->target_unit=native; f->rawcode=ref->rawcode;
        f->changed=f->completed=f->error=f->statuses[0]=0;
        if (f->fields[0].id==0x75613172u && f->fields[0].weapon==2 && w->attack[i]) {
            f->base=w->bindings.base; f->object=ref->object;
            f->full_handle=ref->full; f->attack=w->attack[i];
        }
        if (RunUnitFields(f,one)!=1 || f->error || f->completed!=1 || f->statuses[0]!=1 ||
            f->after[0]!=f->fields[0].target) { out->error=f->error?f->error:914; return; }
        out->before=f->before[0]; out->after=f->after[0];
    }
}

__declspec(dllexport) uint64_t BridgeBatchWriteQuery(void) {
    BatchWriteWork *w=(BatchWriteWork *)g_dispatch->work;
    if (!w || !w->columns || w->columns>9 || w->reserved || w->changed || w->completed || w->error) return 0;
    UnitBindingsWork *b=&w->bindings;
    for (uint32_t j=0;j<w->columns;++j)
        if (!EditColumnValid(w,j)) { w->error=1; return 0; }
    uint64_t count=BridgeUnitBindingsQuery();
    if (!count || count>24 || b->error || b->completed!=b->expected_count) {
        w->error=b->error?b->error:2; return count;
    }
    for (uint32_t i=0;i<b->expected_count;++i)
        if (!EditIdentity(w,i)) { w->error=6; return count; }
    SelectionWork one;
    CopyReadSelection(&one,&b->selection);
    one.count=1;
    for (uint32_t i=0;i<b->expected_count;++i) {
        uint32_t k=0;
        while (k<count && b->selection.rows[k].unit!=b->native_handles[i]) ++k;
        if (k==count) { w->error=7; return count; }
        one.rows[0]=b->selection.rows[k];
        for (uint32_t j=0;j<w->columns;++j) {
            EditReceipt *out=&w->receipts[w->completed];
            if (!EditIdentity(w,i)) { w->error=6; return count; }
            ApplyEditColumn(w,i,j,&one,out);
            if (!EditIdentity(w,i)) out->error=913;
            out->status=out->error?2:1;
            ++w->completed;
            if (!out->error) w->changed+=(out->before!=out->after);
            /* Stop on stale identity or ambiguous rollback. Never replay a write. */
            if (out->error && out->error!=916 && out->error!=917 && out->error!=922 &&
                out->error!=259 && out->error!=261) { w->error=9; return count; }
        }
    }
    return count;
}
#ifdef BRIDGE_TEST
__declspec(dllexport) uint64_t BridgeBatchWriteTestRun(BatchWriteWork *w, void *tls) {
    BridgeCommand command={0};
    command.work=w; command.tls_value=tls;
    BridgeCommand *previous=g_dispatch;
    g_dispatch=&command;
    uint64_t count=BridgeBatchWriteQuery();
    g_dispatch=previous;
    return count;
}
#endif
