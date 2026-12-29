import { useState } from 'react'
import { Button, TextField, announce } from '../../../ds'
import { api } from '../../../lib/api'
import { PageBody, Hint, Row, Section, Status, usePending } from '../common/Layout'

export default function AguaPage() {
  const { pending, run } = usePending()
  const [ability, setAbility] = useState('')
  const [abilityLevel, setAbilityLevel] = useState('1')
  const [radius, setRadius] = useState('420')
  const [status, setStatus] = useState('')

  const captureUnit = () => void run('agua_capture_unit_template', async () => {
    const result = await api.captureUnitProductionTemplate(ability, abilityLevel)
    if (result?.success) {
      const template = result.template
      const message = `已保存单位模板：${template?.unitCode ?? ''}，${template?.fieldCount ?? 0} 个字段`
      setStatus(message); announce(message)
    }
  })
  const bindProduction = () => void run('agua_bind_production', async () => {
    const result = await api.bindUnitProductionTemplate(radius)
    if (result?.success) { setStatus(result.message ?? '单位生产模板已启动'); announce(result.message ?? '单位生产模板已启动') }
  })
  const captureBuilding = () => void run('agua_capture_building_template', async () => {
    const result = await api.captureBuildingUpgradeTemplate()
    if (result?.success) { const message=`已保存建筑模板：${result.template?.unitCode ?? ''}`; setStatus(message); announce(message) }
  })
  const bindUpgrade = () => void run('agua_bind_upgrade', async () => {
    const result = await api.bindBuildingUpgradeTemplate('建筑模板')
    if (result?.success) { setStatus(result.message ?? '建筑升级模板已启动'); announce(result.message ?? '建筑升级模板已启动') }
  })
  const stopAll = () => void run('agua_stop_templates', async () => {
    await Promise.all([api.stopProductionTemplate(), api.stopBuildingUpgradeTemplate()])
    setStatus('已停止全部模板监控'); announce('已停止全部模板监控')
  })
  return <PageBody>
    <Section title="阿瓜的奇妙功能">
      <Hint>单位模板与建筑升级模板分开保存，修改具体单位的属性。</Hint>
      <Status>{status}</Status>
    </Section>

    <Section title="单位生产模板">
      <Hint>选中调好属性的单位，保存为“单位模板”；再选中一座生产建筑绑定。按出生判定半径识别同 ID 单位；请让其他同 ID 单位远离该范围，避免误套用。</Hint>
      <Row>
        <TextField label="附加技能 ID（可空）" value={ability} maxLength={4} placeholder="AOsh" onChange={e => setAbility(e.target.value)} />
        <TextField label="技能等级" value={abilityLevel} onChange={e => setAbilityLevel(e.target.value)} />
        <Button variant="cast" disabled={!!pending.agua_capture_unit_template} onClick={captureUnit}>保存当前单位模板</Button>
      </Row>
      <Row>
        <TextField label="出生判定半径" value={radius} onChange={e => setRadius(e.target.value)} />
        <Button variant="cast" disabled={!!pending.agua_bind_production} onClick={bindProduction}>绑定当前建筑的单位模板</Button>
      </Row>
    </Section>

    <Section title="建筑升级模板">
      <Hint>先选择调好属性的建筑，保存为建筑模板；然后框选一批可升级的建筑。仅有被选中的建筑可以升级为模板建筑。涉及修改范围为常规攻防属性、生命恢复、攻击类型等。</Hint>
      <Row>
        <Button variant="cast" disabled={!!pending.agua_capture_building_template} onClick={captureBuilding}>保存当前建筑模板</Button>
        <Button variant="cast" disabled={!!pending.agua_bind_upgrade} onClick={bindUpgrade}>绑定已选建筑的升级模板</Button>
        <Button disabled={!!pending.agua_stop_templates} onClick={stopAll}>停止全部模板监控</Button>
      </Row>
    </Section>

  </PageBody>
}
