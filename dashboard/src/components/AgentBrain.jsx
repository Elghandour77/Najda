import React, { useEffect, useRef } from 'react'

const AGENTS = {
  detection: ['الرصد', '#e879f9'], verify: ['التأكيد', '#c084fc'], triage: ['التقييم', '#f97316'],
  dispatch: ['الإرسال', '#38bdf8'], corridor: ['الممر', '#22c55e'], evacuation: ['الإخلاء', '#facc15'],
  orchestrator: ['المنسّق', '#e5e7eb'], operator: ['المشغّل', '#94a3b8'],
}

export default function AgentBrain({ thoughts }) {
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [thoughts.length])
  return (
    <div className="panel brain">
      <h3>عقل نجدة <span className="en">live agent reasoning</span></h3>
      <div className="feed">
        {thoughts.length === 0 && <p className="muted">مستني إشارة من الكاميرات…</p>}
        {thoughts.map(t => {
          const [name, color] = AGENTS[t.agent] || [t.agent, '#fff']
          return (
            <div key={t.id} className={'thought lv-' + t.level}>
              <span className="who" style={{ color, borderColor: color }}>{name}</span>
              <span className="txt">{t.text_ar}</span>
            </div>
          )
        })}
        <div ref={end} />
      </div>
    </div>
  )
}
