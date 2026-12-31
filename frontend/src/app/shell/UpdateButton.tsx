import { useEffect, useState } from 'react'
import { Tooltip } from '../../ds'
import { api, type UpdateState } from '../../lib/api'
import { useT } from '../i18n'
import { useSystem } from '../state/system'
import s from './TopBand.module.css'

export function UpdateButton() {
  const ready = useSystem(st => st.bridgeReady)
  const [update, setUpdate] = useState<UpdateState>({ phase: 'idle' })
  const t = useT()

  useEffect(() => {
    if (!ready) return
    let stopped = false
    let timer: number
    const refresh = async (action: 'check' | 'status') => {
      try {
        const result = await api.trainerUpdate(action)
        if (stopped) return
        setUpdate(result)
        if (result.phase === 'checking' || result.phase === 'downloading') {
          timer = window.setTimeout(() => void refresh('status'), 600)
        } else if (result.phase === 'current' || result.phase === 'unavailable') {
          timer = window.setTimeout(() => void refresh('check'), 30 * 60 * 1000)
        }
      } catch { /* The bridge reports errors. */ }
    }
    void refresh(update.phase === 'downloading' ? 'status' : 'check')
    return () => { stopped = true; window.clearTimeout(timer) }
  }, [ready, update.phase === 'downloading'])

  if (!['available', 'downloading', 'failed', 'launched'].includes(update.phase)) return null
  const busy = update.phase === 'downloading' || update.phase === 'launched'
  const download = async () => {
    try { setUpdate(await api.trainerUpdate('download')) } catch { /* Reported by the bridge. */ }
  }
  const label = update.phase === 'failed' ? t('重试更新') : update.phase === 'launched' ? t('正在启动')
    : busy ? (update.source === 'site' ? t('官网') : 'GitHub') : t('点击更新')
  return (
    <Tooltip title={update.phase === 'failed' ? t('更新失败，请检查网络和目录写入权限后重试。')
      : t('校验通过后自动替换原文件并重启，原来的快捷方式仍可使用。')}>
      <button type="button" className={s.update} disabled={busy} onClick={() => void download()}>
        {label}<small>{update.phase === 'downloading' ? String(update.percent) + '%' : update.version}</small>
      </button>
    </Tooltip>
  )
}
