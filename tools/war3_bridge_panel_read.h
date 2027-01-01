/* Immutable selection, exact bindings and read-only subqueries in one callback. */
typedef struct PanelReadWork {
    UnitBindingsWork bindings;
    uint32_t panel, groups, error, completed;
    UnitStatsWork stats;
    StatDetailsWork details[24];
    UnitFieldWork fields[5];
} PanelReadWork;
_Static_assert(sizeof(PanelReadWork)==65368, "PanelReadWork ABI");
__declspec(dllexport) const uint32_t panel_read_abi[3]={0x242680A3u,216u,sizeof(PanelReadWork)};

__declspec(dllexport) uint64_t BridgePanelReadQuery(void) {
    PanelReadWork *w=(PanelReadWork *)g_dispatch->work;
    if (!w) return 0;
    UnitBindingsWork *b=&w->bindings;
    uint32_t n=b->expected_count;
    if (!n || n>24 || w->panel>1 || !w->groups || w->groups>5 ||
        (!b->strict_selection && n!=1) || (!w->panel && n!=1) ||
        w->stats.action || w->stats.target_unit || w->error || w->completed) {
        w->error=1; return 0;
    }
    /* Reject any write flag before invoking even the first getter. */
    for (uint32_t i=0;i<n && w->panel;++i) {
        StatDetailsWork *d=&w->details[i];
        if (d->action || d->target_unit || d->target_full_handle!=b->refs[i].full ||
            d->resolver_base!=b->base) { w->error=1; return 0; }
    }
    for (uint32_t i=0;i<w->groups;++i) {
        UnitFieldWork *f=&w->fields[i];
        if (f->action || f->target_unit || f->rawcode) { w->error=1; return 0; }
    }
    uint64_t count=BridgeUnitBindingsQuery();
    if (b->error || b->completed!=n || !count || count>24) {
        w->error=b->error ? b->error : 2; return count;
    }
    SelectionWork *s=&b->selection;
    if (w->panel) {
        if (!b->strict_selection) w->stats.target_unit=b->native_handles[0];
        if (RunUnitStats(&w->stats,s)!=count || w->stats.error) { w->error=9; return count; }
        for (uint32_t i=0;i<n;++i) {
            StatDetailsWork *d=&w->details[i];
            d->target_unit=b->native_handles[i];
            if (RunStatDetails(d,s)!=count || d->error) { w->error=10; return count; }
        }
    }
    for (uint32_t i=0;i<w->groups;++i) {
        UnitFieldWork *f=&w->fields[i];
        if (!b->strict_selection) {
            f->target_unit=b->native_handles[0];
            f->rawcode=b->refs[0].rawcode;
        }
        if (RunUnitFields(f,s)!=count || f->error) { w->error=11; return count; }
    }
    w->completed=n;
    return count;
}
#ifdef BRIDGE_TEST
__declspec(dllexport) uint64_t BridgePanelReadTestRun(PanelReadWork *w) {
    BridgeCommand command={0};
    command.work=w;
    command.tls_value=w->fields[0].expected_tls;
    BridgeCommand *previous=g_dispatch;
    g_dispatch=&command;
    uint64_t count=BridgePanelReadQuery();
    g_dispatch=previous;
    return count;
}
#endif
