import React, { useEffect, useRef } from 'react'
import maplibregl from 'maplibre-gl'
import { post } from '../api'

const STYLE = {
  version: 8,
  glyphs: 'https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf',
  sources: { osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256,
    attribution: '© OpenStreetMap contributors' } },
  layers: [{ id: 'osm', type: 'raster', source: 'osm', paint: { 'raster-saturation': -1, 'raster-brightness-max': 0.32, 'raster-contrast': 0.1 } }],
}
const fc = features => ({ type: 'FeatureCollection', features })
const line = (coords, props = {}) => ({ type: 'Feature', properties: props, geometry: { type: 'LineString', coordinates: coords } })
const pt = (lon, lat, props = {}) => ({ type: 'Feature', properties: props, geometry: { type: 'Point', coordinates: [lon, lat] } })

const VEH_COLOR = ['match', ['get', 'state'],
  'yielding', '#22c55e', 'evacuating', '#facc15', 'queued', '#9ca3af', 'burning', '#ff3b1f',
  'responding', '#ffffff', 'on_scene', '#ffffff', '#60a5fa']

export default function MapView({ s, closeMode, onClosed }) {
  const ref = useRef(null)
  const map = useRef(null)
  const ready = useRef(false)
  const closeRef = useRef(closeMode)
  closeRef.current = closeMode

  useEffect(() => {
    if (!s.mapData || map.current) return
    const m = new maplibregl.Map({ container: ref.current, style: STYLE, center: s.mapData.center, zoom: 13.6, attributionControl: { compact: true } })
    map.current = m
    m.on('load', () => {
      m.addSource('roads', { type: 'geojson', data: fc(s.mapData.edges.map(e => line(e.coords, { name: e.name }))) })
      m.addLayer({ id: 'roads', type: 'line', source: 'roads', paint: { 'line-color': '#3b4252', 'line-width': 5 } })
      m.addSource('zone', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'zone-fill', type: 'fill', source: 'zone', paint: { 'fill-color': '#ff3b1f', 'fill-opacity': 0.16 } })
      m.addLayer({ id: 'zone-line', type: 'line', source: 'zone', paint: { 'line-color': '#ff3b1f', 'line-width': 1.5, 'line-dasharray': [2, 2] } })
      m.addSource('routes', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'routes-glow', type: 'line', source: 'routes', paint: { 'line-color': ['get', 'color'], 'line-width': 10, 'line-opacity': 0.25 } })
      m.addLayer({ id: 'routes', type: 'line', source: 'routes', paint: { 'line-color': ['get', 'color'], 'line-width': 3 } })
      m.addSource('closed', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'closed', type: 'line', source: 'closed', paint: { 'line-color': '#ff3b1f', 'line-width': 7, 'line-dasharray': [1, 1] } })
      m.addSource('pois', { type: 'geojson', data: fc(s.mapData.pois.map(p => pt(p.lon, p.lat, p))) })
      m.addLayer({ id: 'pois', type: 'circle', source: 'pois', paint: {
        'circle-radius': 7, 'circle-stroke-width': 2, 'circle-stroke-color': '#0b0d12',
        'circle-color': ['match', ['get', 'kind'], 'hospital', '#38bdf8', 'station', '#f97316', 'exit', '#a3e635', 'camera', '#e879f9', '#fff'] } })
      // labels use separate sources: if the glyph server is unreachable (offline hall), only labels disappear
      m.addSource('pois-lbl', { type: 'geojson', data: fc(s.mapData.pois.map(p => pt(p.lon, p.lat, p))) })
      m.addLayer({ id: 'poi-labels', type: 'symbol', source: 'pois-lbl', layout: { 'text-field': ['get', 'name'], 'text-size': 12, 'text-offset': [0, 1.3], 'text-font': ['Open Sans Regular'] },
        paint: { 'text-color': '#e5e7eb', 'text-halo-color': '#000', 'text-halo-width': 1.2 } })
      m.addSource('veh', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'veh', type: 'circle', source: 'veh', paint: {
        'circle-radius': ['case', ['get', 'is_phone'], 8, ['in', ['get', 'kind'], ['literal', ['ambulance', 'fire_truck']]], 9, ['==', ['get', 'kind'], 'tanker'], 11, 4.5],
        'circle-color': ['case', ['==', ['get', 'kind'], 'ambulance'], '#ffffff', ['==', ['get', 'kind'], 'fire_truck'], '#ef4444', VEH_COLOR],
        'circle-stroke-width': ['case', ['get', 'is_phone'], 3, 1], 'circle-stroke-color': ['case', ['get', 'is_phone'], '#e879f9', '#0b0d12'] } })
      m.addSource('veh-lbl', { type: 'geojson', data: fc([]) })
      m.addLayer({ id: 'veh-labels', type: 'symbol', source: 'veh-lbl',
        filter: ['any', ['get', 'is_phone'], ['in', ['get', 'kind'], ['literal', ['ambulance', 'fire_truck']]]],
        layout: { 'text-field': ['get', 'id'], 'text-size': 11, 'text-offset': [0, -1.4], 'text-font': ['Open Sans Regular'] },
        paint: { 'text-color': '#fff', 'text-halo-color': '#000', 'text-halo-width': 1.2 } })
      ready.current = true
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
    m.getSource('routes').setData(fc(units.filter(u => !u.arrived).map(u => line(u.route, { color: u.unit_type === 'ambulance' ? '#ffffff' : '#ef4444' }))))
    m.getSource('closed').setData(fc((inc?.closed_roads || []).map(c => line(c))))
  }, [s.incident])

  useEffect(() => { if (map.current) map.current.getCanvas().style.cursor = closeMode ? 'crosshair' : '' }, [closeMode])
  return <div ref={ref} className="map" />
}
