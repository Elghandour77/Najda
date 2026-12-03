import React from 'react'
import Icon from './Icon.jsx'
import { post, REPLAY } from '../api'

export default function Toolbar({ incident, net, closeMode, setCloseMode }) {
  const awaiting = incident?.status === 'awaiting_approval'
  const live = incident && ['dispatched', 'on_scene'].includes(incident.status)
  const canStart = !incident || incident.status === 'false_alarm'
  return (
    <nav className="toolbar glass">
      <button className="tb" disabled={!canStart} onClick={() => post('/api/scenario/trigger')}>
        <Icon name="play" size={16} /><span>تشغيل السيناريو</span>
      </button>
      <button className={'tb primary ' + (awaiting ? 'ready' : '')} disabled={!awaiting} onClick={() => post('/api/operator/approve')}>
        <Icon name="check" size={17} stroke={2.4} /><span>موافقة على الإرسال</span>
      </button>
      <span className="tb-sep" />
      <button className={'tb ' + (closeMode ? 'active-red' : '')} disabled={!live || REPLAY} title={REPLAY ? 'متاحة في النسخة الحية بس' : undefined} onClick={() => setCloseMode(!closeMode)}>
        <Icon name="block" size={17} /><span>قفل طريق</span>
      </button>
      <button className={'tb ' + (net ? 'active-red' : '')} disabled={REPLAY} title={REPLAY ? 'متاحة في النسخة الحية بس' : undefined} onClick={() => post('/api/operator/network', { down: !net })}>
        <Icon name="antenna" size={17} /><span>{net ? 'رجّع الشبكة' : 'قطع الشبكة'}</span>
      </button>
      <button className="tb icon-only" onClick={() => post('/api/reset')} aria-label="إعادة">
        <Icon name="reset" size={17} />
      </button>
    </nav>
  )
}
