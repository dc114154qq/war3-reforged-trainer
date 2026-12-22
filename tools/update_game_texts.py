"""Regenerate every catalog built from the game's own data files, from the installed game build.

Extracts the string files and base tables of the installed Warcraft III with
tools/extract_war3_casc_strings.py (locales that are not installed come from Blizzard's CDN for
the same build), then runs each generator on them:

    war3_map_catalog_reference.py      tools/generate_map_catalog_reference.py
    war3_upgrade_catalog.py            tools/generate_upgrade_catalog.py
    war3_id_descriptions.py            tools/generate_war3_id_descriptions.py
    war3_3_catalog_translations.py     tools/generate_3_catalog_translations.py
    war3_id_catalog_fr.py             tools/generate_id_catalog_french.py

Run from the repository root, after the game has been updated by the Battle.net launcher:

    python tools/update_game_texts.py
    python tools/update_game_texts.py --source <folder>   # reuse an earlier extraction

The generated modules are rewritten in place; review them with git diff. Generator reports
(audits) are written next to the extracted files. Rawcodes added by a new build are not added to
the 3.0 equipment and hero skill catalogs, which stay maintained by hand.
"""
from pathlib import Path
import argparse, importlib, json, sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.extract_war3_casc_strings import DEFAULT_GAME, extract
from tools.generate_3_catalog_translations import LOCALES


def update(source, game, extract_files=True):
    locales = ['zhCN', *LOCALES]
    if extract_files:
        extract(game, source, locales, source / '.cdn')
    build = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))['build']
    audits = source / 'audit'
    audits.mkdir(exist_ok=True)
    steps = (
        ('war3_map_catalog_reference', 'generate_map_catalog_reference', ()),
        ('war3_upgrade_catalog', 'generate_upgrade_catalog', (audits / 'upgrade_catalog.json',)),
        ('war3_id_descriptions', 'generate_war3_id_descriptions', (audits / 'id_descriptions.json',)),
        ('war3_3_catalog_translations', 'generate_3_catalog_translations', ()),
        ('war3_id_catalog_fr', 'generate_id_catalog_french', ()),
    )
    previous = importlib.import_module('war3_3_catalog_translations').SOURCE_GAME_BUILD
    print(f'Catalogs built from {previous}; regenerating them from {build}.')
    # Finish and validate every generator before replacing any catalog.
    with TemporaryDirectory(dir=ROOT) as temporary:
        for module, generator, extra in steps:
            print(f'== {module}.py')
            path = Path(temporary) / f'{module}.py'
            importlib.import_module(f'tools.{generator}').generate(source, path, *extra)
            compile(path.read_bytes(), str(path), 'exec')
        for module, _, _ in steps:
            path = Path(temporary) / f'{module}.py'
            path.replace(ROOT / path.name)
    print(f'Done: catalogs regenerated from Warcraft III {build}; review the changes with git diff.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--source', type=Path, default=ROOT / 'build' / 'game-texts',
                        help='folder of the extracted files (default build/game-texts)')
    parser.add_argument('--game', type=Path, default=DEFAULT_GAME)
    parser.add_argument('--no-extract', action='store_true', help='reuse the files already in --source')
    args = parser.parse_args()
    update(args.source, args.game, not args.no_extract)
