import React, { useEffect, useRef, useState } from 'react'
import Icon from './Icon.jsx'

const AGENTS = {
  detector:   ['YOLO', 'var(--purple)', 'eye'],
  commander:  ['القائد (LLM)', 'var(--indigo)', 'brain'],
  tool:       ['نتيجة أداة', 'var(--gray)', 'shield'],
  corridor:   ['فتح الطريق', 'var(--green)', 'route'],
  evacuation: ['الإخلاء', 'var(--yellow)', 'exit'],
  operator:   ['المشغّل', 'var(--blue)', 'person'],
  system:     ['النظام', 'var(--gray)', 'bell'],
  hardware:   ['رسائل SMS', 'var(--teal)', 'antenna'],
  rf:         ['البلوتوث في العربية', 'var(--indigo)', 'antenna'],
}
const KIND = {
  yield_right:  ['افسح', 'var(--green)', 'arrowR'],
  evacuate:     ['إخلاء', 'var(--yellow)', 'exit'],
  hazard_ahead: ['خطر', 'var(--red)', 'flame'],
}

export default function Sidebar({ thoughts, alerts }) {
  const [tab, setTab] = useState('brain')
  const list = useRef(null)
  useEffect(() => {
    const el = list.current
    if (el && tab === 'brain') el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [thoughts.length, tab])

  return (
    <aside className="sidebar glass-thick">
      <div className="seg">
        <span className="seg-thumb" style={{ insetInlineStart: tab === 'brain' ? 4 : 'calc(50% + 0px)' }} />
        <button className={tab === 'brain' ? 'on' : ''} onClick={() => setTab('brain')}>
          عقل نجدة <span className="count num">{thoughts.length}</span>
        </button>
        <button className={tab === 'alerts' ? 'on' : ''} onClick={() => setTab('alerts')}>
          التحذيرات <span className="count num">{alerts.length}</span>
        </button>
      </div>

      <div className="list" ref={list}>
        {tab === 'brain' && thoughts.length === 0 && (
          <div className="empty"><Icon name="brain" size={34} stroke={1.4} /><p>القائد مستني إشارة من الكاميرات</p></div>
        )}
        {tab === 'brain' && thoughts.map(t => {
          const [name, color, icon] = AGENTS[t.agent] || [t.agent, 'var(--gray)', 'brain']
          return (
            <article key={t.id} className={'note lv-' + t.level}>
              <span className="note-icon" style={{ background: color }}><Icon name={icon} size={14} stroke={2.1} /></span>
              <div className="note-body">
                <header><span className="note-app">{name}</span><span className="note-time num">{(t.data?.sim_t ?? 0).toFixed(0)}ث</span></header>
                <p className={t.kind === 'tool_call' ? 'tool-call' : ''}>{t.kind === 'tool_call' ? '→ ' + t.text_ar : t.text_ar}</p>
              </div>
            </article>
          )
        })}

        {tab === 'alerts' && alerts.length === 0 && (
          <div className="empty"><Icon name="bell" size={34} stroke={1.4} /><p>مفيش تحذيرات لسه</p></div>
        )}
        {tab === 'alerts' && alerts.slice(-60).reverse().map(a => {
          const [label, color, icon] = KIND[a.kind] || ['تنبيه', 'var(--gray)', 'bell']
          const phone = a.vehicle_id.startsWith('phone')
          return (
            <article key={a.id} className={'note ' + (phone ? 'phone' : '')}>
              <span className="note-icon" style={{ background: color, color: '#000' }}><Icon name={icon} size={14} stroke={2.3} /></span>
              <div className="note-body">
                <header>
                  <span className="note-app">{label}</span>
                  <span className="note-vid">{a.vehicle_id}{a.channel === 'ble' ? ' · BLE' : ''}</span>
                </header>
                <p>{a.text_ar}</p>
              </div>
            </article>
          )
        })}
      </div>
    </aside>
  )
}
