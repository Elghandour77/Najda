import React from 'react'
// Minimal SF-Symbols-style line icons (1.8 stroke, rounded joins).
const P = {
  play: <path d="M8 5.5v13l10.5-6.5z" fill="currentColor" stroke="none" />,
  check: <path d="M5 12.5l4.2 4.2L19 7" />,
  road: <><path d="M4 20L8.5 4M20 20L15.5 4" /><path d="M8 12h8" /><circle cx="12" cy="12" r="9" opacity="0" /></>,
  block: <><circle cx="12" cy="12" r="8.5" /><path d="M6 6l12 12" /></>,
  antenna: <><path d="M12 13v8" /><circle cx="12" cy="11" r="1.6" fill="currentColor" /><path d="M8.5 7.5a5 5 0 000 7M15.5 7.5a5 5 0 010 7M5.6 4.6a9 9 0 000 12.8M18.4 4.6a9 9 0 010 12.8" /></>,
  reset: <><path d="M4.5 12a7.5 7.5 0 107.5-7.5H8" /><path d="M10.5 1.8L7.8 4.5l2.7 2.7" /></>,
  flame: <path d="M12 21c-3.9 0-6.5-2.6-6.5-6.2 0-3.3 2.3-5.4 3.8-7.8.4 1.6 1.3 2.7 2.4 3.3C12 7.2 13.3 4.6 15.6 3c-.3 2.4.7 4.1 2 5.8 1.2 1.6 1.9 3.4 1.9 5.6 0 3.9-3 6.6-7.5 6.6z" />,
  eye: <><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" /><circle cx="12" cy="12" r="3" /></>,
  shield: <path d="M12 3l7.5 3v5.5c0 4.6-3.2 8.1-7.5 9.5-4.3-1.4-7.5-4.9-7.5-9.5V6z" />,
  gauge: <><path d="M4 16a8 8 0 1116 0" /><path d="M12 16l4-5" /></>,
  route: <><circle cx="6" cy="18" r="2.2" /><circle cx="18" cy="6" r="2.2" /><path d="M8 18h6.5a3.5 3.5 0 000-7h-5a3.5 3.5 0 010-7H16" /></>,
  arrowR: <><path d="M5 12h13" /><path d="M13 6.5l5.5 5.5-5.5 5.5" /></>,
  exit: <><path d="M14 4h5v16h-5" /><path d="M4 12h10M9.5 7.5L14 12l-4.5 4.5" /></>,
  person: <><circle cx="12" cy="8" r="3.6" /><path d="M5 20c.8-3.6 3.6-5.6 7-5.6s6.2 2 7 5.6" /></>,
  brain: <><path d="M9 4.5a3 3 0 00-3 3 3 3 0 00-1.5 5.3A3 3 0 007 17.5a2.5 2.5 0 004.5 1.5V5.5A2.5 2.5 0 009 4.5zM15 4.5a3 3 0 013 3 3 3 0 011.5 5.3 3 3 0 01-2.5 4.7 2.5 2.5 0 01-4.5 1.5" /></>,
  bell: <><path d="M6 16.5V11a6 6 0 0112 0v5.5l1.5 2h-15z" /><path d="M10 20.5a2.2 2.2 0 004 0" /></>,
  ambulance: <><rect x="2.5" y="7" width="12" height="9" rx="1.5" /><path d="M14.5 10h3.5l3 3.2V16h-6.5" /><circle cx="7" cy="17.5" r="1.8" /><circle cx="17" cy="17.5" r="1.8" /><path d="M8.5 9.5v4M6.5 11.5h4" /></>,
}
export default function Icon({ name, size = 18, stroke = 1.8, style }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={stroke}
      strokeLinecap="round" strokeLinejoin="round" style={style} aria-hidden="true">{P[name]}</svg>
  )
}
