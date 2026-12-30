import { useEffect, useState } from 'react'
import { Button, TextField } from '../../../ds'
import { api, type TemplateKind, type TemplateState } from '../../../lib/api'
import { fill, useT } from '../../i18n'
import { useSystem } from '../../state/system'
import { PageBody, Hint, Row, Section, Status, usePending } from '../common/Layout'

export default function AguaPage() {
  const t = useT()
  const connected = useSystem(st => st.status.connected)
  const { pending, run } = usePending()
  const [skill, setSkill] = useState('')
  const [level, setLevel] = useState('1')
  const [radius, setRadius] = useState('420')
  const [templates, setTemplates] = useState<TemplateState>({})
  const busy = !!pending.templates
  const active = templates.unit?.active || templates.building?.active

  useEffect(() => {
    if (!connected) { setTemplates({}); return }
    if (busy) return
    let stopped = false
    let timer: number
    async function refresh() {
      try {
        const snapshot = await api.productionTemplates('status')
        if (stopped) return
        setTemplates(snapshot)
        timer = window.setTimeout(refresh, 1200)
      } catch { /* The bridge reports errors. */ }
    }
    void refresh()
    return () => { stopped = true; window.clearTimeout(timer) }
  }, [connected, busy])

  const act = (action: 'capture' | 'bind' | 'stop', kind?: TemplateKind) => void run('templates', async () => {
    setTemplates(await api.productionTemplates(action, kind, { skill, level, radius }))
  })
  const summary = (kind: TemplateKind) => {
    const entry = templates[kind]
    if (!entry) return null
    const state = entry.paused ? t('监控已暂停，请重新绑定') : entry.active ? t('监控中') : t('已保存')
    return <Status tone={entry.paused || entry.failed ? 'error' : 'info'}>
      {fill(t('{code} · {fields} 个字段 · {state} · 已套用 {count} 个，跳过 {skipped} 项，失败 {failed} 个'),
        { code: entry.code, fields: entry.fields, state, count: entry.applied, skipped: entry.skipped, failed: entry.failed })}
    </Status>
  }
  return <PageBody>
    <Section title={t('单位生产模板')}>
      <Hint>{t('先选中调好属性的单位保存模板，再选一座生产建筑绑定。只匹配附近新出现的同类单位，邻近建筑生产的同类单位也可能命中。')}</Hint>
      <Row>
        <TextField label={t('附加技能 ID（可选）')} value={skill} maxLength={4} placeholder="AOsh" onChange={e => setSkill(e.target.value)} />
        <TextField label={t('技能等级')} value={level} disabled={!skill.trim()} onChange={e => setLevel(e.target.value)} />
        <Button variant="cast" disabled={!connected || busy} onClick={() => act('capture', 'unit')}>{t('保存单位模板')}</Button>
      </Row>
      <Row>
        <TextField label={t('出生判定半径')} value={radius} onChange={e => setRadius(e.target.value)} />
        <Button disabled={!connected || busy || !templates.unit} onClick={() => act('bind', 'unit')}>{t('绑定生产建筑')}</Button>
      </Row>
      {summary('unit')}
    </Section>
    <Section title={t('建筑升级模板')}>
      <Hint>{t('先保存升级后的建筑属性，再框选待升级的建筑并绑定。只有原建筑升级到模板类型时才会套用，拆除重建的建筑会跳过。')}</Hint>
      <Row>
        <Button variant="cast" disabled={!connected || busy} onClick={() => act('capture', 'building')}>{t('保存建筑模板')}</Button>
        <Button disabled={!connected || busy || !templates.building} onClick={() => act('bind', 'building')}>{t('绑定待升级建筑')}</Button>
      </Row>
      {summary('building')}
    </Section>
    <Row>
      <Button disabled={busy || !active} onClick={() => act('stop')}>{t('停止全部模板监控')}</Button>
      <Hint>{t('模板在当前战局生效。重新保存模板后需重新绑定。')}</Hint>
    </Row>
  </PageBody>
}
