// Backend address: ?api=http://192.168.1.10:8000 in the URL, or VITE_API, or localhost.
const q = new URLSearchParams(location.search).get('api')
export const API = q || import.meta.env.VITE_API || 'http://localhost:8000'
export const WS = API.replace(/^http/, 'ws') + '/ws?role=dashboard'
export const post = (path, body) =>
  fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }).then(r => r.json())
export const get = path => fetch(API + path).then(r => r.json())
