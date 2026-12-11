import { useViewState, optionalText } from '../../state/viewMemory'
import { useState } from 'react'
import { Button, PillGroup, TextField } from '../../../ds'
import { api } from '../../../lib/api'
import type { CatalogItemRow, UiLanguage } from '../../../lib/types'
import { useSystem } from '../../state/system'
import { useCommandCard } from '../../state/commands'
import { fill, useT } from '../../i18n'
import { DataTable } from '../common/DataTable'
import { CodexLayout, Count, Fact, GiveButton, SheetActions, SheetHead, SheetText, SpawnButton, TechButton, copyCode, useDebounced, useSearch } from './Codex'
import s from './CatalogPage.module.css'

export type CatalogKind = 'item' | 'ability' | 'unit' | 'upgrade'

const KINDS: { value: CatalogKind; label: string }[] = [
  { value: 'item', label: '物品' }, { value: 'ability', label: '技能' }, { value: 'unit', label: '单位' }, { value: 'upgrade', label: '科技' },
]

const KIND_STORAGE = 'war3-catalog-kind'

/** The entry name in the interface language, falling back to English, then Chinese. */
function entryName(r: CatalogItemRow, language: UiLanguage): string {
  if (language === 'zh') return r.name_zh || r.name_en
  return (language === 'fr' && r.name_fr) || r.name_en || r.name_zh
}

/** ID lookup in the bundled catalogue, including the technology directory. */
export function CatalogSearch({ initialKind }: { initialKind: CatalogKind }) {
  const t = useT()
  const language = useSystem(st => st.status.language)
  const [kind, setKind] = useState<CatalogKind>(() => {
    try {
      const saved = localStorage.getItem(KIND_STORAGE)
      return KINDS.find(k => k.value === saved)?.value ?? initialKind
    } catch { return initialKind }
  })
  const [query, setQuery] = useViewState('catalog.query', '')
  const [selected, setSelected] = useViewState<string | null>('catalog.selected', null, optionalText)
  const settled = useDebounced(query)
  const { data, loading } = useSearch(() => api.searchIdCatalog(kind, settled), [kind, settled])
  const rows = data?.rows ?? []
  const entry = rows.find(r => r.rawcode === selected) ?? null
  const changeKind = (next: CatalogKind) => {
    setKind(next); setSelected(null)
    try { localStorage.setItem(KIND_STORAGE, next) } catch { /* storage unavailable */ }
  }

  useCommandCard([
    { key: 'Q', icon: 'catalog', title: t('物品'), description: t('切换到物品目录。'), active: kind === 'item', onPress: () => changeKind('item') },
    { key: 'W', icon: 'hero-skill', title: t('技能'), description: t('切换到技能目录。'), active: kind === 'ability', onPress: () => changeKind('ability') },
    { key: 'E', icon: 'unit-hero', title: t('单位'), description: t('切换到单位目录。'), active: kind === 'unit', onPress: () => changeKind('unit') },
    { key: 'R', icon: 'upgrade-catalog', title: t('科技'), description: t('切换到科技目录。'), active: kind === 'upgrade', onPress: () => changeKind('upgrade') },
    { key: 'A', icon: 'copy', title: t('复制代码'), description: t('复制选中条目的四字符代码。'), disabled: !entry, onPress: () => entry && void copyCode(entry.rawcode) },
  ])

  return (
    <CodexLayout
      toolbar={<>
        <PillGroup<CatalogKind> label={t('目录')} value={kind} onChange={changeKind} options={KINDS.map(k => ({ value: k.value, label: t(k.label) }))} />
        <TextField
          variant="search"
          className={s.search}
          aria-label={t('搜索目录')}
          placeholder={t('代码、中文名、英文名、分类或效果')}
          value={query}
          onChange={e => setQuery(e.target.value)}
        />
        <Count match={data?.matchCount ?? 0} total={data?.totalCount ?? 0} shown={rows.length} loading={loading} />
      </>}
      list={
        <DataTable<CatalogItemRow>
          label={t('目录条目')}
          fill
          rows={rows}
          rowKey={r => r.rawcode}
          selected={selected}
          onSelect={r => setSelected(r.rawcode)}
          empty={loading ? t('正在检索…') : t('没有匹配的条目。换个更通用的词试试，例如“骑士”“光环”“Paladin”或四字符代码。')}
          columns={[
            { key: 'rawcode', label: t('代码'), width: '72px', mono: true },
            { key: 'name', label: t('名称'), width: 'minmax(160px, 1.1fr)', render: r => <span className={s.name}>{entryName(r, language) || '—'}{language === 'zh' && <small>{r.name_en}</small>}</span> },
            { key: 'description', label: kind === 'unit' ? t('单位介绍') : t('描述或效果'), width: 'minmax(0, 2fr)', render: r => <span className={s.desc}>{r.description}</span> },
            { key: 'category', label: t('分类'), width: '110px', render: r => r.category || t('未分类') },
          ]}
        />
      }
      footer={t('不区分大小写；说明来自游戏基础资料，地图自定义的内容可能不同。')}
      sheet={entry && {
        key: `${kind}:${entry.rawcode}`,
        content: <>
          <SheetHead
            code={entry.rawcode}
            name={entryName(entry, language)}
            sub={language === 'zh' && entry.name_zh ? entry.name_en : undefined}
            facts={<>
              <Fact label={t('分类')}>{entry.category || t('未分类')}</Fact>
              {kind === 'upgrade' && entry.maxLevel ? <Fact label={t('最高等级')}>{entry.maxLevel}</Fact> : null}
            </>}
          />
          <SheetText>
            <p>{entry.description || t('游戏基础资料没有这个对象的介绍。')}</p>
            {entry.descriptionSource && <small>{entry.descriptionSource}</small>}
            {entry.descriptionPartial && <small>{t('部分变量以游戏内数值为准。')}</small>}
            {kind === 'unit' && <small>{t('单位生成在鼠标所指的游戏画面位置，归你所有；鼠标不在游戏画面内时不会生成。')}</small>}
            {kind === 'upgrade' && <small>{t('直接设为你的科技等级，默认最高等级。')}</small>}
          </SheetText>
          <SheetActions>
            <Button size="sm" onClick={() => setSelected(null)}>{t('关闭')}</Button>
            <Button size="sm" icon="copy" onClick={() => void copyCode(entry.rawcode)}>{t('复制代码')}</Button>
            {kind === 'item' && <GiveButton action="add_item" params={{ rawcode: entry.rawcode }} label={t('给选中单位')} done={fill(t('已添加物品 {name}'), { name: entryName(entry, language) || entry.rawcode })} />}
            {kind === 'ability' && <GiveButton action="add_ability" params={{ rawcode: entry.rawcode, level: '1' }} label={t('给选中单位')} done={fill(t('已添加技能 {name}'), { name: entryName(entry, language) || entry.rawcode })} />}
            {kind === 'unit' && <SpawnButton rawcode={entry.rawcode} name={entryName(entry, language) || entry.rawcode} />}
            {kind === 'upgrade' && <TechButton key={entry.rawcode} rawcode={entry.rawcode} name={entryName(entry, language) || entry.rawcode} maxLevel={entry.maxLevel} />}
          </SheetActions>
        </>,
      }}
    />
  )
}

export default function CatalogPage() {
  return <CatalogSearch initialKind="item" />
}
