"""Generate the French names and descriptions of the ID catalog (war3_id_catalog_fr.py).

Source: the folder written by tools/extract_war3_casc_strings.py, with its enUS and frFR
sub-folders. Each French text is built from the game's own frFR strings the same way as the
English text of the catalog; the English rendering is compared with the catalog to report how
faithful the method is, and a French description is kept only where the catalog has an English
one.

    python tools/generate_id_catalog_french.py <source> war3_id_catalog_fr.py
"""
from pathlib import Path
import argparse, base64, json, re, sys, zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.generate_3_catalog_translations import clean, first, slk, strings_from, values_from
from war3_id_catalog import ID_CATALOG
from war3_maps.objects import plain_text

PATTERNS = {
    'item': ('ItemStrings.txt', 'ItemSkinStrings.txt'),
    'ability': ('*AbilityStrings.txt', 'AbilitySkinStrings.txt'),
    'unit': ('*UnitStrings.txt', 'UnitSkinStrings.txt'),
    'upgrade': ('*UpgradeStrings.txt', 'UpgradeSkinStrings.txt'),
}
WORDS = {
    'zh': dict(level='等级 {0}：', max_level='最高等级：', current_level='当前等级', yes='是', no='否',
               unit='单位基础数据：', ability='技能基础效果：\n', separator='；', colon='：',
               hp='生命值', mana='魔法值', armor='护甲', speed='移动速度', range='攻击距离',
               damage='攻击力', cost='魔法消耗', cool='冷却时间（秒）', dur='持续时间（秒）',
               herodur='英雄持续时间（秒）', rng='施法距离', area='作用范围'),
    'en': dict(level='Level {0}: ', max_level='Maximum level: ', current_level='current level', yes='Yes', no='No',
               unit='Base unit data: ', ability='Base ability effect data:\n', separator='; ', colon=': ',
               hp='Hit points', mana='Mana', armor='Armor', speed='Movement speed', range='Attack range',
               damage='Attack damage', cost='Mana cost', cool='Cooldown (seconds)', dur='Duration (seconds)',
               herodur='Hero duration (seconds)', rng='Cast range', area='Area of effect'),
    'fr': dict(level='Niveau {0} : ', max_level='Niveau maximal : ', current_level='niveau actuel',
               yes='Oui', no='Non', unit='Données de base de l’unité : ',
               ability='Données d’effet de base de la compétence :\n', separator=' ; ', colon=' : ',
               hp='Points de vie', mana='Mana', armor='Armure', speed='Vitesse de déplacement',
               range='Portée d’attaque', damage='Dégâts d’attaque', cost='Coût en mana',
               cool='Temps de recharge (secondes)', dur='Durée (secondes)',
               herodur='Durée sur les héros (secondes)', rng='Portée du sort', area='Zone d’effet'),
}
CATEGORIES = {
    'Miscellaneous': 'Divers', 'Permanent': 'Permanent', 'Campaign': 'Campagne', 'Charged': 'À charges',
    'Power-up': 'Bonus', 'Purchasable': 'Achetable', 'Artifact': 'Artefact',
    'Standard Ability': 'Compétence standard', 'Item Ability': 'Compétence d’objet', 'Hero Ability': 'Compétence de héros',
    'Unit': 'Unité', 'Building': 'Bâtiment', 'Special Unit': 'Unité spéciale', 'Hero': 'Héros',
    'Night Elf': 'Elfe de la nuit', 'Human': 'Humain', 'Orc': 'Orc', 'Undead': 'Mort-vivant', 'Naga': 'Naga',
    'Other': 'Autre',
}


def text(raw, values, lang):
    words = WORDS[lang]
    result = clean(raw, values, lang).replace('%d', words['current_level'])
    result = re.sub(r'\|[Tt].*?\|[tT]', '', result)
    if lang == 'fr':
        # Values resolved from the data tables use a decimal point; French uses a comma.
        result = re.sub(r'(?<![\d.])(\d+)\.(\d+)(?![\d.])', r'\1,\2', result)
    return '' if 'TRIGSTR_' in result or result.startswith('WESTRING_') else result


def name(kind, fields, english):
    names = [plain_text(n) for n in fields.get('name', []) if n and n not in ('_', '-')]
    if not names:
        return ''
    if kind == 'upgrade':
        return ' / '.join(dict.fromkeys(names))
    for separator in (', ', ','):
        if english and separator in english and len(english.split(separator)) == len(names):
            return separator.join(names)
    return names[0]


def tooltip(kind, fields, values, lang):
    words = WORDS[lang]
    if kind == 'upgrade':
        parts = [words['level'].format(i + 1) + cleaned
                 for i, raw in enumerate(first(fields, 'ubertip', 'tip')) if (cleaned := text(raw, values, lang))]
        return parts
    keys = ('researchubertip', 'ubertip', 'description') if kind == 'ability' else ('ubertip', 'description')
    levels = [text(raw, values, lang) for raw in first(fields, *keys)]
    levels = [level for level in levels if level]
    if len(levels) > 1:
        return ['\n\n'.join(words['level'].format(i + 1) + level for i, level in enumerate(levels))]
    return levels


def data_summary(kind, record, metadata, labels, lang):
    words = WORDS[lang]
    if not record:
        return ''
    if kind == 'unit':
        values = []
        for field, key in (('HP', 'hp'), ('manaN', 'mana'), ('def', 'armor'), ('spd', 'speed'), ('rangeN1', 'range')):
            value = record.get(field, '').strip()
            if value and value not in ('-', '_'):
                values.append(words[key] + words['colon'] + value)
        low, high = record.get('mindmg1', '').strip(), record.get('maxdmg1', '').strip()
        if low not in ('', '-', '_') and high not in ('', '-', '_'):
            values.append(words['damage'] + words['colon'] + low + '–' + high)
        return words['unit'] + words['separator'].join(values) if values else ''
    if kind != 'ability':
        return ''
    effect = record.get('code', '')
    specific = []
    for meta in metadata:
        if meta.get('field') != 'Data' or effect not in meta.get('useSpecific', '').split(',') \
                or meta.get('type') not in ('int', 'real', 'unreal', 'bool'):
            continue
        try:
            letter = chr(64 + int(meta['data']))
        except (ValueError, KeyError):
            continue
        label = labels.get(meta.get('displayName', ''), '')
        if label and not label.startswith('WESTRING_'):
            specific.append((meta, letter, label))
    output = []
    try:
        levels = min(100, int(record.get('levels', '1')))
    except ValueError:
        levels = 1
    for level in range(1, levels + 1):
        line = []
        for meta, letter, label in specific:
            value = record.get('Data' + letter + str(level), '').strip()
            if value in ('', '-', '_'):
                continue
            if meta['type'] == 'bool':
                value = words['yes'] if value == '1' else words['no']
            line.append(label + words['colon'] + value)
        for field, key in (('Cost', 'cost'), ('Cool', 'cool'), ('Dur', 'dur'), ('HeroDur', 'herodur'),
                           ('Rng', 'rng'), ('Area', 'area')):
            value = record.get(field + str(level), '').strip()
            if value not in ('', '-', '_', '0'):
                line.append(words[key] + words['colon'] + value)
        if line:
            output.append(words['level'].format(level) + words['separator'].join(line))
    return words['ability'] + '\n'.join(output) if output else ''


def world_edit_labels(folder):
    labels = {}
    for path in (folder / 'WorldEditStrings.txt',):
        section = None
        for line in path.read_text(encoding='utf-8-sig', errors='replace').splitlines():
            line = line.strip()
            if line.startswith('[') and line.endswith(']'):
                section = line[1:-1]
            elif section == 'WorldEditStrings' and '=' in line:
                key, value = line.split('=', 1)
                labels[key.strip()] = value.strip().strip('"')
    return labels


def render(folder, lang):
    values = values_from(folder)
    metadata = slk(folder / 'AbilityMetaData.slk')
    labels = world_edit_labels(folder)
    output = {}
    for kind, entries in ID_CATALOG.items():
        strings = {}
        for pattern in PATTERNS[kind]:
            for code, fields in strings_from(folder, pattern).items():
                row = strings.setdefault(code, {})
                for key, value in fields.items():
                    row.setdefault(key, value)
        rows = output[kind] = {}
        for entry in entries:
            fields = strings.get(entry.rawcode, {})
            parts = tooltip(kind, fields, values, lang)
            description = '\n'.join(parts) if parts else data_summary(kind, values.get(entry.rawcode), metadata, labels, lang)
            rows[entry.rawcode] = (name(kind, fields, entry.name_en), description)
    return output


def generate(source, destination):
    build = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))['build']
    english, french = render(source / 'enUS', 'en'), render(source / 'frFR', 'fr')
    upgrades = {row['upgradeid']: row.get('maxlevel', '1') for row in slk(source / 'frFR' / 'UpgradeData.slk')}
    data = {}
    for kind, entries in ID_CATALOG.items():
        same_name = same_text = 0
        rows = data[kind] = {}
        for entry in entries:
            name_en, text_en = english[kind][entry.rawcode]
            name_fr, text_fr = french[kind][entry.rawcode]
            if kind == 'upgrade':
                text_en += '\n' + WORDS['en']['max_level'] + upgrades.get(entry.rawcode, '1')
                text_fr += '\n' + WORDS['fr']['max_level'] + upgrades.get(entry.rawcode, '1')
            same_name += name_en == entry.name_en
            same_text += text_en.strip() == entry.description_en.strip()
            if not entry.description_en:
                text_fr = ''
            if name_fr or text_fr:
                rows[entry.rawcode] = [name_fr, text_fr.strip()]
        print(f'{kind}: {len(entries)} entries, French {len(rows)}; English rendering matches the catalog '
              f'for {same_name} names and {same_text} descriptions')
    encoded = base64.b85encode(zlib.compress(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode(), 9)).decode()
    chunks = '\r\n'.join('    ' + repr(encoded[i:i + 100]) for i in range(0, len(encoded), 100))
    module = '\r\n'.join([
        f'"""French names and descriptions of the ID catalog, from Warcraft III {build} frFR strings.',
        '',
        'Generated by tools/generate_id_catalog_french.py; runtime uses no local game files.',
        '"""',
        'import base64, json, zlib',
        'from functools import lru_cache',
        '',
        f"SOURCE = 'Données de base de Warcraft III {build}'",
        '# French catalog categories, keyed by the English category of war3_id_catalog.',
        'CATEGORIES = ' + repr(CATEGORIES),
        '_DATA = (',
        chunks,
        ')',
        '',
        '',
        '@lru_cache(1)',
        'def _entries():',
        "    return json.loads(zlib.decompress(base64.b85decode(''.join(_DATA))).decode('utf-8'))",
        '',
        '',
        'def french_entry(kind, rawcode):',
        '    """French (name, description) of a catalog entry; empty strings when the game has none."""',
        "    name, description = _entries().get(kind, {}).get(rawcode, ('', ''))",
        '    return name, description',
        '',
    ])
    destination.write_text(module, encoding='utf-8', newline='')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    generate(args.source, args.destination)
