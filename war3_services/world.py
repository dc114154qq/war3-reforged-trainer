"""world operations; transport and lifecycle belong to GameSession."""
from war3_protocols.selection import SIGNATURES

class WorldService:
    def ashen_verdict(self, x, y, radius, *, state=None, ref=None):
        from war3_protocols.ashen_verdict import SIGNATURES, build_work, decode_work
        from war3_adapter.session import UnitRef

        def build(entries, tls):
            session = self.session
            if state is not None:
                if (type(ref) is not UnitRef or ref.epoch != session.epoch or ref.session != session.identity or
                        ref.handle.value != state['unit_full'] or ref.address.value != state['unit_address']):
                    raise ValueError('Stale Ashen Verdict caster')
            resolver = session.identity.module_base + session.profile.section('addresses')['unit_resolver']
            return build_work(entries, tls, x, y, radius, resolver=resolver, state=state)

        return self._execute('ashen_verdict', tuple(name for name, _ in SIGNATURES),
                             build, decode_work, dict(x=x, y=y, radius=radius, previous=state and state['pulse']))

    def game_speed(self, action=0, target=2, *, expected_epoch=None):
        from war3_protocols.game_speed import SIGNATURES, build_work, decode_work
        def build(entries,tls):
            if expected_epoch is not None and self.session.epoch!=expected_epoch:
                from war3_adapter.session import SessionError
                raise SessionError('游戏地图或会话已改变，未修改速度')
            return build_work(entries,tls,action,target)
        return self._execute('game_speed', tuple(n for n, _ in SIGNATURES),
            build, decode_work,
            dict(action=action, target=target))

    def world_batch(self, action, rawcode=0, value=0):
        from war3_protocols.world import SIGNATURES as WORLD_SIGNATURES, build_work as build, decode_work as decode
        if (isinstance(action, bool) or not isinstance(action, int) or action not in range(1, 7)
                or isinstance(rawcode, bool) or not isinstance(rawcode, int) or not 0 <= rawcode <= 0xffffffff
                or isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 0xffffffff):
            raise ValueError('Invalid current-engine world operation')
        names = tuple(n for n, _ in WORLD_SIGNATURES)
        return self._execute(
            'world', names,
            lambda entries, tls: build(entries, tls, action, rawcode, value),
            decode,
            dict(action=action, rawcode=rawcode, value=value),
        )


    def bulk_batch(self, action, value=0):
        from war3_protocols.bulk import SIGNATURES as BULK_SIGNATURES, build_work as build, decode_work as decode
        if (isinstance(action, bool) or action not in range(1, 6)
                or isinstance(value, bool) or value not in (0, 1)):
            raise ValueError('Invalid current-engine bulk action')
        names = tuple(n for n, _ in SIGNATURES + BULK_SIGNATURES)
        return self._execute(
            'bulk', names,
            lambda entries, tls: build(entries, tls, action, value),
            decode,
            dict(action=action, value=value),
        )


    def mouse_world_point(self):
        from war3_protocols.mouse import SIGNATURES as MOUSE_SIGNATURES, build_work as build, decode_work as decode
        return self._execute(
            'mouse', tuple(n for n, _ in MOUSE_SIGNATURES),
            lambda entries, tls: build(entries, tls),
            decode,
            {},
        )


    def mouse_screen_point(self):
        from war3_protocols.screen import SIGNATURES as SCREEN_SIGNATURES, build_work as build, decode_work as decode
        return self._execute(
            'screen_mouse', tuple(n for n, _ in SCREEN_SIGNATURES),
            lambda entries, tls: build(entries, tls),
            decode,
            {},
        )


    def camera_snapshot(self):
        from war3_protocols.camera import SIGNATURES as CAMERA_SIGNATURES, build_work as build, decode_work as decode
        return self._execute(
            'camera', tuple(n for n, _ in CAMERA_SIGNATURES),
            lambda entries, tls: build(entries, tls),
            decode,
            {},
        )


    def terrain_height(self, x_bits, y_bits):
        from war3_protocols.terrain import SIGNATURES as TERRAIN_SIGNATURES, build_work as build, decode_work as decode
        values = (x_bits, y_bits)
        if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
            raise ValueError('Terrain coordinates must be float bit integers')
        return self._execute(
            'terrain', tuple(n for n, _ in TERRAIN_SIGNATURES),
            lambda entries, tls: build(entries, tls, x_bits, y_bits),
            decode,
            dict(x_bits=x_bits, y_bits=y_bits),
        )


    def map_bounds(self):
        from war3_protocols.map_bounds import SIGNATURES as BOUNDS_SIGNATURES, build_work as build, decode_work as decode
        return self._execute(
            'map_bounds', tuple(n for n, _ in BOUNDS_SIGNATURES),
            lambda entries, tls: build(entries, tls), decode, {},
        )
