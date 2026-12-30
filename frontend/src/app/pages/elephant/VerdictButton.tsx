import { useEffect, useState } from 'react'
import { Button, announce } from '../../../ds'
import { api } from '../../../lib/api'
import { fill, useT } from '../../i18n'
import { useSystem } from '../../state/system'
import { usePending } from '../common/Layout'

// Manual clicks start outside the game. Give the player time to aim on the map.
export function VerdictButton({ compact = false }: { compact?: boolean }) {
  const t = useT()
  const pid = useSystem(st => st.status.connected ? st.status.pid : null)
  const connectedAt = useSystem(st => st.connectedAt)
  const [seconds, setSeconds] = useState(0)
  const { pending, run } = usePending()

  useEffect(() => {
    setSeconds(0)
  }, [pid, connectedAt])

  useEffect(() => {
    if (!seconds || !pid) return
    const timer = window.setTimeout(() => {
      const current = useSystem.getState()
      if (!current.status.connected || current.status.pid !== pid || current.connectedAt !== connectedAt) {
        setSeconds(0)
        return
      }
      setSeconds(seconds - 1)
      if (seconds === 1) void run('verdict', async () => {
        const result = await api.triggerHotkey('fullscreen_verdict')
        if (result?.success && result.message) announce(result.message)
      })
    }, 1000)
    return () => window.clearTimeout(timer)
  }, [seconds, pid, connectedAt, run])

  return (
    <Button size="sm" variant="danger" icon={compact ? undefined : 'explode'} disabled={!pid || pending.verdict}
      onClick={() => setSeconds(seconds ? 0 : 3)}>
      {seconds ? fill(t('{n} 秒后施放 · 取消'), { n: seconds }) : compact ? t('触发') : t('全屏灰烬审判（全屏秒杀）')}
    </Button>
  )
}
