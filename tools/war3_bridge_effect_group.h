/* Standard instant effects keep their order and per-skill cleanup. Never
   batch channels, toggle orders or point effects that need separate timing. */
typedef struct EffectGroupWork {
    UnitBindingsWork bindings;
    uint32_t skills, error, completed, changed;
    EffectWork effects[11];
} EffectGroupWork;
_Static_assert(sizeof(EffectGroupWork)==14144,"EffectGroupWork ABI");
__declspec(dllexport) const uint32_t effect_group_abi[3]={0x242680A6u,216u,sizeof(EffectGroupWork)};

__declspec(dllexport) uint64_t BridgeEffectGroupQuery(void) {
    EffectGroupWork *w=(EffectGroupWork *)g_dispatch->work;
    if (!w) return 0;
    UnitBindingsWork *b=&w->bindings;
    if (!b->strict_selection || !w->skills || w->skills>11 || b->expected_count>24 ||
        b->expected_count*w->skills>48 || w->error || w->completed || w->changed) {
        w->error=1; return 0;
    }
    for (uint32_t j=0;j<w->skills;++j) {
        EffectWork *f=&w->effects[j];
        if (!f->rawcode || f->expected_tls!=g_dispatch->tls_value ||
            (f->action!=EFFECT_TARGET && f->action!=EFFECT_IMMEDIATE) ||
            f->x_bits || f->y_bits!=1 || f->reserved ||
            (uint64_t)(uintptr_t)f->resolve_agent!=b->base) { w->error=1; return 0; }
    }
    uint64_t count=BridgeUnitBindingsQuery();
    if (!count || count>24 || count!=b->expected_count || b->error || b->completed!=count) {
        w->error=b->error?b->error:2; return count;
    }
    /* Pair identical unit types by their actual handles, not enumeration order. */
    for (uint32_t j=0;j<w->skills;++j) {
        EffectWork *f=&w->effects[j];
        for (uint32_t i=0;i<count;++i) {
            if (!BindingStillMatches(b,i)) { w->error=6; return count; }
            uint32_t k=0;
            while (k<count && b->selection.rows[k].unit!=b->native_handles[i]) ++k;
            if (k==count) { w->error=7; return count; }
            f->rows[k].unit=b->refs[i].full;
            f->rows[k].status=b->refs[i].rawcode;
        }
        uint64_t seen=RunEffect(f,&b->selection);
        w->changed+=f->changed;
        if (seen!=count || f->error || f->completed!=count || f->changed!=count) {
            w->error=9; return count;
        }
        ++w->completed;
    }
    return count;
}
#ifdef BRIDGE_TEST
__declspec(dllexport) uint64_t BridgeEffectGroupTestRun(EffectGroupWork *w) {
    BridgeCommand command={0};
    command.work=w; command.tls_value=w->effects[0].expected_tls;
    BridgeCommand *previous=g_dispatch; g_dispatch=&command;
    uint64_t count=BridgeEffectGroupQuery();
    g_dispatch=previous;
    return count;
}
#endif
