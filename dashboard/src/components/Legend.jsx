import React from 'react'

const ITEMS = [
  ['var(--teal)', 'عربية'], ['var(--green)', 'بتفسح'], ['var(--yellow)', 'بتخرج'],
  ['var(--purple)', 'موبايل حقيقي'], ['#fff', 'إسعاف'], ['var(--red)', 'مطافي / حريقة'],
]
export default function Legend() {
  return (
    <div className="legend glass">
      {ITEMS.map(([c, t]) => <span key={t}><i style={{ background: c }} />{t}</span>)}
    </div>
  )
}
