import { UI_EN, translateDynamic } from '../../lib/ui_text'
import { UI_FR, translateDynamicFr } from '../../lib/ui_text_fr'
import type { UiLanguage } from '../../lib/types'
import { useSystem } from '../state/system'

type Lang = UiLanguage

// Tables, one file per area in ./en and ./fr (shell.ts, battle.ts, …), merged at build time.
// Strings the 2.1.22 panels already had stay in src/lib/ui_text.ts (UI_EN) and
// src/lib/ui_text_fr.ts (UI_FR); backend messages come from set_ui_language.
// scripts/check-i18n.mjs checks every literal passed to t() in both languages.
const merge = (modules: Record<string, { default: Record<string, string> }>): Record<string, string> =>
  Object.assign({}, ...Object.values(modules).map(m => m.default))
export const EN: Record<string, string> = merge(import.meta.glob('./en/*.ts', { eager: true }))
export const FR: Record<string, string> = merge(import.meta.glob('./fr/*.ts', { eager: true }))

/**
 * Translate a Chinese source string. Chinese is the key, as in 2.1.22, so backend messages
 * (status text, errors) translate through the same lookup as shell labels. The backend table
 * already holds the best text for the language (French, else English). French falls back to
 * English before Chinese; the Chinese text is returned only when no translation exists.
 */
export function translate(text: string, lang: Lang, backend: Record<string, string>): string {
  if (lang === 'zh' || !text) return text
  const key = text.trim()
  const french = lang === 'fr' ? FR[key] ?? UI_FR[key] ?? translateDynamicFr(key) : undefined
  const hit = french ?? (lang === 'fr' ? backend[key] : undefined) ?? EN[key] ?? UI_EN[key] ?? backend[key] ?? translateDynamic(key)
  return hit === undefined ? text : text.replace(key, hit)
}

/** The name of a game object in the interface language: French, then English, then Chinese. */
export function pickName(name: { zh?: string; en?: string; fr?: string } | null | undefined, lang: Lang): string | undefined {
  if (!name) return undefined
  if (lang === 'zh') return name.zh || undefined
  return (lang === 'fr' ? name.fr : undefined) || name.en || name.zh || undefined
}

/** Translation function bound to the current language; re-renders when the language changes. */
export function useT() {
  const lang = useSystem(st => st.status.language)
  const backend = useSystem(st => st.translations)
  return (text: string) => translate(text, lang, backend)
}

/** For non-React code (store actions, announcements). */
export function t(text: string): string {
  const { status, translations } = useSystem.getState()
  return translate(text, status.language, translations)
}

/** A heading in sentence case: categories such as « héros » are lower-case words in the tables. */
export function heading(text: string): string {
  return text.charAt(0).toLocaleUpperCase() + text.slice(1)
}

/** Put values into a translated template, e.g. fill(t(template), { n: 3 }); each language keeps its own word order. */
export function fill(template: string, vars: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m))
}
