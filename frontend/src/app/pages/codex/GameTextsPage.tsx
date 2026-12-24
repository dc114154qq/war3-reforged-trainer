import { useState } from 'react'
import { Button, Select, TextField } from '../../../ds'
import { api, type GameTextsState } from '../../../lib/api'
import { useT, fill } from '../../i18n'
import { useCatalogNames } from '../../state/catalog'
import { useViewState } from '../../state/viewMemory'
import { useSystem } from '../../state/system'
import { copyText, usePolledJob } from '../common/Jobs'
import { Hint, PageBody, Row, Section, Status, usePending } from '../common/Layout'
import s from './GameTextsPage.module.css'

const languages = { zh: '中文', en: 'English', fr: 'Français' }
const initial: GameTextsState = { status: 'idle', jobId: '', active: {} }

export default function GameTextsPage() {
  const t = useT()
  const language = useSystem(st => st.status.language)
  const [game, setGame] = useViewState('texts.game', '')
  const [output, setOutput] = useViewState('texts.output', '')
  const [locale, setLocale] = useViewState('texts.locale', {zh:'zhCN', en:'enUS', fr:'frFR'}[language])
  const [notice, setNotice] = useState('')
  const { pending, run } = usePending()
  const { progress, poll, busy } = usePolledJob(() => api.gameTexts('status'), initial, 500)
  const disabled = busy || pending.action
  const choose = (set: (value: string) => void) => run('action', async () => {
    const result = await api.chooseDefinitionFolder()
    if (result?.path) set(result.path)
  })
  const action = (name: string) => run('action', async () => {
    setNotice('')
    await api.gameTexts(name, {game, output, locale, jobId: progress.jobId})
    if (name === 'apply' || name === 'restore') {
      useCatalogNames.setState({names: {}})
      setNotice(name === 'apply' ? t('本机典籍已更新。') : t('已恢复内置典籍。'))
    }
    await poll()
  })
  const active = Object.entries(progress.active).map(([key, build]) =>
    languages[key as keyof typeof languages] + ' · ' + build).join(' / ')

  return <PageBody>
    <Section title={t('提取游戏资料')}>
      <Hint>{t('从已安装的魔兽争霸 III 提取物品、技能、单位和科技的文字与数据表。缺少的语言文件会从暴雪下载。')}</Hint>
      <div className={s.form}>
        <TextField label={t('游戏安装目录')} value={game} placeholder="D:\\Warcraft III" disabled={disabled} onChange={e => setGame(e.target.value)} />
        <Button icon="open-file" disabled={disabled} onClick={() => void choose(setGame)}>{t('选择游戏目录')}</Button>
        <TextField label={t('保存到文件夹')} value={output} disabled={disabled} onChange={e => setOutput(e.target.value)} />
        <Button icon="open-file" disabled={disabled} onClick={() => void choose(setOutput)}>{t('选择文件夹…')}</Button>
      </div>
      <Hint>{t('选择包含 Data 的游戏目录。资料将单独保存到新文件夹中。')}</Hint>
      <Row>
        <Select label={t('资料语言')} disabled={disabled} value={locale} onChange={e => setLocale(e.target.value)}
          options={[{value:'zhCN',label:'中文'}, {value:'enUS',label:'English'}, {value:'frFR',label:'Français'}, {value:'all',label:t('全部三种语言')}]} />
        <Button variant="cast" icon="export" disabled={disabled || !game.trim() || !output.trim()} onClick={() => void action('start')}>{t('开始提取资料')}</Button>
        {busy && <Button disabled={progress.status === 'cancelling'} onClick={() => void action('cancel')}>{t('停止读取')}</Button>}
      </Row>
      {busy && <Status tone="busy">{progress.status === 'cancelling' ? t('正在停止…') : progress.rendering ? t('正在整理典籍…') : t('正在提取资料…')} {progress.file}</Status>}
      {progress.status === 'failed' && <Status tone="error">{progress.issue === 'game' ? t('找不到游戏文件，请选择包含 Data 的魔兽安装目录。') :
        progress.issue === 'output' ? t('请选择游戏目录以外的现有文件夹。') : t('提取失败，请检查游戏文件、网络和文件夹权限。')} {progress.error}</Status>}
      {progress.status === 'cancelled' && <Status>{t('读取已停止')}</Status>}
      {progress.status === 'succeeded' && <div className={s.result}>
        <Status>{fill(t('已提取 {count} 个文件，游戏版本 {build}。'), {count:progress.count ?? 0,build:progress.build ?? ''})}</Status>
        <Row><span className={s.path}>{progress.path}</span>
          <Button size="sm" onClick={() => void copyText(progress.path || '', t('已复制'))}>{t('复制保存路径')}</Button>
        </Row>
      </div>}
    </Section>
    <Section title={t('本机典籍')} actions={<Button disabled={disabled || !active} onClick={() => void action('restore')}>{t('恢复内置典籍')}</Button>}>
      <Status>{active || t('正在使用修改器自带的资料。')}</Status>
      <Hint>{t('提取后可用这次的资料更新对应语言的名称和说明。重启后仍然有效，恢复内置典籍会保留导出的文件。')}</Hint>
      <Button icon="refresh" disabled={disabled || progress.status !== 'succeeded'} onClick={() => void action('apply')}>{t('用本次资料更新典籍')}</Button>
      {notice && <Status>{notice}</Status>}
    </Section>
  </PageBody>
}
