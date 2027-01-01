"""Extract localized Warcraft III *Strings.txt and base *.slk tables from an installed game.

Reads the local CASC storage without changing it. Files of a locale that is not installed
(the launcher only keeps the selected text language) are fetched from Blizzard's public CDN
for the same build. Every file is checked against its content key (MD5) before it is written.

Output: <destination>/<locale>/<file name>, plus <destination>/manifest.json with the build and
the SHA-256 of each file. Each locale folder holds only the game files (Units/*.slk,
Units/*Strings.txt and UI/WorldEditStrings.txt), the layout read by the tools/generate_*.py
catalog generators, which hash every file of the folder.
"""
from pathlib import Path
import argparse, hashlib, json, struct, urllib.request, zlib

DEFAULT_GAME = Path(r'C:\Program Files (x86)\Warcraft III')
CDN = 'http://level3.blizzard.com/tpr/war3'


def _blte(buffer):
    if buffer[:4] != b'BLTE':
        raise ValueError('Not a BLTE stream')
    header = struct.unpack_from('>I', buffer, 4)[0]
    if header:
        count = int.from_bytes(buffer[9:12], 'big')
        sizes = [struct.unpack_from('>I', buffer, 12 + 24 * i)[0] for i in range(count)]
        position = header
    else:
        sizes, position = [len(buffer) - 8], 8
    output = bytearray()
    for size in sizes:
        chunk = buffer[position:position + size]
        position += size
        if chunk[:1] == b'N':
            output += chunk[1:]
        elif chunk[:1] == b'Z':
            output += zlib.decompress(chunk[1:])
        else:
            raise ValueError('Unsupported BLTE chunk mode %r' % chunk[:1])
    return bytes(output)


def _config(game, key):
    values = {}
    for line in (game / 'Data' / 'config' / key[:2] / key[2:4] / key).read_text(encoding='utf-8').splitlines():
        if ' = ' in line:
            name, value = line.split(' = ', 1)
            values[name] = value.split()
    return values


class Storage:
    """Local CASC storage of the active build, with CDN fallback for absent files."""

    def __init__(self, game, cache, progress=None):
        self.progress = progress
        lines = (game / '.build.info').read_text(encoding='utf-8').splitlines()
        head = [h.split('!')[0] for h in lines[0].split('|')]
        rows = [dict(zip(head, line.split('|'))) for line in lines[1:]]
        active = [row for row in rows if row.get('Active') == '1']
        if not active:
            raise ValueError('No active Warcraft III installation')
        # Both PTR (w3t) and retail (w3) can be active in the same CASC store.
        row = next((row for row in active if row.get('Product') == 'w3'), active[0])
        self.game, self.cache = game, cache
        self.build = _config(game, row['Build Key'])
        self.cdn = _config(game, row['CDN Key'])
        self.index = self._local_index()
        self._files = {}
        self._archives = None
        self.encoding = self._encoding(self.read_ekey(bytes.fromhex(self.build['encoding'][1])))

    def _local_index(self):
        latest = {}
        for path in (self.game / 'Data' / 'data').glob('*.idx'):
            bucket, version = int(path.name[:2], 16), int(path.name[2:10], 16)
            if bucket not in latest or version > latest[bucket][0]:
                latest[bucket] = (version, path)
        index = {}
        for _, path in latest.values():
            data = path.read_bytes()
            header = struct.unpack_from('<I', data, 0)[0]
            size_bytes, offset_bytes, key_bytes = data[12], data[13], data[14]
            position = (8 + header + 15) & ~15
            length = struct.unpack_from('<I', data, position)[0]
            position += 8
            record = key_bytes + offset_bytes + size_bytes
            for start in range(position, position + length - record + 1, record):
                key = data[start:start + key_bytes]
                offset = int.from_bytes(data[start + key_bytes:start + key_bytes + offset_bytes], 'big')
                size = int.from_bytes(data[start + key_bytes + offset_bytes:start + record], 'little')
                index.setdefault(key, (offset >> 30, offset & 0x3FFFFFFF, size))
        return index

    @staticmethod
    def _encoding(data):
        if data[:2] != b'EN':
            raise ValueError('Unexpected encoding table')
        ckey, ekey = data[3], data[4]
        page = struct.unpack_from('>H', data, 5)[0] * 1024
        pages = struct.unpack_from('>I', data, 9)[0]
        position = 22 + struct.unpack_from('>I', data, 18)[0] + pages * (ckey + 16)
        table = {}
        for _ in range(pages):
            block, offset = data[position:position + page], 0
            position += page
            while offset + 6 + ckey <= len(block) and block[offset]:
                count = block[offset]
                table[block[offset + 6:offset + 6 + ckey]] = block[offset + 6 + ckey:offset + 6 + ckey + ekey]
                offset += 6 + ckey + count * ekey
        return table

    def is_local(self, ekey):
        return ekey[:9] in self.index

    def read_ekey(self, ekey):
        if not self.is_local(ekey):
            return self._read_cdn(ekey)
        archive, offset, size = self.index[ekey[:9]]
        handle = self._files.get(archive)
        if handle is None:
            handle = self._files[archive] = open(self.game / 'Data' / 'data' / ('data.%03d' % archive), 'rb')
        handle.seek(offset)
        return _blte(handle.read(size)[30:])

    def _download(self, key, suffix='', span=None):
        request = urllib.request.Request(f'{CDN}/data/{key[:2]}/{key[2:4]}/{key}{suffix}',
                                         headers={'User-Agent': 'casc-reader'})
        if span:
            request.add_header('Range', 'bytes=%d-%d' % span)
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()

    def _archive_index(self):
        if self._archives is None:
            self._archives = {}
            self.cache.mkdir(parents=True, exist_ok=True)
            for archive in self.cdn['archives']:
                if self.progress:
                    self.progress(file=archive + '.index')
                if len(archive) != 32 or not all(ch in '0123456789abcdef' for ch in archive):
                    raise ValueError('Invalid archive key')
                path = self.cache / (archive + '.index')
                if not path.exists():
                    data = self._download(archive, '.index')
                    if len(data) < 28 or not data[-17]:
                        raise ValueError('Invalid CDN index')
                    import tempfile
                    with tempfile.NamedTemporaryFile(dir=self.cache, delete=False) as pending:
                        pending.write(data)
                    Path(pending.name).replace(path)
                data = path.read_bytes()
                footer = data[-28:]
                block, offset_bytes, size_bytes, key_bytes = footer[11] * 1024, footer[12], footer[13], footer[14]
                record = key_bytes + size_bytes + offset_bytes
                for start in range(0, len(data) - 28, block):
                    for item in range(start, start + block - record + 1, record):
                        key = data[item:item + key_bytes]
                        if not any(key):
                            break
                        size = int.from_bytes(data[item + key_bytes:item + key_bytes + size_bytes], 'big')
                        offset = int.from_bytes(data[item + key_bytes + size_bytes:item + record], 'big')
                        self._archives[key] = (archive, offset, size)
        return self._archives

    def _read_cdn(self, ekey):
        found = self._archive_index().get(ekey)
        if found:
            archive, offset, size = found
            return _blte(self._download(archive, span=(offset, offset + size - 1)))
        return _blte(self._download(ekey.hex()))

    def root(self):
        text = self.read_ckey(bytes.fromhex(self.build['root'][0])).decode('utf-8')
        return {parts[0]: bytes.fromhex(parts[1]) for parts in (line.split('|') for line in text.splitlines()) if len(parts) > 1}

    def read_ckey(self, ckey):
        data = self.read_ekey(self.encoding[ckey])
        if hashlib.md5(data).digest() != ckey:
            raise ValueError('Content key mismatch')
        return data


def extract(game, destination, locales, cache, *, progress=None):
    storage = Storage(game, cache, progress)
    root = storage.root()
    build = storage.build['build-name'][0].removesuffix('-retail')
    index = destination / 'manifest.json'
    manifest = json.loads(index.read_text(encoding='utf-8')) if index.exists() else {}
    if manifest.get('build') != build:
        manifest = {'build': build, 'locales': {}}
    tables = {p: k for p, k in root.items() if p.lower().startswith('war3.w3mod:units/') and p.lower().endswith('.slk')}
    # Shared SLK content is identical across locale exports in this build.
    # Cache by content key within this job only and cap retained bytes.
    shared = {}
    remaining = 32 * 1024 * 1024
    for locale in locales:
        prefix = f'war3.w3mod:_locales/{locale.lower()}.w3mod:'
        strings = {p: k for p, k in root.items() if p.lower().startswith(prefix)
                   and (p.lower().endswith('strings.txt') and p.lower()[len(prefix):].startswith('units/')
                        or p.lower()[len(prefix):] == 'ui/worldeditstrings.txt')}
        if not strings:
            raise ValueError(f'No string files for {locale}')
        folder = destination / locale
        folder.mkdir(parents=True, exist_ok=True)
        files = manifest['locales'][locale] = {}
        for path, ckey in sorted({**tables, **strings}.items()):
            if progress:
                progress(file=locale + '/' + path.rsplit('/', 1)[-1])
            if ckey in shared:
                data, checksum = shared[ckey]
            else:
                data = storage.read_ckey(ckey)
                checksum = hashlib.sha256(data).hexdigest()
                if path in tables and len(data) <= remaining:
                    shared[ckey] = data, checksum
                    remaining -= len(data)
            name = path.rsplit(':', 1)[1].rsplit('/', 1)[-1]
            if Path(name).name != name or ':' in name:
                raise ValueError('Invalid table name')
            (folder / name).write_bytes(data)
            files[name] = {'path': path, 'sha256': checksum,
                           'source': 'local' if storage.is_local(storage.encoding[ckey]) else 'cdn'}
        index.write_text(json.dumps(manifest, indent=1) + '\n', encoding='utf-8')
        print(f'{locale}: {len(files)} files from build {build}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('destination', type=Path)
    parser.add_argument('--locale', action='append', default=None, help='zhCN, enUS, frFR… (repeatable; default zhCN enUS frFR)')
    parser.add_argument('--game', type=Path, default=DEFAULT_GAME)
    parser.add_argument('--cache', type=Path, default=None, help='CDN archive index cache (default <destination>/.cdn)')
    args = parser.parse_args()
    extract(args.game, args.destination, args.locale or ['zhCN', 'enUS', 'frFR'], args.cache or args.destination / '.cdn')
