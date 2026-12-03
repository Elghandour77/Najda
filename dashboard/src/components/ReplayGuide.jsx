import React, { useEffect, useState } from 'react'
import { replay } from '../replay'

// Web demo only: says what this is (a recorded real run) and what to press next.
const HINT = {
  idle: 'اضغط «تشغيل السيناريو»',
  waiting: 'الخطة مستنية موافقتك. اضغط «موافقة على الإرسال»',
  done: 'خلصت. اضغط ↺ عشان تعيد',
}

export default function ReplayGuide({ incident }) {
  const [state, setState] = useState(replay.state())
  useEffect(() => replay.onState(setState), [])
  const m = replay.meta()
  const who = m ? (m.commander === 'llm' ? m.model : 'سياسة احتياطية بدون موديل') : ''
  return (
    <>
      <div className="replay-tag glass">
        <b>Web demo</b> · تشغيل حقيقي مسجّل{who && <> · <span dir="ltr">{who}</span></>}{m && <> · <span dir="ltr">{m.recorded_at}</span></>}
        {state === 'playing' && m && <span className="replay-speed"> · بعد الموافقة المحاكاة ×{m.speed_after_approval}</span>}
      </div>
      {HINT[state] && <div className={'hint glass replay-hint ' + state}>{HINT[state]}</div>}
      {state === 'playing' && ['detected', 'verified', 'triaged'].includes(incident?.status) &&
        <div className="hint glass replay-hint">الـ Commander بيشتغل. كل خطوة بتوقيتها الحقيقي من التسجيل</div>}
    </>
  )
}
