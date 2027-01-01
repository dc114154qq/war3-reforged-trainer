"""One game-frame query for the terrain point and optional group placement."""
import math
import struct

from . import camera, map_bounds, position, selection, terrain

CAMERA = position.WORK_SIZE
TERRAIN = CAMERA + camera.WORK_SIZE
BOUNDS = TERRAIN + terrain.WORK_SIZE
VIEW = BOUNDS + map_bounds.WORK_SIZE
WORK_SIZE = VIEW + 24 + 16 * 4
ABI = struct.pack('<3I', 0x242680A2, 216, WORK_SIZE)
SIGNATURES = (selection.SIGNATURES + position.SIGNATURES + camera.SIGNATURES
              + terrain.SIGNATURES + map_bounds.SIGNATURES)


def build_work(entries, tls, viewport, *, preview):
    width, height, x, y = viewport
    if (type(preview) is not bool or any(type(v) is not int for v in viewport)
            or not (0 <= x < width <= 65536 and 0 <= y < height <= 65536)):
        raise ValueError('Invalid instant move request')
    payload = (
        position.build_work(entries, tls, 0, 0)
        + camera.build_work(entries, tls)
        + terrain.build_work(entries, tls, 0, 0)
        + map_bounds.build_work(entries, tls)
        + struct.pack('<5I', width, height, x, y, preview) + bytes(68)
    )
    validate_work(payload)
    return payload


def validate_work(payload):
    if len(payload) != WORK_SIZE:
        raise ValueError('Invalid instant move size')
    position.validate_work(payload[:CAMERA])
    camera.validate_work(payload[CAMERA:TERRAIN])
    terrain.validate_work(payload[TERRAIN:BOUNDS])
    map_bounds.validate_work(payload[BOUNDS:VIEW])
    width, height, x, y, preview = struct.unpack_from('<5I', payload, VIEW)
    if not (x < width <= 65536 and y < height <= 65536 and preview in (0, 1)):
        raise ValueError('Invalid instant move viewport')
    contexts = {struct.unpack_from('<Q', payload, offset)[0]
                for offset in (512, CAMERA + 88, TERRAIN + 24, BOUNDS + 40)}
    if (len(contexts) != 1 or any(payload[520:528]) or any(payload[CAMERA + 96:TERRAIN])
            or any(payload[TERRAIN + 32:BOUNDS])
            or any(payload[BOUNDS + 80:VIEW]) or any(payload[VIEW + 20:])):
        raise ValueError('Invalid instant move context or output')


def decode_work(payload, count, *, preview):
    if len(payload) != WORK_SIZE:
        raise ValueError('Incomplete instant move')
    width, height, x, y, mode, samples = struct.unpack_from('<6I', payload, VIEW)
    tx, ty, changed, error, completed = struct.unpack_from('<2f3I', payload, 520)
    if (error or mode != int(preview) or not 1 <= samples <= 16
            or not all(math.isfinite(v) and abs(v) <= 1e6 for v in (tx, ty))):
        raise ValueError(f'Instant move failed: error={error}, samples={samples}')
    snapshot = camera.decode_work(payload[CAMERA:TERRAIN])
    snapshot.update(screen=(x, y), screen_space='client_pixels')
    bounds = map_bounds.decode_work(payload[BOUNDS:VIEW])
    heights = struct.unpack_from(f'<{samples}f', payload, VIEW + 24)
    if preview:
        if count != 1 or changed or completed or any(payload[64:480]):
            raise ValueError('Unexpected selection or movement in preview')
        return dict(target_x=tx, target_y=ty, camera=snapshot,
                    size=(width, height), bounds=bounds, heights=heights)
    result = position.decode_work(payload[:CAMERA], count)
    if not result['rows']:
        raise ValueError('No units moved')
    result['samples'] = samples
    return result
