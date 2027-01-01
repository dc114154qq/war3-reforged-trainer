/* One strict selection per bounded group. Ownership is per (UnitRef, skill).
   A missing direct lookup is never sufficient evidence that a slot is free. */
typedef struct HiddenSpec {
    uint32_t code, rank, buff, reserved;
} HiddenSpec;
typedef struct HiddenReceipt {
    uint64_t expected, expected_buff, before, after, owned_buff;
    int32_t level_before, level_after;
    uint32_t activation, status, error, added;
} HiddenReceipt;
typedef struct HiddenWork {
    UnitBindingsWork bindings;
    uint32_t skills, remove, changed, error, completed, reserved;
    HiddenSpec specs[9];
    HiddenReceipt rows[54];
    AbilityWork scratch;
} HiddenWork;
_Static_assert(sizeof(HiddenWork)==63824,"HiddenWork ABI");
__declspec(dllexport) const uint32_t hidden_skills_abi[3]={0x242680A5u,216u,sizeof(HiddenWork)};

static int HiddenApply(HiddenWork *w, SelectionWork *one, HiddenSpec *spec, HiddenReceipt *r) {
    AbilityWork *a=&w->scratch;
    uint64_t unit=one->rows[0].unit;
    int lookup=0;
    r->before=BridgeFindUnitAbility(a->get_ability,a->ability_index,a->ability_id,unit,spec->code,&lookup);
    if (lookup) { r->error=lookup; r->status=4; return 1; }
    r->level_before=BridgeObservedLevel(a->get_level,unit,spec->code);
    r->after=r->before;
    r->level_after=r->level_before;
    if (r->level_before<0) { r->error=23; r->status=4; return 0; }
    /* Even a level-zero instance belongs to the map. If an instance was
       replaced, do not inherit the previous instance's ownership. */
    if ((r->before && r->before!=r->expected) ||
        (!r->before && (w->remove || r->level_before)) ||
        (r->before && (!r->level_before || !BridgeAuraIsItem(a,r->before)))) {
        r->status=2;
        return 1;
    }
    if (!w->remove && r->before && r->level_before==(int32_t)spec->rank) {
        r->status=3;
        return 1;
    }
    a->rawcode=spec->code; a->target=spec->rank; a->action=w->remove?2:1;
    a->changed=a->error=a->completed=0;
    a->target_unit=unit; a->aura_unit_type=one->rows[0].rawcode;
    a->expected_aura=r->before; a->buff_code=spec->buff;
    a->expected_buff=r->before?r->expected_buff:0; a->owned_buff=0;
    memset(&a->witness[0],0,sizeof(a->witness[0]));
    memset(&a->rows[0],0,sizeof(a->rows[0]));
    a->intermediate[0]=0;
    uint64_t count=BridgeAbilityQueryBody(a,one);
    r->error=a->error;
    r->after=a->witness[0].after_handle; r->level_after=a->rows[0].after;
    r->activation=a->witness[0].activation; r->added=a->witness[0].add_return;
    r->owned_buff=a->owned_buff;
    if (count!=1 || a->error || a->completed!=1 || a->changed!=1 ||
        a->witness[0].before_handle!=r->before || a->rows[0].before!=r->level_before ||
        (w->remove ? (r->after || r->level_after) :
            (!r->after || !(r->activation&64u) || r->level_after!=(int32_t)spec->rank ||
             (r->before ? r->before!=r->after : !r->added)))) {
        r->status=4;
        if (!r->error) r->error=29;
        /* Only continue after a rejected add with verified original state. */
        return !w->remove && r->before==r->after && r->level_before==r->level_after &&
            (r->error==25 || r->error==26 || r->error==29 || (r->error>=34 && r->error<=38));
    }
    r->status=1;
    ++w->changed;
    return 1;
}

__declspec(dllexport) uint64_t BridgeHiddenSkillsQuery(void) {
    HiddenWork *w=(HiddenWork *)g_dispatch->work;
    if (!w) return 0;
    UnitBindingsWork *b=&w->bindings;
    AbilityWork *a=&w->scratch;
    if (!w->skills || w->skills>9 || w->remove>1 || !b->strict_selection ||
        b->expected_count>24 || w->skills*b->expected_count>54 ||
        a->expected_tls!=g_dispatch->tls_value || !a->get_flag || !a->set_flag ||
        !a->hide || !a->disable || !a->get_level || !a->get_ability ||
        !a->ability_index || !a->ability_id || w->reserved || w->completed || w->changed || w->error) {
        w->error=1; return 0;
    }
    for (uint32_t j=0;j<w->skills;++j) {
        HiddenSpec *s=&w->specs[j];
        if (!s->code || s->code==0x41496e76u || s->buff==s->code || s->reserved ||
            (w->remove ? s->rank!=0 : !s->rank || s->rank>4)) { w->error=1; return 0; }
    }
    uint64_t count=BridgeUnitBindingsQuery();
    if (!count || count>24 || b->error || b->completed!=count || count!=b->expected_count) {
        w->error=b->error?b->error:2; return count;
    }
    SelectionWork one;
    CopyReadSelection(&one,&b->selection);
    one.count=1;
    BridgeNativeJournal *previous=bridge_native_journal;
    bridge_native_journal=&a->journal;
    __try {
        for (uint32_t j=0;j<w->skills;++j) {
            for (uint32_t i=0;i<count;++i) {
                if (!BindingStillMatches(b,i)) { w->error=6; return count; }
                uint32_t k=0;
                while (k<count && b->selection.rows[k].unit!=b->native_handles[i]) ++k;
                if (k==count) { w->error=7; return count; }
                one.rows[0]=b->selection.rows[k];
                int ok=HiddenApply(w,&one,&w->specs[j],&w->rows[w->completed]);
                ++w->completed;
                if (!ok || !BindingStillMatches(b,i)) { w->error=9; return count; }
            }
        }
    } __finally { bridge_native_journal=previous; }
    return count;
}
#ifdef BRIDGE_TEST
__declspec(dllexport) uint64_t BridgeHiddenSkillsTestRun(HiddenWork *w) {
    BridgeCommand command={0};
    command.work=w; command.tls_value=w->scratch.expected_tls;
    BridgeCommand *previous=g_dispatch; g_dispatch=&command;
    uint64_t count=BridgeHiddenSkillsQuery();
    g_dispatch=previous;
    return count;
}
#endif
