"""Batch unit fields through the shared session and the existing field backends."""
from __future__ import annotations

from dataclasses import dataclass, replace
from contextlib import contextmanager
from contextvars import ContextVar
import math
import struct
import time
import traceback

from war3_adapter.session import GameSession, NativeHandle, ObjectAddress, SessionIdentity, UnitRef, selection_read_scope, session_scope
from war3_error_messages import describe_error
from war3_services.unit_fields import WEAPON_FIELDS
from war3_services.operation_trace import BackpackTrace

_FIELD_TARGET = ContextVar("batch_field_target", default=None)
_FIELD_KEYS = ContextVar("batch_field_keys", default=None)
_FIELD_BINDINGS = ContextVar("batch_field_bindings", default=None)
_FAST_WEAPON_KEYS = {key for key in WEAPON_FIELDS if key.endswith(('_range', '_type'))}
_LOCAL_FIELDS = frozenset({
    'hp_max', 'hp_current', 'hp_regen', 'mp_max', 'mp_current', 'mp_regen',
    'move_speed', 'base_strength', 'base_agility', 'skill_points',
    'attack1_base1', 'attack1_base2', 'attack1_dice', 'attack1_multiplier', 'attack1_interval',
})


def active_field_target():
    return _FIELD_TARGET.get()


def active_field_keys():
    return _FIELD_KEYS.get()


def active_field_bindings():
    return _FIELD_BINDINGS.get()


@contextmanager
def field_target(ref, keys=None, bindings=None):
    token = _FIELD_TARGET.set(ref)
    key_token = _FIELD_KEYS.set(None if keys is None else frozenset(keys))
    binding_token = _FIELD_BINDINGS.set(bindings)
    try:
        yield
    finally:
        _FIELD_BINDINGS.reset(binding_token)
        _FIELD_KEYS.reset(key_token)
        _FIELD_TARGET.reset(token)


@dataclass(frozen=True)
class BatchUnit:
    ref: UnitRef
    owner: int
    fields: tuple
    error: str = ""

    @property
    def identity(self):
        return self.ref.handle.value, self.owner, self.ref.address.value


@dataclass(frozen=True)
class BatchSnapshot:
    session: GameSession
    identity: SessionIdentity
    epoch: int
    units: tuple[BatchUnit, ...]


@dataclass(frozen=True)
class FieldOption:
    key: str
    label: str
    category: str
    value_type: str
    supported: int


@dataclass(frozen=True)
class FieldResult:
    unit: BatchUnit
    key: str
    target: str
    status: str
    reason: str = ""
    actual: str = ""


@dataclass(frozen=True)
class BatchResult:
    fields: tuple[FieldResult, ...]
    log_path: str = ""
    stopped: str = ""

    def count(self, status):
        return sum(row.status == status for row in self.fields)


class BatchEditModel:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.checked = {unit.identity for unit in snapshot.units}

    def toggle(self, identity):
        if identity not in {unit.identity for unit in self.snapshot.units}:
            return
        if identity in self.checked:
            self.checked.remove(identity)
        else:
            self.checked.add(identity)

    def select_all(self, checked):
        self.checked = {unit.identity for unit in self.snapshot.units} if checked else set()

    def selected_units(self):
        return tuple(unit for unit in self.snapshot.units if unit.identity in self.checked)

    def field_options(self):
        catalog, counts = {}, {}
        for unit in self.snapshot.units:
            for field in {f.key: f for f in unit.fields if f.writable}.values():
                catalog.setdefault(field.key, field)
                counts[field.key] = counts.get(field.key, 0) + 1
        return tuple(FieldOption(key, field.label, field.category, field.value_type, counts[key])
                     for key, field in catalog.items())


class BatchTrace(BackpackTrace):
    prefix = "batch-edit"
    event_name = "batch_phase"
    source_inputs = ("batch_edit.py", "facade_fields.py", "facade_selection.py")


def read_panel_fields(host, memory, candidate):
    """Share one read between the panel and its warm-up. Never reuse it for a write."""
    session = getattr(host, '_game_session', None)
    if isinstance(session, GameSession) and active_field_target() is None:
        from war3_services.panel_read import supported
        if supported(host._engine_instance_24268()):
            with selection_read_scope(host, session):
                registry, _, _ = session.prepare(memory)
                ref = session.bind_unit(memory, registry, ObjectAddress(candidate.unit_address))
                if (ref.handle.value, ref.rawcode) != (candidate.handle, candidate.unit_type_id) or (
                        registry.resolve_unit(memory, candidate.unit_address)[1] != candidate.owner_address):
                    raise RuntimeError('批量单位身份已变化，请重新读取')
                reader = _BatchFieldReader(host, session, memory, registry, (candidate,), (ref,), None)
                if reader.prefetch(strict=False):
                    fields = reader.fields(candidate)
                    reader._check(ref)
                    host._unit_field_warnings = reader._unit_field_warnings
                    return fields
    return host._unit_fields_from_candidate(memory, candidate)


class _BatchFieldReader:
    """Reuse the field reader with native queries local to one panel or batch read.

    The host is never patched. Only this reader sees the grouped results;
    every write keeps its own freshly verified dispatch path.
    """
    def __init__(self, host, session, memory, registry, candidates, refs, trace):
        self.host, self.session, self.memory = host, session, memory
        self.registry, self.trace = registry, trace
        self.refs = tuple(refs)
        self.targets = {id(candidate): ref for candidate, ref in zip(candidates, refs)}
        self.bindings = None
        self.binding_error = None
        self.stats = None
        self.stats_error = None
        self.weapon_rows = None
        self.weapon_error = None
        self.native_field_rows = {}
        self.details = None

    def prefetch(self, *, strict):
        from war3_protocols.unit_field import SKIN_ID
        from war3_services.panel_read import try_read
        from war3_services.unit_fields import SECOND_ENABLED, SECOND_COOLDOWN, decode_weapon_fields
        groups = (((SKIN_ID, 1, 0, 0),), (SECOND_ENABLED, SECOND_COOLDOWN), tuple(WEAPON_FIELDS.values()))
        started = time.perf_counter()
        result = try_read(self.host._engine_instance_24268(), self.refs, groups,
                          strict_selection=strict, panel=True)
        if result is None:
            return False
        for ref in self.refs:
            self._check(ref)
        self.bindings = {ref: native.value for native, ref in result['bindings']}
        self.stats = result['stats']
        self.details = result['details']
        self.native_field_rows = dict(zip(groups, result['fields'], strict=True))
        self.weapon_rows = {unit: decode_weapon_fields(row, tuple(WEAPON_FIELDS), partial=True)
                            for unit, row in self.native_field_rows[groups[-1]].items()}
        if self.trace is not None:
            self.trace.record('native_bindings', count=len(self.refs), bindings=result['bindings'],
                              elapsed_ms=(time.perf_counter() - started) * 1000)
            self.trace.record('native_stats', count=len(self.stats), rows=tuple(self.stats.values()))
        return True

    def __getattr__(self, name):
        return getattr(self.host, name)

    def _check(self, ref):
        if (self.host._game_session is not self.session
                or self.session.identity != ref.session or self.session.epoch != ref.epoch):
            raise RuntimeError("游戏或地图已变化，请重新读取批量单位")
        self.session.resolve(self.memory, self.registry, ref)

    def _stat_target_24268(self, candidate=None):
        ref = self.targets.get(id(candidate))
        if ref is None or (candidate.handle, candidate.unit_address, candidate.unit_type_id) != (
            ref.handle.value, ref.address.value, ref.rawcode
        ):
            raise RuntimeError("批量属性目标与单位身份不一致")
        self._check(ref)
        if self.binding_error is not None:
            raise self.binding_error
        if self.bindings is None:
            started = time.perf_counter()
            try:
                for source in self.refs:
                    self._check(source)
                result = self.host._engine_instance_24268().bind_unit_refs(
                    self.refs, strict_selection=True)
                if (type(result) is not tuple or len(result) != len(self.refs)
                        or any(type(row) is not tuple or len(row) != 2
                               or type(row[0]) is not NativeHandle or row[1] != source
                               for row, source in zip(result, self.refs))
                        or len({row[0].value for row in result}) != len(self.refs)):
                    raise RuntimeError("批量单位原生属性读回身份不一致")
                for source in self.refs:
                    self._check(source)
                self.bindings = {source: native.value for native, source in result}
                self.trace.record("native_bindings", count=len(result), bindings=result,
                                  elapsed_ms=(time.perf_counter() - started) * 1000)
            except Exception as exc:
                self.binding_error = exc
                self.trace.record("native_bindings_failed", exception=repr(exc),
                                  elapsed_ms=(time.perf_counter() - started) * 1000)
                raise
        return candidate, self.bindings[ref]

    def _unit_stats_for_candidate_24268(self, candidate):
        _candidate, target = self._stat_target_24268(candidate)
        if self.stats_error is not None:
            raise self.stats_error
        if self.stats is None:
            started = time.perf_counter()
            try:
                result = self.host._engine_instance_24268().unit_stats()
                rows = tuple(result.get("rows", ()))
                expected = {native: ref.rawcode for ref, native in self.bindings.items()}
                if (len(rows) != len(expected)
                        or len({int(row.get("unit", 0)) for row in rows}) != len(expected)
                        or any(int(row.get("status", 0)) != 1
                               or expected.get(int(row.get("unit", 0))) != int(row.get("rawcode", 0))
                               for row in rows)):
                    raise RuntimeError("批量单位原生属性读回身份不一致")
                for ref in self.refs:
                    self._check(ref)
                self.stats = {int(row["unit"]): row for row in rows}
                self.trace.record("native_stats", count=len(rows), rows=rows,
                                  elapsed_ms=(time.perf_counter() - started) * 1000)
            except Exception as exc:
                self.stats_error = exc
                self.trace.record("native_stats_failed", exception=repr(exc),
                                  elapsed_ms=(time.perf_counter() - started) * 1000)
                raise
        return self.stats[target]

    def stat_details_24268(self, candidate=None):
        from war3_services.facade_extensions import ExtensionsFacade
        if self.details is not None:
            _, native = self._stat_target_24268(candidate)
            return ExtensionsFacade.decode_stat_details(self.details[native])
        return ExtensionsFacade.stat_details_24268(self, candidate)

    def _grouped_unit_row(self, descriptors, native):
        if descriptors not in self.native_field_rows:
            expected = {handle: ref.rawcode for ref, handle in self.bindings.items()}
            rows = self.host._engine_instance_24268().unit_fields(descriptors)['rows']
            if len(rows) != len(expected) or {row['unit']:row['rawcode'] for row in rows} != expected:
                raise RuntimeError('批量字段读回的选择与单位身份不一致')
            self.native_field_rows[descriptors] = {row['unit']:row for row in rows}
        return self.native_field_rows[descriptors][native]

    def _unit_weapon_fields_for_candidate_24268(self,candidate):
        from war3_services.unit_fields import decode_weapon_fields
        _,native=self._stat_target_24268(candidate)
        if self.weapon_error is not None:raise self.weapon_error
        if self.weapon_rows is None:
            try:
                keys=tuple(WEAPON_FIELDS)
                result=self.host._engine_instance_24268().unit_fields(tuple(WEAPON_FIELDS.values()))
                expected={value:ref.rawcode for ref,value in self.bindings.items()}
                rows=result['rows']
                if len(rows)!=len(expected) or {r['unit']:r['rawcode'] for r in rows}!=expected:
                    raise RuntimeError('批量武器字段读回的选择与单位身份不一致')
                self.weapon_rows={r['unit']:decode_weapon_fields(r,keys,partial=True) for r in rows}
            except Exception as exc:self.weapon_error=exc;raise
        self._check(self.targets[id(candidate)])
        return native,self.weapon_rows[native]

    def fields(self, candidate):
        from war3_services.facade_fields import FieldsFacade
        return FieldsFacade._unit_fields_from_candidate(self, self.memory, candidate)


class _BatchWeaponWriter:
    """One fresh native binding group, then one verified weapon setter per unit.

    The setter already reads both old weapon ranges and verifies its write in
    the game callback. Rebuilding every unrelated panel field adds no check to
    that transaction. References, ownership and the attack component stay live.
    """
    def __init__(self, host, session, memory, units, bindings, trace):
        self.host,self.session,self.memory=host,session,memory
        self.units,self.bindings,self.trace=units,bindings,trace
        self.prepared=False

    def write(self, unit, field, target):
        from war3_protocols.unit_field import value_bits
        from war3_services.unit_fields import write_range_verified,write_attack_type_verified,attack_type_value
        type_field=field.key in ('attack1_type','attack2_type')
        if type_field:bits=attack_type_value(target)
        else:
            if field.key not in _FAST_WEAPON_KEYS:raise ValueError('此武器字段没有批量写入接口')
            value=float(target)
            bits=value_bits(2,value)
            if not 0<=value<=1000000:raise ValueError('攻击范围必须在 0 到 1000000 之间')
        registry,_,_=self.session.prepare(self.memory)
        self.session.resolve(self.memory,registry,unit.ref)
        if registry.resolve_unit(self.memory,unit.ref.address.value)!=(unit.ref.handle.value,unit.owner):
            raise RuntimeError('批量射程目标的所属对象已变化')
        candidate=self.host._candidate_from_display_identity(self.memory,*unit.identity,'batch_range_write',850)
        if candidate is None or candidate.unit_type_id!=unit.ref.rawcode:
            raise RuntimeError('批量射程目标已失效，请重新读取')
        if 'attack' not in self.host._selected_components(self.memory,unit.owner):
            raise ValueError('该单位当前没有可修改的攻击组件')
        engine=self.host._engine_instance_24268()
        if not self.prepared:
            refs=[]
            for source in self.units:
                try:self.session.resolve(self.memory,registry,source.ref)
                except Exception:continue  # The regular per-unit validation reports it.
                refs.append(source.ref)
            started=time.perf_counter()
            result=engine.bind_unit_refs(tuple(refs),strict_selection=False)
            if (type(result) is not tuple or len(result)!=len(refs)
                    or any(type(row) is not tuple or len(row)!=2 or type(row[0]) is not NativeHandle
                           or row[1]!=ref for row,ref in zip(result,refs))
                    or len({row[0].value for row in result})!=len(refs)):
                raise RuntimeError('批量射程原生绑定与完整单位身份不一致')
            for native,ref in result:
                self.session.resolve(self.memory,registry,ref)
                self.bindings[ref]=native
            self.prepared=True
            self.trace.record('write_native_bindings',count=len(refs),elapsed_ms=(time.perf_counter()-started)*1000)
        native=self.bindings.get(unit.ref)
        if native is None:raise RuntimeError('批量射程目标缺少本次原生绑定')
        self.session.resolve(self.memory,registry,unit.ref)
        if type_field:
            actual=write_attack_type_verified(engine,native.value,unit.ref.rawcode,
                1 if field.key=='attack1_type' else 2,bits)
        else:
            actual=write_range_verified(engine,native.value,unit.ref.rawcode,WEAPON_FIELDS[field.key][2],bits,ref=unit.ref)
        self.session.resolve(self.memory,registry,unit.ref)
        return replace(field,value=actual,native_component_identity=(native.value,unit.ref.rawcode))


class BatchEditService:
    def __init__(self, host, logger_factory):
        self.host, self.logger_factory = host, logger_factory

    def _session(self):
        session = getattr(self.host, "_game_session", None)
        if session is None:
            raise RuntimeError("请先连接游戏再读取批量单位")
        return session

    def read(self):
        session = self._session()
        with selection_read_scope(self.host, session), BatchTrace(
            self.host, self.logger_factory, {"action": "read_selection"}
        ) as trace, self.host._process_memory() as memory:
            registry, _, _ = session.prepare(memory)
            identity, epoch = session.identity, session.epoch
            started = time.perf_counter()
            # Use the exact selection reader used by the global read button.
            # Its fresh candidates already contain the validated owner and
            # field locations; do not rediscover each one by display identity.
            selected = tuple(self.host._selected_candidates_snapshot(memory))
            if not selected:
                raise ValueError("游戏当前没有可操作的选中单位")
            candidates = tuple(candidate for candidate, _handle in selected)
            refs = tuple(session.bind_unit(memory, registry, ObjectAddress(candidate.unit_address))
                         for candidate in candidates)
            if (len(set(refs)) != len(refs)
                    or any((ref.handle.value, ref.rawcode) != (candidate.handle, candidate.unit_type_id)
                           or registry.resolve_unit(memory, candidate.unit_address) != (
                               candidate.handle, candidate.owner_address)
                           for ref, candidate in zip(refs, candidates))):
                raise RuntimeError("批量单位身份已变化，请重新读取")
            trace.record("selection_read", count=len(refs),
                         elapsed_ms=(time.perf_counter() - started) * 1000,
                         source="shared_selected_candidates")
            reader = _BatchFieldReader(self.host, session, memory, registry, candidates, refs, trace)
            if isinstance(session, GameSession):
                reader.prefetch(strict=True)
            units = []
            for ref, candidate in zip(refs, candidates):
                started = time.perf_counter()
                reader._check(ref)
                owner = candidate.owner_address
                error, fields = "", ()
                try:
                    read_fields = reader.fields(candidate)
                    reader._check(ref)
                    fields = tuple(read_fields)
                except Exception as exc:
                    error = str(exc)
                    trace.record("unit_read_failed", ref=ref, owner=owner,
                                 exception=repr(exc), traceback=traceback.format_exc())
                units.append(BatchUnit(ref, owner, fields, error))
                trace.record("unit_read", ref=ref, owner=owner, error=error,
                             fields=fields, writable=[f.key for f in fields if f.writable],
                             elapsed_ms=(time.perf_counter() - started) * 1000)
            session.prepare(memory)
            if (self.host._game_session is not session
                    or session.identity != identity or session.epoch != epoch):
                raise RuntimeError("游戏或地图已变化，请重新读取批量单位")
            trace.record("selection_complete", count=len(units), identity=identity, epoch=epoch)
            return BatchSnapshot(session, identity, epoch, tuple(units))

    def apply(self, snapshot, units, targets):
        units = tuple(units)
        targets = {key: str(value).strip() for key, value in targets.items()
                   if str(value).strip()}
        if not units:
            raise ValueError("请至少勾选一个批量单位")
        if not targets:
            raise ValueError("请至少填写一个批量字段目标值")
        if 'attack2_interval' in targets and 'attack2_true_speed' in targets:
            raise ValueError('攻击 2 基础冷却和实际攻速会互相覆盖，请只填写一项')
        if any(unit not in snapshot.units for unit in units):
            raise ValueError("批量单位不属于本次读取，请重新读取")
        if len({unit.identity for unit in units}) != len(units):
            raise ValueError("批量单位身份重复，请重新读取")
        session = self._session()
        pairs = tuple((unit, key, value) for unit in units for key, value in targets.items())
        results, stopped = [], ""
        capabilities = {}
        bindings = {}
        with session.lock, session_scope(session), BatchTrace(
            self.host, self.logger_factory,
            dict(action="write_fields", targets=targets,
                 units=[dict(ref=unit.ref, owner=unit.owner) for unit in units]),
        ) as trace, self.host._process_memory() as memory:
            from war3_backend import uses_indexed_backend
            weapon_writer = (_BatchWeaponWriter(self.host,session,memory,units,bindings,trace)
                if isinstance(session,GameSession) and uses_indexed_backend(self.host)
                and targets.keys() & _FAST_WEAPON_KEYS else None)
            def ensure_session():
                if session is not snapshot.session or self.host._game_session is not session:
                    raise RuntimeError("游戏会话已变化，请重新读取批量单位")
                registry, _, _ = session.prepare(memory)
                if session.identity != snapshot.identity or session.epoch != snapshot.epoch:
                    raise RuntimeError("游戏或地图已变化，请重新读取批量单位")
                session.require_write()
                self.host._classic_object_registry = registry
                return registry

            if isinstance(session, GameSession):
                from war3_services.grouped_write import apply_group
                grouped = apply_group(self.host, units, targets, memory, ensure_session, trace)
                if grouped is not None:
                    return grouped
            local_only = isinstance(session, GameSession) and targets.keys() <= _LOCAL_FIELDS

            for index, (unit, key, target) in enumerate(pairs):
                context = dict(pair=index + 1, ref=unit.ref, owner=unit.owner,
                               key=key, target=target)
                try:
                    registry = ensure_session()
                except Exception as exc:
                    stopped = describe_error(exc,operation='batch_write_units')['reason']
                    trace.record("session_stopped", **context, exception=repr(exc),
                                 traceback=traceback.format_exc())
                    results.extend(FieldResult(u, k, v, "not_attempted", stopped)
                                   for u, k, v in pairs[index:])
                    break
                trace.record("field_begin", **context)
                try:
                    session.resolve(memory, registry, unit.ref)
                    original = next((f for f in unit.fields if f.key==key),None)
                    if (weapon_writer is not None and key in _FAST_WEAPON_KEYS
                            and original is not None and original.native_write):
                        is_range = key.endswith('_range')
                        route='verified_batch_range' if is_range else 'verified_batch_attack_type'
                        expected = self.host._coerce_memory_value('f32' if is_range else 'i32',target)
                        trace.record('field_validated',**context,field=original,expected=expected,route=route)
                        trace.checkpoint()
                        started=time.perf_counter()
                        written=weapon_writer.write(unit,original,target)
                        if written.value!=expected:raise RuntimeError('批量武器字段写入读回与目标值不一致')
                        result=FieldResult(unit,key,target,'success',actual=written.value_text())
                        results.append(result)
                        trace.record('field_write_timing',**context,elapsed_ms=(time.perf_counter()-started)*1000,requested_only=True,route=route)
                        trace.record('field_result',**context,status=result.status,reason='',actual=result.actual,replayed=False)
                        continue
                    # Cache capabilities within this request, never write
                    # addresses. The setter resolves its own current fields.
                    # Inventory/skill replacement invalidates this capability
                    # view before the next field is considered.
                    # For simple scalar edits the public setter already rebuilds
                    # this field from the live owner and verifies writability.
                    # The previous panel supplies the input type, never an address.
                    scalar = (local_only and original is not None and original.writable
                              and not original.native_write and original.value_type in ('i32','u32','f32'))
                    fields = (original,) if scalar else capabilities.get(unit.identity)
                    if fields is None:
                        with field_target(unit.ref, targets, bindings):
                            _panel, _candidate, fields = self.host.read_unit_fields_by_identity(*unit.identity)
                        capabilities[unit.identity] = fields
                    field = next((field for field in fields if field.key == key), None)
                    if field is None or not field.writable:
                        reason = "该单位没有此字段" if field is None else "该单位此字段只读"
                        result = FieldResult(unit, key, target, "skipped", reason)
                    else:
                        value_type = field.write_type or field.value_type
                        expected = self.host._coerce_memory_value(value_type, target)
                        if value_type in {"i32", "u32", "rawcode", "u64", "ptr"}:
                            struct.pack({"i32": "<i", "u32": "<I", "rawcode": "<I",
                                         "u64": "<Q", "ptr": "<Q"}[value_type], expected)
                        trace.record("field_validated", **context, field=field, expected=expected)
                        if not scalar:
                            registry = ensure_session()
                            session.resolve(memory, registry, unit.ref)
                        trace.checkpoint()
                        started = time.perf_counter()
                        with field_target(unit.ref, (key,), bindings):
                            written = self.host.write_unit_field_by_identity(*unit.identity, key, target)
                        trace.record("field_write_timing", **context,
                                     elapsed_ms=(time.perf_counter() - started) * 1000,
                                     requested_only=True)
                        if key.startswith("inventory_slot_") or (key.startswith("skill") and key.endswith("_name")):
                            capabilities.pop(unit.identity, None)
                        session.resolve(memory, registry, unit.ref)
                        matches = written.value == expected
                        if key in ('attack1_true_speed','attack2_true_speed'):
                            matches = math.isclose(written.value, expected, rel_tol=0.0001, abs_tol=0.0001)
                        if not matches:
                            result = FieldResult(unit, key, target, "failed",
                                                 "写入读回与目标值不一致", written.value_text())
                        else:
                            result = FieldResult(unit, key, target, "success",
                                                 actual=written.value_text())
                        trace.record("field_readback", **context, expected=expected,
                                     actual=written, effect_verified=False)
                except Exception as exc:
                    capabilities.pop(unit.identity, None)
                    bindings.pop(unit.ref, None)
                    result = FieldResult(unit, key, target, "failed", describe_error(exc,operation='batch_write_units')['reason'])
                    trace.record("field_exception", **context, exception=repr(exc),
                                 traceback=traceback.format_exc(),
                                 execution_report=getattr(exc, "report", None),
                                 automatic_replay=False)
                results.append(result)
                trace.record("field_result", **context, status=result.status,
                             reason=result.reason, actual=result.actual, replayed=False)
            report = BatchResult(tuple(results), trace.log_path or "", stopped)
            trace.record("batch_complete", success=report.count("success"),
                         skipped=report.count("skipped"), failed=report.count("failed"),
                         not_attempted=report.count("not_attempted"), stopped=stopped)
            return report
