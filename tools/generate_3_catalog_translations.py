"""Generate English and French texts for the 3.0 equipment, hero skill and talent tree catalogs.

Source: the folder written by tools/extract_war3_casc_strings.py (one sub-folder per locale).
Names and tooltips come from the game's own localized string files, keyed by the same rawcodes
as war3_new_equipment_catalog.py and war3_hero_skill_catalog.py; <Code,Field> references are
resolved from the build's base SLK tables, as the Chinese catalogs are.

    python tools/generate_3_catalog_translations.py <source> war3_3_catalog_translations.py
    python tools/generate_3_catalog_translations.py <source> --compare-zh

--compare-zh renders the Chinese texts the same way and reports how many differ from the
existing catalogs, to check the method without writing anything.
"""
from pathlib import Path
from decimal import Decimal, InvalidOperation
import argparse, json, re, sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from war3_maps.objects import profile
from war3_new_equipment_catalog import EQUIPMENT
from war3_hero_skill_catalog import HEROES, SKILLS
from war3_adapter.extension_catalog import TALENT_CONTROLLERS

LOCALES = {'enUS': 'en', 'frFR': 'fr'}
# Talent controllers of the official backpacks (war3_3_extension_catalog.py) and the hero each one
# belongs to; the game data has no direct link, the Chinese labels name race and hero.
TALENT_TREE_HEROES = {'AThg': 'Hctr', 'AThl': 'Hctl', 'AThi': 'Hjsm', 'ATug': 'Ugrk', 'ATua': 'Uany', 'ATul': 'Hleo'}
TALENT_TREE_RACES = {'ATh': 'human', 'ATu': 'undead'}
UNRESOLVED = {'zh': '（数值见游戏内）', 'en': '(see in game)', 'fr': '(voir en jeu)'}
REFERENCE = re.compile(r'<([^,<>]+),([^,<>]+)(,[%.])?>')
TABLES = ('AbilityData.slk', 'AbilityBuffData.slk', 'ItemData.slk', 'UnitBalance.slk', 'UnitData.slk',
          'UnitWeapons.slk', 'UpgradeData.slk')


def slk(path):
    """Rows of a SYLK table as dictionaries keyed by the header row."""
    cells, x, y = {}, 0, 0
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if not line.startswith(('C;', 'F;')):
            continue
        value = None
        for part in line.split(';')[1:]:
            if part[:1] == 'X':
                x = int(part[1:])
            elif part[:1] == 'Y':
                y = int(part[1:])
            elif part[:1] == 'K':
                value = part[1:]
        if line.startswith('C;') and value is not None:
            cells[(y, x)] = value[1:-1] if value.startswith('"') and value.endswith('"') else value
    header = {col: name for (row, col), name in cells.items() if row == 1}
    rows = {}
    for (row, col), value in cells.items():
        if row > 1 and col in header:
            rows.setdefault(row, {})[header[col]] = value
    return [rows[r] for r in sorted(rows)]


def values_from(folder):
    result = {}
    for name in TABLES:
        for row in slk(folder / name):
            key = row.get('alias') or next(iter(row.values()), '')
            if len(key) == 4:
                result.setdefault(key, {}).update(row)
    return result


def strings_from(folder, pattern):
    result = {}
    for path in sorted(folder.glob(pattern)):
        for code, fields in profile(path.read_bytes()).items():
            result.setdefault(code, {}).update(fields)
    return result


def clean(raw, values, lang):
    def reference(match):
        code, field, modifier = match.groups()
        record = values.get(code, {})
        value = record.get(field)
        if value is None:
            value = {k.casefold(): v for k, v in record.items()}.get(field.casefold())
        if value is None:
            return UNRESOLVED[lang]
        try:
            number = Decimal(value) * (100 if modifier == ',%' else 1)
            return format(number.quantize(Decimal('.000001')).normalize(), 'f')
        except InvalidOperation:
            return value
    text = REFERENCE.sub(reference, raw)
    text = re.sub(r'\|[cC][0-9a-fA-F]{8}|\|[rR]', '', text).replace('|n', '\n').replace('|N', '\n')
    return re.sub(r'[ \t]+\n', '\n', text).strip('" \n\t')


def first(fields, *keys):
    for key in keys:
        value = [v for v in fields.get(key, []) if v and v not in ('_', '-')]
        if value:
            return value
    return []


def render(folder, lang):
    values = values_from(folder)
    items = strings_from(folder, 'ItemStrings.txt')
    abilities = strings_from(folder, '*AbilityStrings.txt')
    units = strings_from(folder, '*UnitStrings.txt')
    editor = strings_from(folder, 'WorldEditStrings.txt').get('WorldEditStrings', {})
    equipment, skills, heroes, talent_trees, missing = {}, {}, {}, {}, []

    def race_label(race):
        # The in-game race label; the editor's WESTRING_RACE_* is not translated in every locale.
        return editor.get('westring_loadscreen_crest_race_' + race, [race.title()])[0]

    for row in EQUIPMENT:
        fields = items.get(row['code'], {})
        name = first(fields, 'name')
        if not name:
            missing.append('item ' + row['code'])
            continue
        tip = first(fields, 'ubertip', 'description')
        equipment[row['code']] = {'name': clean(name[0], values, lang),
                                  'description': clean(tip[0], values, lang) if tip else ''}
    for row in SKILLS:
        fields = abilities.get(row['code'], {})
        name = first(fields, 'name')
        if not name:
            missing.append('ability ' + row['code'])
            continue
        tip = first(fields, 'researchubertip')
        description = clean(tip[0], values, lang) if tip else '\n\n'.join(clean(t, values, lang) for t in first(fields, 'ubertip'))
        skills[row['code']] = {'name': clean(name[0], values, lang), 'description': description}
    names = {}
    for code, _ in HEROES:
        # A hero's own name (Propernames) rather than its class name (Name).
        name = first(units.get(code, {}), 'propernames', 'name')
        if not name:
            missing.append('unit ' + code)
            continue
        names[code] = clean(name[0], values, lang)
    for code, name in names.items():
        # Two heroes share a name (Garek, human and undead): add the race, as the Chinese list does.
        if list(names.values()).count(name) > 1:
            label = race_label(values.get(code, {}).get('race', '').casefold())
            name = f'{name} ({label})' if lang != 'zh' else f'{name}（{label}）'
        heroes[code] = name
    for controller, unit in TALENT_TREE_HEROES.items():
        name = first(units.get(unit, {}), 'propernames', 'name')
        if not name:
            missing.append('unit ' + unit)
            continue
        race = race_label(TALENT_TREE_RACES[controller[:3]])
        talent_trees[controller] = f'{clean(name[0], values, lang)}（{race}）' if lang == 'zh' else f'{clean(name[0], values, lang)} ({race})'
    talents = {}
    for _controller, (_name, tiers) in TALENT_CONTROLLERS.items():
        for code in (choice for tier in tiers for choice in tier):
            fields = abilities.get(code, {})
            name = first(fields, 'name')
            if not name:
                missing.append('talent ' + code)
                continue
            tip = first(fields, 'ubertip', 'tip')
            talents[code] = {'name': clean(name[0], values, lang), 'description': clean(tip[0], values, lang) if tip else ''}
    return {'equipment': equipment, 'skills': skills, 'heroes': heroes, 'talent_trees': talent_trees,
            'talents': talents}, missing


def compare_zh(source):
    data, missing = render(source / 'zhCN', 'zh')
    report = {'missing': missing, 'equipment': [0, 0, 0], 'skills': [0, 0, 0]}
    for kind, rows in (('equipment', EQUIPMENT), ('skills', SKILLS)):
        for row in rows:
            got = data[kind].get(row['code'])
            if got is None:
                continue
            report[kind][0] += got['name'] == row['name']
            report[kind][1] += got['description'] == row['description']
            report[kind][2] += 1
    for code, name in HEROES:
        print('hero', code, name, '->', data['heroes'].get(code))
    print(json.dumps(report, ensure_ascii=False))


def generate(source, destination):
    output, gaps = {}, {}
    manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    build = manifest['build']
    # Chinese is rendered too, for talent names only: the other Chinese catalogs are maintained upstream.
    for locale, lang in {'zhCN': 'zh', **LOCALES}.items():
        if locale not in manifest['locales']:
            raise ValueError(f'{locale} is missing from {source}; extract it with tools/extract_war3_casc_strings.py')
        output[lang], gaps[lang] = render(source / locale, lang)
        output[lang]['sha256'] = {name: entry['sha256'] for name, entry in sorted(manifest['locales'][locale].items())
                                  if name.endswith('Strings.txt') or name in TABLES}
    lines = [
        f'"""English and French texts of the 3.0 equipment, hero skill and talent tree catalogs, keyed by rawcode.',
        '',
        'TALENTS (names and tooltips of the official talent choices) also has Chinese.',
        f'Generated by tools/generate_3_catalog_translations.py from the Warcraft III {build} string files;',
        'do not edit by hand."""',
        '',
        f'SOURCE_GAME_BUILD = {build!r}',
        'SOURCE_SHA256 = ' + repr({lang: output[lang].pop('sha256') for lang in output}),
    ]
    for key, kind in (('EQUIPMENT', 'equipment'), ('SKILLS', 'skills'), ('HEROES', 'heroes'),
                      ('TALENT_TREES', 'talent_trees'), ('TALENTS', 'talents')):
        lines.append(f'{key} = {{')
        for lang in (output if kind == 'talents' else LOCALES.values()):
            lines.append(f'    {lang!r}: {{')
            for code, entry in output[lang][kind].items():
                lines.append(f'        {code!r}: {entry!r},')
            lines.append('    },')
        lines.append('}')
    destination.write_text('\r\n'.join(lines) + '\r\n', encoding='utf-8', newline='')
    for lang, missing in gaps.items():
        print(f'{lang}: {len(output[lang]["equipment"])} equipment, {len(output[lang]["skills"])} skills, '
              f'{len(output[lang]["heroes"])} heroes, {len(output[lang]["talents"])} talents; missing: {missing or "none"}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path, nargs='?')
    parser.add_argument('--compare-zh', action='store_true')
    args = parser.parse_args()
    if args.compare_zh:
        compare_zh(args.source)
    elif args.destination:
        generate(args.source, args.destination)
    else:
        parser.error('destination or --compare-zh is required')
