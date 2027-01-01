"""Stage the campaign's impact model for Warcraft's local-file loader."""
from pathlib import Path
import hashlib
import logging
import math
import sys
import tempfile
import threading
import winreg

from war3_adapter.capabilities import is_exact_24371_r2
from war3_adapter.session import ObjectAddress, selection_read_scope, session_scope
from war3_services.operation_trace import SkillTrace

MODEL_SHA256 = '6a9a96be2837ffa077b29020e5c50ec407c7ab3925737a7f0d8fa85f7837c84f'
MODEL_NAME = 'Verdict6A9A96BE.mdx'


def install_model(game_exe):
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
    data = (root / 'assets/JudgementTarget.mdx').read_bytes()
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise ValueError('灰烬审判特效文件校验失败，请重新下载修改器')
    exe = Path(game_exe).resolve(strict=True)
    if exe.parent.name.lower() != 'x86_64' or exe.name.lower() != 'warcraft iii.exe':
        raise ValueError('无法确定当前魔兽的本地资源目录')
    folder = exe.parent.parent / 'War3Trainer'
    folder.mkdir(exist_ok=True)
    target = folder / MODEL_NAME
    if folder.resolve().parent != exe.parent.parent or target.is_symlink():
        raise ValueError('无法确定当前魔兽的本地资源目录')
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as pending:
            path = Path(pending.name)
            pending.write(data)
        try:
            # On Windows rename fails if a concurrent installer already won.
            path.rename(target)
        except FileExistsError:
            pass
        finally:
            path.unlink(missing_ok=True)
    if target.read_bytes() != data:
        raise ValueError('灰烬审判特效目录已有不同的同名文件，请检查 War3Trainer 目录')
    return target


def radius_for_point(bounds, x, y):
    left, right = bounds['min_x'], bounds['max_x']
    bottom, top = bounds['min_y'], bounds['max_y']
    if not (left < right and bottom < top and left <= x <= right and bottom <= y <= top):
        raise ValueError('请把鼠标移到游戏地图内再施放灰烬审判')
    radius = math.hypot(max(x-left, right-x), max(y-bottom, top-y)) + 32
    if not math.isfinite(radius) or radius > 100000:
        raise ValueError('地图范围超过灰烬审判可用上限')
    return radius


class VerdictPulses:
    """Advance only the original caster, once per in-game damage interval."""

    def __init__(self, engine, result):
        self.engine = engine
        self.stop = threading.Event()
        self.state = dict(result)
        self.key = 'ashen_verdict'
        session = engine.session
        with engine.memory_factory(engine.pid) as memory:
            registry, _, _ = session.prepare(memory)
            self.ref = session.bind_unit(memory, registry, ObjectAddress(result['unit_address']))
        if self.ref.handle.value != result['unit_full'] or self.ref.rawcode != int.from_bytes(b'hfoo', 'big'):
            raise ValueError('Ashen Verdict caster changed before scheduling')

    def start(self):
        resources = self.engine.session.resources
        previous = resources.get(self.key)
        if previous is not None:
            previous.close()
        resources[self.key] = self
        try:
            threading.Thread(target=self.run, name='Ashen Verdict', daemon=True).start()
        except Exception:
            resources.pop(self.key, None)
            raise

    def close(self):
        # The game expires the dummy even when the trainer disconnects.
        self.stop.set()

    def run(self):
        session = self.engine.session
        paused = False
        try:
            while not self.stop.is_set():
                state = self.state
                next_pulse = state['interval'] * state['pulse']
                if next_pulse >= state['duration']:
                    break
                until_next = next_pulse - (state['duration'] - state['remaining'])
                if self.stop.wait(0.75 if paused else max(0.12, min(until_next, 0.75))):
                    break
                with session.lock, session_scope(session):
                    if (self.stop.is_set() or session.closed or session.epoch != self.ref.epoch or
                            session.resources.get(self.key) is not self):
                        break
                    result = self.engine.ashen_verdict(*state['point'], state['radius'], state=state, ref=self.ref)
                    if result['finished']:
                        break
                    paused = result['remaining'] == state['remaining']
                    self.state = result
        except Exception:
            logging.getLogger(__name__).exception('Ashen Verdict pulses stopped')
        finally:
            with session.lock:
                if session.resources.get(self.key) is self:
                    session.resources.pop(self.key)
                self.close()


def cast(host):
    from war3_backend import Win10ReadLogger, process_executable_path
    engine = host._engine_instance_24268()
    session = engine.session
    with selection_read_scope(host, session):
        profile = session.profile
        if not is_exact_24371_r2(profile):
            raise ValueError('灰烬审判特效目前支持魔兽 3.0.1.24371')
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Blizzard Entertainment\Warcraft III') as key:
                enabled = winreg.QueryValueEx(key, 'Allow Local Files')[0]
        except FileNotFoundError:
            enabled = 0
        if enabled != 1:
            raise ValueError('灰烬审判需要魔兽开启本地文件读取，开启后请重启游戏')
        projection = getattr(host, '_project_mouse_once', lambda: None)()
        if projection is None:
            x, y = host.query_mouse_world_position()
            bounds = engine.map_bounds()
        else:
            x, y = projection['target_x'], projection['target_y']
            bounds = projection['bounds']
        radius = radius_for_point(bounds, x, y)
        model = install_model(process_executable_path(host.pid))
        with SkillTrace(host, Win10ReadLogger, dict(operation='ashen_verdict', x=x, y=y,
                        radius=radius, model=model.name, model_sha256=MODEL_SHA256)) as trace:
            trace.bind_engine(engine)
            result = engine.ashen_verdict(x, y, radius)
            VerdictPulses(engine, result).start()
            trace.finish(result)
            return result

