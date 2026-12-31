/* A60G is derived from ANmo. Only its new caster owns the changed fields. */
typedef struct VerdictWork {
    uint64_t (*local_player)(void);
    uint64_t (*create_unit)(uint64_t,uint32_t,float*,float*,float*);
    void (*remove_unit)(uint64_t);
    uint32_t (*type_id)(uint64_t);
    uint64_t (*owner)(uint64_t);
    void (*color)(uint64_t,uint32_t,uint32_t,uint32_t,uint32_t);
    void (*pathing)(uint64_t,uint32_t), (*food)(uint64_t,uint32_t);
    void (*invulnerable)(uint64_t,uint32_t), (*explode)(uint64_t,uint32_t);
    void (*set_x)(uint64_t,float*), (*set_y)(uint64_t,float*);
    uint32_t (*get_x)(uint64_t), (*get_y)(uint64_t);
    void (*timed_life)(uint64_t,uint32_t,float*);
    uint8_t (*add)(uint64_t,uint32_t);
    int32_t (*level)(uint64_t,uint32_t);
    uint64_t (*lookup)(uint64_t,uint32_t);
    uint32_t (*ability_id)(uint64_t);
    uint8_t (*set_real)(uint64_t,uint32_t,int32_t,float*);
    uint32_t (*get_real)(uint64_t,uint32_t,int32_t);
    uint8_t (*set_int)(uint64_t,uint32_t,int32_t,int32_t);
    int32_t (*get_int)(uint64_t,uint32_t,int32_t);
    void (*start_cooldown)(uint64_t,uint32_t,float*);
    uint32_t (*remaining)(uint64_t,uint32_t);
    uint32_t (*length)(const void*);
    uint64_t (*add_effect)(const void*,float*,float*);
    void (*destroy_effect)(uint64_t);
    uint64_t (*group)(void);
    void (*enumerate)(uint64_t,float*,float*,float*,uint64_t);
    uint64_t (*first)(uint64_t);
    uint8_t (*take)(uint64_t,uint64_t);
    void (*destroy_group)(uint64_t);
    uint8_t (*enemy)(uint64_t,uint64_t);
    uint32_t (*life)(uint64_t);
    uint8_t (*hidden)(uint64_t), (*is_type)(uint64_t,uint32_t), (*invul)(uint64_t);
    uint8_t (*damage_target)(uint64_t,uint64_t,float*,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t);
    void *tls;
    float x, y, radius;
    uint32_t error, completed, fired;
    uint64_t caster, skill;
    float actual_x, actual_y, damage, area, duration;
    uint32_t timed, pulse, targets, hits, origin;
    uint32_t accepted, defeated;
    EffectUnitResolveFn resolve_unit;
    void (*acquire_range)(uint64_t,float*);
    uint64_t unit_full, unit_address;
    uint32_t previous, finished;
    float interval, seconds_left;
} VerdictWork;
_Static_assert(sizeof(VerdictWork)==456,"Verdict ABI");
__declspec(dllexport) const uint32_t ashen_verdict_abi[3]={0x2426808eu,216u,456u};

/* Read-only JASS string view verified by StringLength on the exact client.
   The two fixed ASCII asset names are consumed synchronously by AddSpecialEffect. */
typedef struct VerdictString {
    const void *outer[3];
    const char *inner[8];
} VerdictString;
#define VERDICT_MODEL "War3Trainer\\Verdict6A9A96BE.mdx"
#define VERDICT_GROUND "Abilities\\Spells\\Other\\Andt\\Andt.mdl"
#define VERDICT_CASTER 0x68666f6fu /* hfoo */
#define VERDICT_SPELL 0x414e6d6fu  /* ANmo */
#define VERDICT_LIFE 0x42544c46u   /* BTLF */

static int VerdictPath(VerdictWork *w, VerdictString *s, const char *text, uint32_t size) {
    s->outer[2]=s->inner;
    s->inner[7]=text;
    return w->length(s)==size;
}
static int VerdictFlash(VerdictWork *w, VerdictString *path, float x, float y) {
    uint64_t effect=w->add_effect(path,&x,&y);
    if (!effect) return 0;
    w->destroy_effect(effect);
    return 1;
}
static int VerdictField(VerdictWork *w, uint32_t field, float value) {
    return w->set_real(w->skill,field,0,&value) && spawn_real(w->get_real(w->skill,field,0))==value;
}
static int VerdictSetup(VerdictWork *w, uint64_t player) {
    float facing=270.0f, lifetime=19.0f, zero=0;
    uint64_t unit=w->create_unit(player,VERDICT_CASTER,&w->x,&w->y,&facing);
    w->caster=unit;
    if (!unit || w->type_id(unit)!=VERDICT_CASTER || w->owner(unit)!=player) return 0;
    w->unit_address=w->resolve_unit(unit);
    if (!BridgeEffectReadable(w->unit_address,bridge_profile.object_handle+8)) return 0;
    w->unit_full=*(uint64_t *)(uintptr_t)(w->unit_address+bridge_profile.object_handle);
    w->acquire_range(unit,&zero);
    w->color(unit,255,255,255,0);
    w->pathing(unit,0);
    w->food(unit,0);
    w->invulnerable(unit,1);
    w->explode(unit,1);
    w->timed_life(unit,VERDICT_LIFE,&lifetime);
    w->timed=w->level(unit,VERDICT_LIFE)>0;
    if (!w->timed || !w->add(unit,0x416c6f63u) || !w->level(unit,0x416c6f63u)) return 0;
    w->set_x(unit,&w->x);
    w->set_y(unit,&w->y);
    w->actual_x=spawn_real(w->get_x(unit));
    w->actual_y=spawn_real(w->get_y(unit));
    float dx=w->actual_x-w->x, dy=w->actual_y-w->y;
    if (!(dx*dx+dy*dy<=4.0f) || !w->invul(unit)) return 0;
    if (!w->add(unit,VERDICT_SPELL)) return 0;
    w->skill=w->lookup(unit,VERDICT_SPELL);
    return w->skill && w->ability_id(w->skill)==VERDICT_SPELL && w->level(unit,VERDICT_SPELL)==1;
}
static int VerdictConfigure(VerdictWork *w) {
    if (!w->set_int(w->skill,0x616d6373u,0,0) || w->get_int(w->skill,0x616d6373u,0) ||
        !VerdictField(w,0x61617265u,w->radius) || /* aare */
        !VerdictField(w,0x61647572u,16.0f) ||    /* adur */
        !VerdictField(w,0x61686475u,16.0f) ||    /* ahdu */
        !VerdictField(w,0x45736633u,1.0f) ||     /* Esf3: full damage to structures */
        !VerdictField(w,0x45736631u,99999.0f)) return 0;
    w->damage=spawn_real(w->get_real(w->skill,0x45736631u,0));
    w->area=spawn_real(w->get_real(w->skill,0x61617265u,0));
    w->duration=spawn_real(w->get_real(w->skill,0x61647572u,0));
    return w->damage==99999.0f && w->area==w->radius && w->duration==16.0f;
}
static int VerdictOwnsCaster(VerdictWork *w, uint64_t player) {
    return w->type_id(w->caster)==VERDICT_CASTER && w->owner(w->caster)==player &&
        w->resolve_unit(w->caster)==w->unit_address &&
        BridgeEffectReadable(w->unit_address,bridge_profile.object_handle+8) &&
        *(uint64_t *)(uintptr_t)(w->unit_address+bridge_profile.object_handle)==w->unit_full &&
        w->lookup(w->caster,VERDICT_SPELL)==w->skill && w->level(w->caster,VERDICT_LIFE)>0 &&
        w->level(w->caster,0x416c6f63u)>0 && BridgeWorldEffectLive(w->life(w->caster));
}
static void VerdictImpacts(VerdictWork *w, uint64_t group, uint64_t player, VerdictString *path) {
    /* Limit particles only. Every eligible enemy still receives the hit. */
    for (uint32_t i=0; i<100000; ++i) {
        uint64_t target=w->first(group);
        if (!target) return;
        if (!w->take(group,target)) {w->error=6;return;}
        /* The group includes ground units, flyers and structures. Filter by
           hostility and life only, independent of the caster’s weapon targets. */
        if (!w->enemy(target,player) || w->hidden(target) || w->invul(target) ||
            w->is_type(target,1) || !BridgeWorldEffectLive(w->life(target))) continue;
        /* Damage events can run arbitrary map triggers, including caster removal. */
        if (!VerdictOwnsCaster(w,player)) {
            w->error=7;return;
        }
        ++w->targets;
        float x=spawn_real(w->get_x(target)), y=spawn_real(w->get_y(target));
        float dx=x-w->x, dy=y-w->y;
        if (w->hits<128 || (w->hits<192 && dx*dx+dy*dy<=4000000.0f)) w->hits+=VerdictFlash(w,path,x,y);
        float amount=w->damage;
        if (w->damage_target(w->caster,target,&amount,0,0,0,26,0)) ++w->accepted;
        if (!w->type_id(target) || !BridgeWorldEffectLive(w->life(target))) ++w->defeated;
    }
    w->error=6;
}
__declspec(dllexport) uint64_t BridgeAshenVerdictQuery(void) {
    VerdictWork *w=(VerdictWork*)g_dispatch->work;
    if (!w) return 0;
    if (w->tls!=g_dispatch->tls_value || !(w->radius>=1 && w->radius<=100000) ||
        !(w->x>=-100000 && w->x<=100000 && w->y>=-100000 && w->y<=100000)) {w->error=1;return 0;}
    VerdictString impact={0}, ground={0};
    uint64_t group=0;
    __try {
        if (!VerdictPath(w,&impact,VERDICT_MODEL,sizeof(VERDICT_MODEL)-1) ||
            !VerdictPath(w,&ground,VERDICT_GROUND,sizeof(VERDICT_GROUND)-1)) {w->error=1;__leave;}
        uint64_t player=w->local_player();
        if (!player) {w->error=2;__leave;}
        if (!w->previous) {
            if (!VerdictSetup(w,player)) {w->error=3;__leave;}
            if (!VerdictConfigure(w)) {w->error=4;__leave;}
        } else {
            if (!VerdictOwnsCaster(w,player)) {w->finished=1;__leave;}
            /* A map can push the dummy. The original click remains the center. */
            w->actual_x=spawn_real(w->get_x(w->caster));
            w->actual_y=spawn_real(w->get_y(w->caster));
            w->timed=1;
            w->damage=spawn_real(w->get_real(w->skill,0x45736631u,0));
            w->area=spawn_real(w->get_real(w->skill,0x61617265u,0));
            w->duration=spawn_real(w->get_real(w->skill,0x61647572u,0));
            if (w->damage!=99999.0f || w->area!=w->radius || w->duration!=16.0f) {w->error=4;__leave;}
        }
        /* Use the caster's cooldown as a game-time clock. Issuing the stock
           order would also render XNmo clouds and ANmd lightning. */
        w->interval=spawn_real(w->get_real(w->skill,0x45736632u,0));
        if (!(w->interval>=0.25f && w->interval<=16.0f)) {w->error=4;__leave;}
        if (!w->previous) w->start_cooldown(w->caster,VERDICT_SPELL,&w->duration);
        w->seconds_left=spawn_real(w->remaining(w->caster,VERDICT_SPELL));
        if (w->previous && w->seconds_left==0) {w->finished=1;__leave;}
        if (!(w->seconds_left>0 && w->seconds_left<=16.01f)) {w->error=5;__leave;}
        w->pulse=1+(uint32_t)((16.0f-w->seconds_left)/w->interval);
        if (w->pulse<=w->previous) {w->pulse=w->previous;__leave;}
        if (!(group=w->group())) {w->error=2;__leave;}
        w->enumerate(group,&w->x,&w->y,&w->radius,0);
        if (!VerdictOwnsCaster(w,player)) {w->error=7;__leave;}
        w->origin=VerdictFlash(w,&ground,w->x,w->y) && VerdictFlash(w,&impact,w->x,w->y);
        if (!w->origin) {w->error=6;__leave;}
        w->fired=1;
        VerdictImpacts(w,group,player,&impact);
        if (w->targets && !w->hits && !w->error) w->error=6;
    } __except(EXCEPTION_EXECUTE_HANDLER) {w->error=7;}
    __try {if (group) w->destroy_group(group);} __except(EXCEPTION_EXECUTE_HANDLER) {w->error=8;}
    __try {
        if (!w->previous && !w->fired && w->caster && w->type_id(w->caster)==VERDICT_CASTER &&
            w->resolve_unit(w->caster)==w->unit_address) w->remove_unit(w->caster);
    } __except(EXCEPTION_EXECUTE_HANDLER) {w->error=8;}
    w->completed=!w->error;
    return w->completed;
}
