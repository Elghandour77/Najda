import React from 'react'

const mm = s => (s / 60).toFixed(1)

export default function Metrics({ incident, assumptions }) {
  const m = incident?.metrics
  if (!m) return null
  const saved = Math.max(0, 1 - m.najda_total_s / m.baseline_total_s)
  return (
    <div className="metrics">
      <div className="mt-title">وقت وصول أول إسعاف</div>
      <div className="mt-row">
        <div><span className="big dim">{mm(m.baseline_total_s)}</span><span className="lbl">دقيقة من غير نجدة</span></div>
        <div className="arrow">←</div>
        <div><span className="big">{mm(m.najda_total_s)}</span><span className="lbl">دقيقة مع نجدة</span></div>
        <div className="saved">−{Math.round(saved * 100)}%</div>
      </div>
      {m.actual_arrival_s != null && <div className="mt-foot">الوصول الفعلي في المحاكاة: {mm(m.actual_arrival_s)} دقيقة</div>}
      <div className="mt-foot">افتراض: البلاغ التقليدي بياخد {Math.round((assumptions?.baseline_report_delay_s ?? 180) / 60)} دقايق</div>
    </div>
  )
}
