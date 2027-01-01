"""A held effect belongs to one session and one typed source identity."""
import time
import math
import sys
from war3_engine_continuation import run_continuation, unstarted_continuation_proven
from war3_adapter.session import GameSession,ObjectAddress,session_scope
from war3_adapter.runtime.object_registry import ObjectRegistry24268
from war3_services.operation_trace import record_operation_phase


class HeldEffectCleanupError(RuntimeError):
    def __init__(self, primary, cleanup, *, deferred=False):
        super().__init__('本次技能后处理未完成，详细原因已记录；下一次操作会重新读取当前目标，不会被本次失败锁住')
        self.primary_error=primary
        self.cleanup_error=cleanup
        self.report=dict(getattr(primary,'report',None) or getattr(cleanup,'report',None) or {})
        self.report['held_effect_cleanup']={
            'primary_error':repr(primary), 'cleanup_error':repr(cleanup),
            'cleanup_report':getattr(cleanup,'report',None), 'deferred':deferred}


def full_map_area(engine):
    bounds=engine.map_bounds()
    left,right,bottom,top=(float(bounds[k]) for k in ('min_x','max_x','min_y','max_y'))
    if not all(math.isfinite(v) for v in (left,right,bottom,top)) or right<=left or top<=bottom:
        raise RuntimeError('当前地图边界读回无效，未施放全屏雷霆一击')
    radius=math.hypot(right-left,top-bottom)+32.0
    if radius>100000.0:raise RuntimeError('当前地图超出原生全屏技能支持的范围，未施放')
    return radius


class HeldEffect:
    def __init__(self, engine, rawcode, state):
        self.engine, self.rawcode, self.state = engine, rawcode, state
        self.closed = False
        with session_scope(engine.session),engine.memory_factory(engine.pid) as memory:
            if isinstance(engine.session, GameSession):
                registry, _, _ = engine.session.prepare(memory)
                engine.session.require_write()
            else:
                registry = ObjectRegistry24268.attach(memory)
            owner = registry.resolve_handle(memory, state['unit_full'])
            self.ref = engine.session.bind_unit(memory, registry,
                ObjectAddress(memory.read_u64(owner+registry.layout['owner_data'])))

    def close(self):
        if self.closed:
            return dict(closed=True)
        if self.engine.session.epoch != self.ref.epoch:
            raise RuntimeError('Held effect context changed; original cleanup remains unverified')
        result = run_continuation(self.engine, 2,
            lambda: self.engine.direct_cast(self.rawcode, 2, mode=self.state['mode'],
                passes=self.state['passes'], state=self.state), epoch=self.ref.epoch)
        self.closed = True
        return result


def verify_cast_started(state, observed):
    """Order delivery/readback is not proof that damage reached an enemy."""
    for name in ('source', 'ability_handle', 'unit_full', 'ability_full',
                 'ability_data', 'level_index'):
        if observed.get(name) != state.get(name):
            raise RuntimeError('施法单位或技能实例已改变，本次施法未确认')
    before = float(state['mana_before'])
    after = float(observed['mana_after'])
    cooldown = float(observed['cooldown_after'])
    if not all(math.isfinite(v) for v in (before, after, cooldown)):
        raise RuntimeError('技能法力或冷却读回无效，本次施法未确认')
    observed_start = cooldown > 0.01 or after < before - 0.01
    if not observed_start and state.get('invoked') != 1:
        raise RuntimeError('施法结果未确认，且未读到法力或冷却变化')
    # Maps/cheats can have zero costs, zero cooldown or a completed instant
    # order. Native invocation + identity readback is delivery, not damage.
    return dict(command_delivered=True, state_readback=True,
                cast_started=True if observed_start else None,
                actual_effect_verified=False,
                mana_or_cooldown_changed=observed_start)


def run_held_effect(engine, rawcode, mode, passes, area, duration):
    # Repeated native orders in a single callback replace each other before
    # simulation advances. Each requested pass needs its own yield/readback
    # and exact-instance cleanup; never replay a failed/uncertain pass.
    if isinstance(passes, bool) or not isinstance(passes, int) or not 1 <= passes <= 255:
        raise ValueError('全屏技能次数必须为 1 到 255 的整数')
    results = []
    with engine.session.lock:
        for index in range(passes):
            record_operation_phase(engine,'skill_pass_begin',pass_index=index+1,total_passes=passes,
                rawcode=rawcode,mode=mode,area=area,duration=duration,session_epoch=engine.session.epoch)
            results.append(_run_one_held_effect(engine, rawcode, mode, area, duration))
    return dict(passes=results, completed=len(results))


def _run_one_held_effect(engine, rawcode, mode, area, duration):
    session = engine.session
    key = 'held_fullscreen_effect'
    with session.lock:
        if key in session.resources:
            prior = session.resources[key]
            record_operation_phase(engine,'skill_prior_resource',state=getattr(prior,'state',None),
                reference=getattr(prior,'ref',None),deferred_cleanup=getattr(prior,'deferred_cleanup',False))
            # Best-effort exact-instance cleanup is independent of the new
            # request. A failed cleanup is preserved, never a permanent latch.
            try:
                prior.close()
            except Exception as exc:
                if not hasattr(session, 'abandoned_resources'):
                    session.abandoned_resources = []
                session.abandoned_resources.append(dict(name=key, resource=prior,
                    error=repr(exc), epoch=getattr(getattr(prior,'ref',None),'epoch',None)))
                record_operation_phase(engine,'skill_prior_resource_abandoned',
                    exception=repr(exc),cleanup_report=getattr(exc,'report',None),
                    state=getattr(prior,'state',None),reference=getattr(prior,'ref',None),
                    continue_with_fresh_request=True,previous_cast_replayed=False)
            finally:
                if session.resources.get(key) is prior:
                    session.resources.pop(key, None)
        state = engine.direct_cast(rawcode, 1, mode=mode, passes=1, area=area)
        record_operation_phase(engine,'skill_start_readback',state=state)
        resource = None
        try:
            resource = HeldEffect(engine, rawcode, state)
            session.resources[key] = resource
            record_operation_phase(engine,'skill_hold_begin',duration=duration,state=state,unit_ref=resource.ref)
            time.sleep(duration)
            record_operation_phase(engine,'skill_hold_end',duration=duration,session_epoch=session.epoch)
            observed = run_continuation(engine, 3,
                lambda: engine.direct_cast(rawcode, 3, mode=mode, passes=1, state=state),
                epoch=resource.ref.epoch)
            verification = verify_cast_started(state, observed)
            record_operation_phase(engine,'skill_observed',state=observed,verification=verification)
            return dict(start=state, state=observed, verification=verification)
        finally:
            primary_error=sys.exc_info()[1]
            record_operation_phase(engine,'skill_cleanup_begin',state=state,
                primary_error=repr(primary_error) if primary_error is not None else None,
                resource_owned=resource is not None)
            try:
                if resource is not None:
                    resource.close()
                else:
                    engine.direct_cast(rawcode, 2, mode=mode, passes=1, state=state)
            except BaseException as cleanup_error:
                record_operation_phase(engine,'skill_cleanup_failed',exception=repr(cleanup_error),
                    cleanup_report=getattr(cleanup_error,'report',None),state=state)
                deferred = resource is not None and unstarted_continuation_proven(
                    engine, cleanup_error, resource.ref.epoch)
                if deferred:
                    resource.deferred_cleanup = True
                else:
                    session.uncertain = True
                raise HeldEffectCleanupError(primary_error,cleanup_error,
                    deferred=deferred) from cleanup_error
            else:
                session.resources.pop(key, None)
                record_operation_phase(engine,'skill_cleanup_complete',state=state,
                    cleanup_verified=True,actual_damage_verified=False)
