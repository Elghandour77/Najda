import React from 'react'
import Icon from './Icon.jsx'

const mm = s => (s / 60).toFixed(1)

export default function Metrics({ incident, assumptions }) {
  const m = incident?.metrics
  if (!m) return null
  const saved = Math.max(0, 1 - m.najda_total_s / m.baseline_total_s)
  return (
    <section className="metrics glass">
      <div className="eyebrow"><Icon name="gauge" size={14} />وصول أول إسعاف</div>
      <div className="mt-grid">
        <div className="mt-col">
          <span className="mt-num">{mm(m.najda_total_s)}</span>
          <span className="mt-unit">دقيقة مع نجدة</span>
        </div>
        <div className="mt-col dim">
          <span className="mt-num">{mm(m.baseline_total_s)}</span>
          <span className="mt-unit">من غير نجدة</span>
        </div>
        <div className="mt-badge"><span className="num">{Math.round(saved * 100)}%</span><small>أسرع</small></div>
      </div>
      <div className="bar"><i style={{ width: `${(m.najda_total_s / m.baseline_total_s) * 100}%` }} /></div>
      <p className="foot">
        {m.actual_arrival_s != null ? <>وصل فعليًا في <b className="num">{mm(m.actual_arrival_s)}</b> دقيقة · </> : null}
        محاكاة، بافتراض إن البلاغ التقليدي بياخد {Math.round((assumptions?.baseline_report_delay_s ?? 180) / 60)} دقايق
      </p>
    </section>
  )
}
