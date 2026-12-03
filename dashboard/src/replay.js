// Web demo: the real dashboard, fed by a recorded run (public/replay.json) instead of the backend.
// The visitor presses "run scenario", the recording plays with its real timing, stops where the plan waits
// for approval, and continues only when the visitor presses "approve". Nothing is generated here.

let data = null
let loading = null
const load = () => (loading ||= fetch(import.meta.env.BASE_URL + 'replay.json').then(r => r.json()).then(d => (data = d)))

const sockets = new Set()
const emit = msg => { const s = JSON.stringify(msg); sockets.forEach(ws => ws.onmessage && ws.onmessage({ data: s })) }

const player = {
  state: 'idle',            // idle | playing | waiting | done
  i: 0, timer: 0, base: 0, offset: 0,
  listeners: new Set(),
  set(state) { this.state = state; this.listeners.forEach(f => f(state)) },
  play(from, until, jumpTo = null) {
    clearTimeout(this.timer)
    this.i = from
    this.offset = data.events[from] ? data.events[from][0] : 0
    // the visitor's click is the approval: skip the recorded gap between the operator's click and the backend's reply
    if (jumpTo !== null && data.events[jumpTo]) this.offset = Math.max(this.offset, data.events[jumpTo][0] - 0.4)
    this.base = performance.now()
    this.set('playing')
    const step = () => {
      const now = (performance.now() - this.base) / 1000 + this.offset
      while (this.i < until && data.events[this.i][0] <= now) emit(data.events[this.i++][1])
      if (this.i >= until) { this.set(until === data.events.length ? 'done' : 'waiting'); return }
      this.timer = setTimeout(step, 40)
    }
    step()
  },
  reset() {
    clearTimeout(this.timer)
    this.i = 0
    emit({ type: 'reset' })
    emit({ type: 'hello', state: data.hello.state })
    emit(data.first_tick)
    this.set('idle')
  },
}

export const replay = {
  meta: () => data?.meta,
  onState(f) { player.listeners.add(f); return () => player.listeners.delete(f) },
  state: () => player.state,
}

export class ReplaySocket {
  constructor() {
    load().then(() => {
      sockets.add(this)
      this.onopen && this.onopen()
      this.onmessage && this.onmessage({ data: JSON.stringify(data.hello) })
      this.onmessage && this.onmessage({ data: JSON.stringify(data.first_tick) })
      player.listeners.forEach(f => f(player.state))
    })
  }
  send() {}
  close() { sockets.delete(this) }
}

export async function replayGet(path) {
  await load()
  if (path === '/api/map') return data.map
  if (path === '/api/state') return data.hello.state
  return {}
}

export async function replayPost(path) {
  await load()
  if (path === '/api/scenario/trigger' && player.state === 'idle') player.play(0, data.approve_index)
  else if (path === '/api/operator/approve' && player.state === 'waiting') {
    const j = data.events.findIndex((e, k) => k >= data.approve_index && e[1].type === 'incident.update' && e[1].incident?.status === 'dispatched')
    player.play(data.approve_index, data.events.length, j >= 0 ? j : null)
  }
  else if (path === '/api/reset') player.reset()
  return { ok: true, replay: true }
}
