import React, { useEffect, useRef } from 'react'
import maplibregl from 'maplibre-gl'
import { post } from '../api'

// Basemap: satellite imagery of the real place (default), or ?base=dark for the plain dark street map.
const SAT = new URLSearchParams(location.search).get('base') !== 'dark'
const STYLE = {
  version: 8,
  glyphs: 'https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf',
  sources: { base: SAT
    ? { type: 'raster', tileSize: 256, maxzoom: 19, attribution: 'Imagery © Esri, Maxar, Earthstar Geographics · Roads © OpenStreetMap contributors',
        tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'] }
    : { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, attribution: '© OpenStreetMap contributors' } },
  layers: [
    { id: 'bg', type: 'background', paint: { 'background-color': '#0a0b0f' } },
    { id: 'base', type: 'raster', source: 'base', paint: SAT
      ? { 'raster-saturation': -0.25, 'raster-brightness-max': 0.62, 'raster-contrast': 0.1 }
      : { 'raster-saturation': -1, 'raster-brightness-max': 0.26, 'raster-contrast': 0.15, 'raster-opacity': 0.9 } }],
}
const bounds = edges => { let a = [180, 90, -180, -90]; edges.forEach(e => e.coords.forEach(([x, y]) => { a = [Math.min(a[0], x), Math.min(a[1], y), Math.max(a[2], x), Math.max(a[3], y)] })); return [[a[0], a[1]], [a[2], a[3]]] }
const fc = features => ({ type: 'FeatureCollection', features })
const line = (coords, props = {}) => ({ type: 'Feature', properties: props, geometry: { type: 'LineString', coordinates: coords } })
const pt = (lon, lat, props = {}) => ({ type: 'Feature', properties: props, geometry: { type: 'Point', coordinates: [lon, lat] } })

// Apple system colours (dark appearance)
const C = { red: '#FF453A', green: '#30D158', yellow: '#FFD60A', teal: '#64D2FF', blue: '#0A84FF', purple: '#BF5AF2', gray: '#636366', orange: '#FF9F0A' }
const VEH_COLOR = ['match', ['get', 'state'],
  'yielding', C.green, 'evacuating', C.yellow, 'queued', C.gray, 'burning', C.red,
  'responding', '#ffffff', 'on_scene', '#ffffff', C.teal]
const IS_UNIT = ['in', ['get', 'kind'], ['literal', ['ambulance', 'fire_truck', 'tanker']]]

export default function MapView({ s, closeMode, onClosed }) {
  const ref = useRef(null)
  const map = useRef(null)
  const ready = useRef(false)
  const raf = useRef(0)
  const closeRef = useRef(closeMode)
  useEffect(() => () => cancelAnimationFrame(raf.current), [])
  closeRef.current = closeMode

  useEffect(() => {
    if (!s.mapData || map.current) return
    const m = new maplibregl.Map({ container: ref.current, style: STYLE, center: s.mapData.center, zoom: 13.7, pitch: 0, attributionControl: { compact: true } })
    const W = ref.current.clientWidth, H = ref.current.clientHeight   // side panels take less room on small screens
    m.fitBounds(bounds(s.mapData.edges), { padding: { top: Math.min(110, H * 0.12), bottom: Math.min(130, H * 0.14),
      left: Math.min(420, W * 0.22), right: Math.min(440, W * 0.24) }, duration: 0 })
    map.current = m
    window.__map = m   // handy for scripted demo recordings
    m.on('load', () => {
      m.addSource('roads', { type: 'geojson', data: fc(s.mapData.edges.map(e => line(e.coords, { name: e.name }))) })
      m.addLayer({ id: 'roads-casing', type: 'line', source: 'roads', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#000', 'line-width': SAT ? 6 : 9, 'line-opacity': SAT ? 0.35 : 0.6 } })
      m.addLayer({ id: 'roads', type: 'line', source: 'roads', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': SAT ? 'rgba(255,255,255,0.28)' : '#2c2c2e', 'line-width': SAT ? 3 : 5.5 } })
      m.addSource('zone', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'zone-fill', type: 'fill', source: 'zone', paint: { 'fill-color': C.red, 'fill-opacity': 0.13 } })
      m.addLayer({ id: 'zone-glow', type: 'line', source: 'zone', paint: { 'line-color': C.red, 'line-width': 8, 'line-blur': 8, 'line-opacity': 0.35 } })
      m.addLayer({ id: 'zone-line', type: 'line', source: 'zone', paint: { 'line-color': C.red, 'line-width': 1.2, 'line-opacity': 0.9 } })
      m.addSource('routes', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'routes-glow', type: 'line', source: 'routes', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': ['get', 'color'], 'line-width': 14, 'line-blur': 10, 'line-opacity': 0.45 } })
      m.addLayer({ id: 'routes', type: 'line', source: 'routes', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': ['get', 'color'], 'line-width': 3.5 } })
      m.addSource('closed', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'closed', type: 'line', source: 'closed', paint: { 'line-color': C.red, 'line-width': 7, 'line-dasharray': [0.8, 0.8] } })
      m.addSource('pois', { type: 'geojson', data: fc(s.mapData.pois.map(p => pt(p.lon, p.lat, p))) })
      m.addLayer({ id: 'pois', type: 'circle', source: 'pois', paint: {
        'circle-radius': ['match', ['get', 'kind'], 'exit', 4.5, 7], 'circle-stroke-width': 2.5, 'circle-stroke-color': '#0a0b0f',
        'circle-color': ['match', ['get', 'kind'], 'hospital', C.blue, 'station', C.orange, 'exit', '#8E8E93', 'camera', C.purple, '#fff'] } })
      // labels use separate sources: if the glyph server is unreachable (offline hall), only labels disappear
      m.addSource('pois-lbl', { type: 'geojson', data: fc(s.mapData.pois.map(p => pt(p.lon, p.lat, p))) })
      m.addLayer({ id: 'poi-labels', type: 'symbol', source: 'pois-lbl', layout: { 'text-field': ['get', 'name'], 'text-size': 12, 'text-offset': [0, 1.3], 'text-font': ['Open Sans Regular'] },
        paint: { 'text-color': 'rgba(235,235,245,0.75)', 'text-halo-color': '#000', 'text-halo-width': 1.4 } })
      m.addSource('veh', { type: 'geojson', data: fc([]) })
      // soft halo under units and the fire; its radius breathes (see effect below)
      m.addLayer({ id: 'veh-halo', type: 'circle', source: 'veh', filter: ['any', IS_UNIT, ['get', 'is_phone']], paint: {
        'circle-radius': 18, 'circle-blur': 0.9, 'circle-opacity': 0.55,
        'circle-color': ['case', ['get', 'is_phone'], C.purple, ['==', ['get', 'kind'], 'ambulance'], '#ffffff', C.red] } })
      m.addLayer({ id: 'veh', type: 'circle', source: 'veh', paint: {
        'circle-radius': ['case', ['get', 'is_phone'], 7, ['in', ['get', 'kind'], ['literal', ['ambulance', 'fire_truck']]], 7.5, ['==', ['get', 'kind'], 'tanker'], 9, 4],
        'circle-color': ['case', ['get', 'is_phone'], C.purple, ['==', ['get', 'kind'], 'ambulance'], '#ffffff', ['==', ['get', 'kind'], 'fire_truck'], C.red, VEH_COLOR],
        'circle-stroke-width': ['case', IS_UNIT, 2, ['get', 'is_phone'], 2, 1], 'circle-stroke-color': '#0a0b0f' } })
      m.addSource('veh-lbl', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'veh-labels', type: 'symbol', source: 'veh-lbl',
        filter: ['any', ['get', 'is_phone'], ['in', ['get', 'kind'], ['literal', ['ambulance', 'fire_truck']]]],
        layout: { 'text-field': ['get', 'id'], 'text-size': 11, 'text-offset': [0, -1.4], 'text-font': ['Open Sans Regular'] },
        paint: { 'text-color': '#fff', 'text-halo-color': '#000', 'text-halo-width': 1.4 } })
      ready.current = true
      // breathing halo (skipped when the user prefers reduced motion)
      if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
        const t0 = performance.now()
        const loop = now => {
          const k = (Math.sin((now - t0) / 380) + 1) / 2
          m.setPaintProperty('veh-halo', 'circle-radius', 13 + k * 9)
          m.setPaintProperty('veh-halo', 'circle-opacity', 0.65 - k * 0.4)
          raf.current = requestAnimationFrame(loop)
        }
        raf.current = requestAnimationFrame(loop)
      }
    })
    m.on('click', e => {
      if (!closeRef.current) return
      post('/api/operator/close_road', { lat: e.lngLat.lat, lon: e.lngLat.lng }).then(onClosed)
    })
  }, [s.mapData])

  // vehicles: 5 Hz, straight into the map source
  useEffect(() => s.onVehicles(vs => {
    if (!ready.current) return
    const data = fc(vs.map(v => pt(v.lon, v.lat, v)))
    map.current.getSource('veh').setData(data)
    map.current.getSource('veh-lbl').setData(data)
  }), [])

  // incident layers
  useEffect(() => {
    if (!ready.current || !map.current) return
    const m = map.current, inc = s.incident
    const zone = inc?.triage?.hazard_zone
    m.getSource('zone').setData(fc(zone ? [{ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [zone] } }] : []))
    const units = inc?.dispatch?.units || []
    m.getSource('routes').setData(fc(units.filter(u => !u.arrived).map(u => line(u.route, { color: u.unit_type === 'ambulance' ? '#ffffff' : C.red }))))
    m.getSource('closed').setData(fc((inc?.closed_roads || []).map(c => line(c))))
  }, [s.incident])

  useEffect(() => { if (map.current) map.current.getCanvas().style.cursor = closeMode ? 'crosshair' : '' }, [closeMode])
  return <div ref={ref} className="map" />
}
