import { useEffect } from 'react'
import { create } from 'zustand'
import { api } from '../../lib/api'
import { pickName } from '../i18n'
import { useSystem } from './system'
import type { UiLanguage } from '../../lib/types'

type Kind = 'item' | 'ability' | 'unit' | 'upgrade'
/** fr is present once a lookup ran with the interface in French ('' when the game has none). */
interface Name { zh: string; en: string; fr?: string }

interface CatalogNames {
  /** Keyed "kind:code"; null while looking up or when the catalogue has no entry. */
  names: Record<string, Name | null>
  lookup(kind: Kind, code: string, language: UiLanguage): void
}

/** Lookups under way, keyed "kind:code:french". */
const pending = new Set<string>()

/** Display names from the bundled ID catalogue, looked up once per rawcode. */
export const useCatalogNames = create<CatalogNames>()((set, get) => ({
  names: {},
  lookup(kind, code, language) {
    const key = `${kind}:${code}`
    const known = get().names[key]
    const french = language === 'fr'
    // French names come only with a French lookup, so a lookup made in another language,
    // finished or still running, is redone once in French.
    if (pending.has(`${key}:${french}`)) return
    if (key in get().names && !(french && known?.fr === undefined)) return
    pending.add(`${key}:${french}`)
    if (!known) set(st => ({ names: { ...st.names, [key]: null } }))
    void api.searchIdCatalog(kind, code).then(data => {
      const row = data?.rows?.find(r => r.rawcode === code)
      if (!row) return
      set(st => {
        // A non-French answer arriving last keeps the French name already found.
        const fr = french ? row.name_fr ?? '' : st.names[key]?.fr
        return { names: { ...st.names, [key]: { zh: row.name_zh, en: row.name_en, ...(fr === undefined ? {} : { fr }) } } }
      })
    }).catch(() => {}).finally(() => pending.delete(`${key}:${french}`))
  },
}))

const isCode = (code: string | null | undefined): code is string => !!code && /^[A-Za-z0-9]{4}$/.test(code)

/** The catalogue name of a rawcode in the current language, or null if unknown. */
export function useCatalogName(kind: Kind, code: string | null | undefined): string | null {
  const name = useCatalogNames(st => (isCode(code) ? st.names[`${kind}:${code}`] : null))
  const language = useSystem(st => st.status.language)
  useEffect(() => { if (isCode(code)) useCatalogNames.getState().lookup(kind, code, language) }, [kind, code, language])
  return pickName(name, language) || null
}

/** Names for many rawcodes at once (inventory grids); unknown codes map to undefined. */
export function useCatalogNameMap(kind: Kind, codes: string[]): Record<string, string | undefined> {
  const names = useCatalogNames(st => st.names)
  const language = useSystem(st => st.status.language)
  const list = codes.filter(isCode).join(',')
  useEffect(() => {
    for (const code of list.split(',')) if (code) useCatalogNames.getState().lookup(kind, code, language)
  }, [kind, list, language])
  const out: Record<string, string | undefined> = {}
  for (const code of codes) {
    const name = names[`${kind}:${code}`]
    out[code] = pickName(name, language)
  }
  return out
}
