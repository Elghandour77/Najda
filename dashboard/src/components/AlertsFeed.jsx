import React from 'react'

const KIND = { yield_right: ['افسح', '#22c55e'], evacuate: ['إخلاء', '#facc15'], hazard_ahead: ['خطر', '#ff3b1f'] }

export default function AlertsFeed({ alerts }) {
  const last = alerts.slice(-40).reverse()
  return (
    <div className="panel alerts">
      <h3>التحذيرات <span className="en">{alerts.length} sent</span></h3>
      <div className="feed">
        {last.map(a => (
          <div key={a.id} className={'alert ' + (a.vehicle_id.startsWith('phone') ? 'phone' : '')}>
            <span className="tag" style={{ background: KIND[a.kind]?.[1] }}>{KIND[a.kind]?.[0]}</span>
            <span className="vid en">{a.vehicle_id}{a.channel === 'ble' ? ' · BLE' : ''}</span>
            <span className="txt">{a.text_ar}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
