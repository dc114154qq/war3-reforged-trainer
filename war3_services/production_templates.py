"""Session-local unit production and building upgrade templates (PR #11)."""
from dataclasses import dataclass, field, replace
import logging

from war3_adapter.session import selection_read_scope
from war3_protocols.production_template import APPLY, BIND, CODES, KINDS, SCAN, UPGRADE, Unit
from war3_protocols.unit_field import MAX_FIELDS, value_bits
from war3_services.unit_fields import UnitFieldsService


def display(code):
    return code.to_bytes(4, 'big').decode('ascii', 'replace')


@dataclass(frozen=True)
class Template:
    code: int
    values: tuple
    skill: int
    level: int


@dataclass
class Binding:
    template: Template
    buildings: tuple[Unit, ...]
    radius: float
    seen: set = field(default_factory=set)
    failures: int = 0
    applied: int = 0
    skipped: int = 0
    failed: int = 0
    active: bool = True
    complete: bool = False


class ProductionTemplates:
    def __init__(self, port):
        self.port = port
        self.engine = None
        self.epoch = None
        self.templates = {}
        self.bindings = {}
        self.scheduled = False

    def _refresh(self, trainer):
        if self.engine is None:
            return
        session = self.engine.session
        if (not trainer or getattr(trainer, '_game_session', None) is not session or session.closed
                or self.epoch != session.epoch or self.port.value('state').get('closing')):
            self.bindings.clear()
            self.templates.clear()
            self.engine = None

    def status(self):
        result = {'success': True}
        for kind, template in self.templates.items():
            binding = self.bindings.get(kind)
            result[kind] = dict(code=display(template.code), fields=len(template.values),
                                active=bool(binding and binding.active), applied=binding.applied if binding else 0,
                                skipped=binding.skipped if binding else 0, failed=binding.failed if binding else 0,
                                paused=bool(binding and not binding.active and not binding.complete))
        return result

    def command(self, action, kind, params):
        trainer = self.port.value('state').get('trainer')
        self._refresh(trainer)
        if action == 'stop':
            self.bindings.clear()
            return self.status()
        if action == 'status':
            return self.status()
        if kind not in ('unit', 'building') or action not in ('capture', 'bind'):
            raise ValueError('Invalid template action')
        if not trainer:
            raise ValueError('请先连接游戏')
        engine = trainer._engine_instance_24268()
        with selection_read_scope(trainer, engine.session):
            with trainer._process_memory() as memory:
                engine.session.prepare(memory)
            self._refresh(trainer)
            self.engine, self.epoch = engine, engine.session.epoch
            buildings = kind == 'building' or action == 'bind'
            selected = engine.production_template(action=BIND, epoch=self.epoch, structure=buildings)['rows']
            if not selected or (len(selected) != 1 and not (action == 'bind' and kind == 'building')):
                raise ValueError('请只选中一个模板目标或一座生产建筑')
            if action == 'capture':
                template = self._capture(trainer, selected[0], params if kind == 'unit' else {})
                self.bindings.pop(kind, None)
                self.templates[kind] = template
            else:
                self._bind(kind, selected, params)
            return self.status()

    def _capture(self, trainer, source, params):
        skill = level = 0
        raw = str(params.get('skill', '')).strip()
        if raw:
            if len(raw) != 4 or not raw.isascii() or not raw.isprintable():
                raise ValueError('技能 ID 必须是 4 个 ASCII 字符')
            skill = int.from_bytes(raw.encode(), 'big')
            text = str(params.get('level', '1')).strip()
            if not text.isdecimal() or len(text) > 6 or not 1 <= int(text) <= 100000:
                raise ValueError('技能等级必须在 1 到 100000 之间')
            level = int(text)
        service = UnitFieldsService(trainer)
        data = service.read(only_codes=CODES | {'uaen'})
        session, ref, native = service.snapshot
        if (session is not self.engine.session or ref.epoch != self.epoch or
                (native, ref.handle.value, ref.address.value, ref.rawcode) !=
                (source.native, source.full, source.address, source.code)):
            raise ValueError('模板目标已变化，请重新选择')
        weapons = {r['weapon'] for r in data['rows'] if r['code'] == 'uaen' and r['value']}
        values = []
        for row in data['rows']:
            if row['code'] not in CODES or not row['writable'] or row['value'] is None:
                continue
            if row['weapon'] and row['weapon'] not in weapons:
                continue
            kind = KINDS[row['kind']]
            values.append((int.from_bytes(row['code'].encode(), 'big'), kind, row['weapon'], value_bits(kind, row['value'])))
        if not values:
            raise ValueError('当前单位没有可保存的模板字段')
        return Template(source.code, tuple(values), skill, level)

    def _bind(self, kind, selected, params):
        template = self.templates.get(kind)
        if not template:
            raise ValueError('请先保存对应的模板')
        if kind == 'unit':
            try:
                radius = float(params.get('radius', '420'))
            except (ValueError, TypeError):
                radius = 0
            if not 64 <= radius <= 2000:
                raise ValueError('出生判定半径必须在 64 到 2000 之间')
            binding = Binding(template, selected, radius)
            binding.seen.update(row.full for row in self._scan(binding))
        else:
            if any(row.code == template.code for row in selected):
                raise ValueError('请选择尚未升级为模板类型的建筑')
            binding = Binding(template, selected, 0)
        self.bindings[kind] = binding
        self._schedule()

    def _scan(self, binding):
        code = binding.template.code
        if binding.radius:
            result = self.engine.production_template(action=SCAN, epoch=self.epoch, code=code,
                                                     building=binding.buildings[0], radius=binding.radius)
        else:
            targets = tuple(replace(row, code=code) for row in binding.buildings if row.full not in binding.seen)
            if not targets:
                return ()
            result = self.engine.production_template(action=UPGRADE, epoch=self.epoch, code=code,
                                                     targets=targets, structure=True)
        return result['rows']

    def _apply(self, binding, row):
        template = binding.template
        for offset in range(0, len(template.values), MAX_FIELDS):
            last = offset + MAX_FIELDS >= len(template.values)
            result = self.engine.production_template(action=APPLY, epoch=self.epoch, code=template.code,
                structure=not binding.radius, targets=(row,), values=template.values[offset:offset+MAX_FIELDS],
                skill=template.skill if last else 0, level=template.level if last else 0)
            binding.skipped += result['skipped']
        binding.applied += 1

    def _schedule(self):
        if not self.scheduled and any(b.active for b in self.bindings.values()):
            self.scheduled = True
            self.port.value('root').after(350, self.tick)

    def tick(self):
        # The desktop scheduler serializes timers with user actions on dispatch_lock.
        self.scheduled = False
        self._refresh(self.port.value('state').get('trainer'))
        for binding in self.bindings.values():
            if not binding.active:
                continue
            try:
                for row in self._scan(binding):
                    if row.full in binding.seen:
                        continue
                    # Record every existing unit, including those outside the radius.
                    # Never replay a partially written template on the next poll.
                    binding.seen.add(row.full)
                    if binding.radius and not row.nearby:
                        continue
                    try:
                        self._apply(binding, row)
                    except Exception:
                        binding.failed += 1
                        raise
                binding.failures = 0
                if not binding.radius and len(binding.seen) == len(binding.buildings):
                    binding.active = False
                    binding.complete = True
            except Exception:
                binding.failures += 1
                if binding.failures >= 10:
                    binding.active = False
                    logging.getLogger(__name__).exception('Production template paused')
        self._schedule()
