import React, { useState } from 'react'
import { useNajda } from './useNajda'
import MapView from './components/MapView.jsx'
import Sidebar from './components/Sidebar.jsx'
import Toolbar from './components/Toolbar.jsx'
import Metrics from './components/Metrics.jsx'
import Island from './components/Island.jsx'
import Legend from './components/Legend.jsx'
import ReplayGuide from './components/ReplayGuide.jsx'
import { REPLAY } from './api'

export default function App() {
  const s = useNajda()
  const [closeMode, setCloseMode] = useState(false)
  return (
    <div className="app">
      <MapView s={s} closeMode={closeMode} onClosed={() => setCloseMode(false)} />
      <div className="scrim-top" />
      <header className="brand glass">
        <span className="wordmark">نجدة</span>
        <span className="brand-sub">غرفة العمليات</span>
        <span className={'live ' + (s.connected ? 'on' : '')} title={s.connected ? 'متصل' : 'غير متصل'} />
      </header>
      <Island incident={s.incident} net={s.net} t={s.t} />
      <Metrics incident={s.incident} assumptions={s.mapData?.assumptions} />
      <Sidebar thoughts={s.thoughts} alerts={s.alerts} />
      <Legend />
      <Toolbar incident={s.incident} net={s.net} closeMode={closeMode} setCloseMode={setCloseMode} />
      {REPLAY && <ReplayGuide incident={s.incident} />}
      {closeMode && <div className="hint glass">اضغط على الطريق اللي عايز تقفله</div>}
    </div>
  )
}
