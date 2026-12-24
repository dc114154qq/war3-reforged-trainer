"""Extract game tables in a worker. Only validated text is applied to the local Codex."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import uuid

from tools.extract_war3_casc_strings import extract
from tools.generate_3_catalog_translations import render as render_equipment
from tools.generate_id_catalog_french import render as render_ids

LOCALES = {'zhCN': 'zh', 'enUS': 'en', 'frFR': 'fr'}


def read_catalog(path):
    try:
        if path.stat().st_size > 64 * 1024 * 1024:
            return {}
        data = json.loads(path.read_text(encoding='utf8'))
        if not isinstance(data, dict) or not data.keys() <= set(LOCALES.values()):
            return {}
        for catalog in data.values():
            if not isinstance(catalog['build'], str):
                return {}
            for kind in ('item', 'unit', 'ability', 'upgrade'):
                for pair in catalog['ids'][kind].values():
                    if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) for v in pair):
                        return {}
            if not all(isinstance(name, str) for name in catalog['heroes'].values()):
                return {}
            for key in ('equipment', 'skills', 'talents'):
                for row in catalog[key].values():
                    if not row.keys() <= {'name', 'description'} or not all(isinstance(v, str) for v in row.values()):
                        return {}
        return data
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return {}


class GameTexts:
    def __init__(self, launch):
        root = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local')
        self.path = root / 'War3Trainer' / 'catalog' / 'texts.json'
        self.active = read_catalog(self.path)
        self.launch = launch
        self.lock = threading.RLock()
        self.state = dict(status='idle', jobId='')
        self.pending = None

    def snapshot(self):
        with self.lock:
            active = {key: row['build'] for key, row in self.active.items()}
            return dict(self.state, active=active)

    def cancel(self):
        with self.lock:
            if self.state['status'] == 'running':
                self.state['status'] = 'cancelling'
        return self.snapshot()

    def progress(self, **details):
        with self.lock:
            if self.state['status'] == 'cancelling':
                raise InterruptedError
            self.state.update(details)

    def start(self, game, output, locale):
        if locale not in (*LOCALES, 'all') or not game.strip() or not output.strip():
            raise ValueError('Choose the game folder, destination and language.')
        game = Path(game.strip().strip('"')).resolve()
        output = Path(output.strip().strip('"')).resolve()
        if game.name in ('_retail_', 'x86_64'):
            game = next((p for p in game.parents if (p / '.build.info').is_file()), game)
        with self.lock:
            if self.state['status'] in ('running', 'cancelling'):
                return self.snapshot()
            self.pending = None
            self.state = dict(status='running', jobId=uuid.uuid4().hex, file='', locale=locale)
            try:
                self.launch(lambda: self.run(game, output, locale), 'game-texts')
            except Exception:
                self.state['status'] = 'failed'
                raise
            return self.snapshot()

    def run(self, game, output, locale):
        temp = None
        try:
            if not (game / '.build.info').is_file() or not (game / 'Data/data').is_dir():
                self.progress(status='failed', issue='game')
                return
            if output.is_relative_to(game) or not output.is_dir():
                self.progress(status='failed', issue='output')
                return
            temp = Path(tempfile.mkdtemp(prefix='.war3-', dir=output))
            locales = list(LOCALES) if locale == 'all' else [locale]
            extract(game, temp, locales, self.path.parent / 'cdn', progress=self.progress)
            manifest = json.loads((temp / 'manifest.json').read_text(encoding='utf8'))
            build = manifest['build']
            catalogs = {}
            for key in locales:
                self.progress(file=key, rendering=True)
                lang = LOCALES[key]
                tables, missing = render_equipment(temp / key, lang)
                ids = render_ids(temp / key, lang)
                if not tables['equipment'] or not tables['skills'] or not tables['heroes']:
                    raise ValueError('Incomplete game tables')
                catalogs[lang] = dict(tables, ids=ids, build=build)
            data = temp / 'catalog.json'
            data.write_text(json.dumps(catalogs, ensure_ascii=False, indent=2), encoding='utf8')
            catalogs = read_catalog(data)
            if not catalogs:
                raise ValueError('Invalid catalog data')
            with self.lock:
                self.progress()
                destination = output / ('War3-' + self.state['jobId'][:10])
                temp.rename(destination)
                temp = None
                self.pending = catalogs
                self.state.update(status='succeeded', build=build, path=str(destination),
                                  count=sum(len(files) for files in manifest['locales'].values()))
        except InterruptedError:
            with self.lock:
                self.state.update(status='cancelled')
        except Exception as exc:
            with self.lock:
                self.state.update(status='failed', error=str(exc))
        finally:
            if temp is not None:
                shutil.rmtree(temp, ignore_errors=True)

    def apply(self, job_id, restore):
        with self.lock:
            if self.state['status'] in ('running', 'cancelling'):
                raise RuntimeError('Extraction is running')
            if restore:
                self.path.unlink(missing_ok=True)
                self.active = {}
            else:
                if not self.pending or self.state['jobId'] != job_id:
                    raise ValueError('Extract the game data again.')
                updated = {**self.active, **self.pending}
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temp = self.path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
                try:
                    temp.write_text(json.dumps(updated, ensure_ascii=False), encoding='utf8')
                    if not read_catalog(temp):
                        raise ValueError('Invalid catalog data')
                    temp.replace(self.path)
                finally:
                    temp.unlink(missing_ok=True)
                self.active = updated
            return self.snapshot()
