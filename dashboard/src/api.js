// Backend address: ?api=http://192.168.1.10:8000 in the URL, or VITE_API, or localhost.
// Web demo (GitHub Pages): built with VITE_REPLAY=1, or ?replay in the URL — plays a recorded real run, no backend.
import { ReplaySocket, replayGet, replayPost } from './replay'

const params = new URLSearchParams(location.search)
export const REPLAY = import.meta.env.VITE_REPLAY === '1' || params.has('replay')
const q = params.get('api')
export const API = q || import.meta.env.VITE_API || 'http://localhost:8000'
export const WS = API.replace(/^http/, 'ws') + '/ws?role=dashboard'
export const Socket = REPLAY ? ReplaySocket : WebSocket
export const post = (path, body) => REPLAY ? replayPost(path, body) :
  fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }).then(r => r.json())
export const get = path => REPLAY ? replayGet(path) : fetch(API + path).then(r => r.json())
