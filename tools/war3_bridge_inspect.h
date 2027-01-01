/* Read-only bound queries. A mutation never shares this operation. */
typedef struct InspectWork {
    UnitBindingsWork bindings;
    uint32_t mode, blocks, error, completed;
    union {
        ExtensionWork bag;
        AbilityFieldWork skills[4];
        StatDetailsWork stats;
    } input;
} InspectWork;
_Static_assert(sizeof(InspectWork)==32048,"InspectWork ABI");
__declspec(dllexport) const uint32_t inspect_abi[3]={0x242680A7u,216u,sizeof(InspectWork)};

__declspec(dllexport) uint64_t BridgeInspectQuery(void) {
    InspectWork *w=(InspectWork *)g_dispatch->work;
    if (!w) return 0;
    UnitBindingsWork *b=&w->bindings;
    if (w->error || w->completed || !w->blocks || w->blocks>4 ||
        w->mode<1 || w->mode>3 || (w->mode!=2 && w->blocks!=1) ||
        (w->mode==1 ? !b->strict_selection : b->expected_count!=1)) {
        w->error=1; return 0;
    }
    uint64_t count=BridgeUnitBindingsQuery();
    if (!count || count>24 || b->error || b->completed!=b->expected_count) {
        w->error=b->error?b->error:2; return count;
    }
    SelectionWork *s=&b->selection;
    uint64_t target=b->native_handles[0];
    if (w->mode==1) {
        ExtensionWork *bag=&w->input.bag;
        if (bag->action || bag->expected_tls!=g_dispatch->tls_value || bag->ability_count>24 ||
            bag->slot || bag->item_handle || bag->item_rawcode) { w->error=1; return count; }
        CopyReadSelection(&bag->selection,s);
        if (!bag->target_unit) bag->target_unit=s->rows[0].unit;
        uint32_t i=0;
        while (i<count && b->native_handles[i]!=bag->target_unit) ++i;
        if (i==count || !BindingStillMatches(b,i)) { w->error=7; return count; }
        if (!ExtensionSnapshot(bag)) { w->error=9; return count; }
        if (!BindingStillMatches(b,i)) { w->error=6; return count; }
        bag->completed=1;
    } else if (w->mode==2) {
        uint64_t ability=0;
        int32_t level=0;
        for (uint32_t i=0;i<w->blocks;++i) {
            AbilityFieldWork *a=&w->input.skills[i];
            if (a->action || a->target_unit || a->rawcode!=w->input.skills[0].rawcode ||
                a->level!=w->input.skills[0].level) { w->error=1; return count; }
            a->target_unit=target;
            if (RunAbilityFields(a,s)!=count || a->error || a->completed!=count) {
                w->error=10; return count;
            }
            uint32_t j=0;
            while (j<count && s->rows[j].unit!=target) ++j;
            if (j==count || a->statuses[j]!=1 || !a->ability_handles[j] ||
                (i && (ability!=a->ability_handles[j] || level!=a->current_levels[j]))) {
                w->error=10; return count;
            }
            ability=a->ability_handles[j]; level=a->current_levels[j];
        }
    } else {
        StatDetailsWork *d=&w->input.stats;
        if (d->action || d->target_unit || d->target_full_handle!=b->refs[0].full ||
            d->resolver_base!=b->base) { w->error=1; return count; }
        d->target_unit=target;
        if (RunStatDetails(d,s)!=count || d->error || d->completed!=1) {
            w->error=11; return count;
        }
    }
    if (!BindingStillMatches(b,0)) { w->error=6; return count; }
    w->completed=w->blocks;
    return count;
}
#ifdef BRIDGE_TEST
__declspec(dllexport) uint64_t BridgeInspectTestRun(InspectWork *w, void *tls) {
    BridgeCommand command={0};
    command.work=w; command.tls_value=tls;
    BridgeCommand *previous=g_dispatch; g_dispatch=&command;
    uint64_t count=BridgeInspectQuery();
    g_dispatch=previous;
    return count;
}
#endif
