import { useEffect, useRef, useState } from 'react'
import { WS, Socket, get } from './api'

// One WebSocket, all live state. Vehicles live in a ref (5 Hz) to avoid re-rendering React that often.
export function useNajda() {
  const [incident, setIncident] = useState(null)
  const [thoughts, setThoughts] = useState([])
  const [alerts, setAlerts] = useState([])
  const [net, setNet] = useState(false)
  const [connected, setConnected] = useState(false)
  const [mapData, setMapData] = useState(null)
  const [t, setT] = useState(0)
  const vehicles = useRef([])
  const listeners = useRef(new Set())

  // The backend may still be starting when the page loads: keep retrying until the map arrives.
  useEffect(() => {
    let stop = false, timer
    const load = () => get('/api/map').then(d => { if (!stop) setMapData(d) })
      .catch(() => { if (!stop) timer = setTimeout(load, 1500) })
    load()
    return () => { stop = true; clearTimeout(timer) }
  }, [])

  useEffect(() => {
    let ws, stop = false, retry
    const connect = () => {
      ws = new Socket(WS)
      ws.onopen = () => setConnected(true)
      ws.onclose = () => { setConnected(false); if (!stop) retry = setTimeout(connect, 1500) }
      ws.onmessage = e => {
        const m = JSON.parse(e.data)
        if (m.type === 'hello') {
          setIncident(m.state.incident); setThoughts(m.state.thoughts); setAlerts(m.state.alerts); setNet(m.state.network_down)
        } else if (m.type === 'sim.tick') {
          vehicles.current = m.vehicles; setNet(m.network_down); setT(m.t)
          listeners.current.forEach(f => f(m.vehicles))
        } else if (m.type === 'agent.thought') {
          setThoughts(x => [...x.slice(-199), m.thought])
        } else if (m.type === 'incident.update') {
          setIncident(m.incident)
        } else if (m.type === 'alert') {
          setAlerts(x => [...x.slice(-199), m.alert])
        } else if (m.type === 'reset') {
          setIncident(null); setThoughts([]); setAlerts([])
          get('/api/map').then(setMapData).catch(() => {})
        }
      }
    }
    connect()
    return () => { stop = true; clearTimeout(retry); ws && ws.close() }
  }, [])

  const onVehicles = f => { listeners.current.add(f); return () => listeners.current.delete(f) }
  return { incident, thoughts, alerts, net, connected, mapData, t, vehicles, onVehicles }
}
