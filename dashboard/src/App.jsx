import React, { useState } from 'react'
import { useNajda } from './useNajda'
import MapView from './components/MapView.jsx'
import AgentBrain from './components/AgentBrain.jsx'
import Controls from './components/Controls.jsx'
import Metrics from './components/Metrics.jsx'
import AlertsFeed from './components/AlertsFeed.jsx'

const STATUS_AR = {
  detected: 'رصد', verified: 'متأكد', false_alarm: 'إنذار كاذب', triaged: 'تم التقييم',
  awaiting_approval: 'مستني موافقتك', dispatched: 'الوحدات في الطريق', on_scene: 'الوحدات وصلت',
}

export default function App() {
  const s = useNajda()
  const [closeMode, setCloseMode] = useState(false)
  const inc = s.incident
  return (
    <div className="app">
      <header className="top">
        <div className="brand"><span className="logo">نجدة</span><span className="en">NAJDA · Operations Room</span></div>
        <div className="chips">
          <span className={'chip ' + (s.connected ? 'ok' : 'bad')}>{s.connected ? 'متصل' : 'غير متصل'}</span>
          {s.net && <span className="chip bad">الشبكة واقعة · BLE</span>}
          {inc && <span className={'chip st-' + inc.status}>{inc.incident_id} · {STATUS_AR[inc.status]}</span>}
          <span className="chip en">t = {s.t.toFixed(0)}s</span>
        </div>
        <Controls incident={inc} net={s.net} closeMode={closeMode} setCloseMode={setCloseMode} />
      </header>
      <main className="body">
        <section className="mapwrap">
          <MapView s={s} closeMode={closeMode} onClosed={() => setCloseMode(false)} />
          <Metrics incident={inc} assumptions={s.mapData?.assumptions} />
          <div className="sim-label">محاكاة · الأرقام تقديرية من نموذج المرور</div>
        </section>
        <aside className="side">
          <AgentBrain thoughts={s.thoughts} />
          <AlertsFeed alerts={s.alerts} />
        </aside>
      </main>
    </div>
  )
}
