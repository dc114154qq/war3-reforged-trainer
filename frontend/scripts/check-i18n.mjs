// Fails when a literal passed to t('…') in src/app has no English or no French translation,
// in either src/app/i18n/<lang>/*.ts (new text) or the 2.1.22 tables (src/lib/ui_text.ts for
// English, src/lib/ui_text_fr.ts for French). Node 24 strips the TypeScript annotations of
// those files on import. Also fails when two files of one language translate the same key
// differently, and when a French table has a key that the English tables lack.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = resolve(fileURLToPath(new URL('..', import.meta.url)))
const conflicts = []

async function loadTables(lang) {
  const merged = {}
  const from = {}
  const dir = resolve(root, 'src/app/i18n', lang)
  for (const name of readdirSync(dir).filter(n => n.endsWith('.ts'))) {
    const table = (await import(pathToFileURL(join(dir, name)).href)).default
    // The tables merge into one, so a key translated differently in two files would silently
    // take whichever file loads last.
    for (const [key, value] of Object.entries(table)) {
      if (key in merged && merged[key] !== value) conflicts.push(`${lang}: ${key}: ${from[key]} “${merged[key]}” vs ${name} “${value}”`)
      merged[key] = value
      from[key] = name
    }
  }
  return merged
}

const EN = await loadTables('en')
const FR = await loadTables('fr')
const { UI_EN } = await import(new URL('../src/lib/ui_text.ts', import.meta.url))
const { UI_FR } = await import(new URL('../src/lib/ui_text_fr.ts', import.meta.url))

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) yield* files(path)
    else if (/\.tsx?$/.test(name)) yield path
  }
}

// t('…'), tr('…') and t("…") with a plain literal; dynamic arguments are not checked.
const CALL = /\b(?:t|tr)\(\s*(['"])((?:(?!\1)[^\\]|\\.)*)\1\s*\)/g
const missing = { en: [], fr: [] }
let count = 0
for (const path of files(resolve(root, 'src/app'))) {
  if (path.includes(join('i18n', 'en')) || path.includes(join('i18n', 'fr'))) continue
  const text = readFileSync(path, 'utf8')
  for (const m of text.matchAll(CALL)) {
    count++
    const key = m[2].trim()
    const where = () => `${relative(root, path)}:${text.slice(0, m.index).split('\n').length}  ${key}`
    if (!(key in EN) && !(key in UI_EN)) missing.en.push(where())
    if (!(key in FR) && !(key in UI_FR)) missing.fr.push(where())
  }
}

// A French entry without an English one is a typo in the key or a leftover.
const orphans = [
  ...Object.keys(FR).filter(key => !(key in EN)).map(key => `src/app/i18n/fr: ${key}`),
  ...Object.keys(UI_FR).filter(key => !(key in UI_EN)).map(key => `src/lib/ui_text_fr.ts: ${key}`),
]

let failed = false
if (conflicts.length) {
  console.error(`${conflicts.length} key(s) translated differently in two files:\n${conflicts.join('\n')}`)
  failed = true
}
for (const [lang, name] of [['en', 'English'], ['fr', 'French']]) {
  if (missing[lang].length) {
    console.error(`${missing[lang].length} string(s) without ${name}:\n${missing[lang].join('\n')}`)
    failed = true
  }
}
if (orphans.length) {
  console.error(`${orphans.length} French key(s) with no English counterpart:\n${orphans.join('\n')}`)
  failed = true
}
if (failed) process.exit(1)
console.log(`i18n ok (${count} literal strings, English and French)`)
