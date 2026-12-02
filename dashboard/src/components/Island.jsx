import React from 'react'
import Icon from './Icon.jsx'

// A Dynamic-Island-style status capsule: grows when there is something to say.
const STATUS = {
  detected:          { t: 'رصد إشارة',            c: 'var(--purple)', i: 'eye' },
  verified:          { t: 'الحادثة اتأكدت',        c: 'var(--orange)', i: 'flame' },
  false_alarm:       { t: 'إنذار كاذب',            c: 'var(--gray)',   i: 'shield' },
  triaged:           { t: 'منطقة الخطر اتحددت',    c: 'var(--orange)', i: 'flame' },
  awaiting_approval: { t: 'مستني موافقتك',        c: 'var(--yellow)', i: 'person' },
  dispatched:        { t: 'الوحدات في الطريق',     c: 'var(--green)',  i: 'ambulance' },
  on_scene:          { t: 'الوحدات وصلت',         c: 'var(--blue)',   i: 'check' },
}

export default function Island({ incident, net, t }) {
  const st = incident ? STATUS[incident.status] : null
  return (
    <div className={'island ' + (st ? 'open' : '')}>
      {st ? (
        <>
          <span className="island-icon" style={{ background: st.c }}><Icon name={st.i} size={15} stroke={2.2} /></span>
          <span className="island-text">{st.t}</span>
          <span className="island-id">{incident.incident_id}</span>
          {net && <span className="island-ble">BLE</span>}
        </>
      ) : (
        <span className="island-idle"><span className="pulse-dot" />مراقبة 1 كاميرا · <span className="num">{Math.floor(t)}</span>ث</span>
      )}
    </div>
  )
}
