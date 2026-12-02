import React from 'react'
import { post } from '../api'

export default function Controls({ incident, net, closeMode, setCloseMode }) {
  const awaiting = incident?.status === 'awaiting_approval'
  const live = incident && ['dispatched', 'on_scene'].includes(incident.status)
  return (
    <div className="controls">
      <button disabled={!!incident && incident.status !== 'false_alarm'} onClick={() => post('/api/scenario/trigger')}>▶ تشغيل السيناريو</button>
      <button className={'approve ' + (awaiting ? 'pulse' : '')} disabled={!awaiting} onClick={() => post('/api/operator/approve')}>✓ موافقة على الإرسال</button>
      <button className={closeMode ? 'on' : ''} disabled={!live} onClick={() => setCloseMode(!closeMode)}>⛔ {closeMode ? 'اضغط على الطريق' : 'قفل طريق'}</button>
      <button className={net ? 'on' : ''} onClick={() => post('/api/operator/network', { down: !net })}>📡 {net ? 'رجّع الشبكة' : 'قطع الشبكة'}</button>
      <button className="ghost" onClick={() => post('/api/reset')}>↺</button>
    </div>
  )
}
