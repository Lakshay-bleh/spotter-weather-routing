// Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
import React, { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import { plan as planApi } from './api.js'

const RISK_COLOR = {
  Low: '#16a34a', Moderate: '#eab308', High: '#f97316', Severe: '#dc2626', 'No Travel': '#7f1d1d',
}
const ROUTE_COLORS = ['#064A56', '#9333ea', '#0ea5e9']

// 'YYYY-MM-DDTHH:00' in wall-clock time, `hours` after `from`.
function localPlus(from, hours) {
  const d = new Date(from); d.setHours(d.getHours() + hours, 0, 0, 0)
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:00`
}

function Bar({ s }) {
  const total = Math.max(s.low_miles + s.moderate_miles + s.high_miles + s.severe_miles, 1)
  const seg = (v, c) => v > 0 && <span key={c} style={{ width: `${(v / total) * 100}%`, background: c }} />
  return <div className="bar">
    {seg(s.low_miles, RISK_COLOR.Low)}{seg(s.moderate_miles, RISK_COLOR.Moderate)}
    {seg(s.high_miles, RISK_COLOR.High)}{seg(s.severe_miles, RISK_COLOR.Severe)}
  </div>
}

export default function App() {
  const mapRef = useRef(null)
  const layersRef = useRef({ routes: [], checkpoints: [], heat: null })
  const [form, setForm] = useState({
    origin: 'Denver, CO', destination: 'Salt Lake City, UT',
    departure: localPlus(new Date(), 1), load_lb: 42000, spacing_miles: 25,
  })
  const [result, setResult] = useState(null)
  const [active, setActive] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [hour, setHour] = useState(0)
  const [showHeat, setShowHeat] = useState(false)

  // Init map once.
  useEffect(() => {
    const map = L.map('map', { zoomControl: true }).setView([39.5, -98.35], 4)
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
      { attribution: '© OpenStreetMap', maxZoom: 18 }).addTo(map)
    const heat = map.createPane('heat')
    Object.assign(heat.style, { zIndex: 350, opacity: 0.5, filter: 'blur(9px)', pointerEvents: 'none' })
    mapRef.current = map
    return () => map.remove()
  }, [])

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  function clearRoutes() {
    const L_ = layersRef.current
    L_.routes.forEach((l) => l.remove()); L_.checkpoints.forEach((l) => l.remove())
    L_.routes = []; L_.checkpoints = []
  }

  function drawRoutes(data, focus = null) {
    clearRoutes()
    const map = mapRef.current
    data.routes.forEach((r, i) => {
      const latlngs = r.geometry.map((c) => [c[1], c[0]])
      const isRec = r.recommended
      const dim = focus !== null && focus !== i
      const line = L.polyline(latlngs, {
        color: isRec ? '#15803d' : ROUTE_COLORS[i % 3],
        weight: isRec ? 6 : 4, opacity: dim ? 0.25 : (isRec ? 0.95 : 0.7),
      }).addTo(map)
      layersRef.current.routes.push(line)
      if (!dim) r.checkpoints.forEach((cp) => {
        const m = L.circleMarker([cp.lat, cp.lng], {
          radius: 5, color: '#fff', weight: 1, fillColor: RISK_COLOR[cp.risk], fillOpacity: 0.95,
        }).addTo(map).bindPopup(
          `<b>Mile ${cp.miles_from_start}</b> — <span style="color:${RISK_COLOR[cp.risk]}"><b>${cp.risk}</b></span><br>` +
          `ETA ${cp.eta.replace('T', ' ')}<br>Wind ${cp.wind_mph} mph · Rain ${cp.rain_in_hr} in/hr · Snow ${cp.snow_in_hr} in/hr`)
        layersRef.current.checkpoints.push(m)
      })
    })
    const all = data.routes[focus ?? data.recommended_index]
    if (all) map.fitBounds(L.polyline(all.geometry.map((c) => [c[1], c[0]])).getBounds().pad(0.15))
  }

  async function onPlan(e) {
    e?.preventDefault()
    setLoading(true); setError(''); setResult(null); setActive(null); setShowHeat(false)
    if (layersRef.current.heat) { layersRef.current.heat.remove(); layersRef.current.heat = null }
    try {
      const data = await planApi({ ...form, load_lb: Number(form.load_lb), spacing_miles: Number(form.spacing_miles) })
      setResult(data); setActive(data.recommended_index); drawRoutes(data, null)
    } catch (err) { setError(err.message) } finally { setLoading(false) }
  }

  // Heatmap slider: every hour is already in the plan, so just redraw.
  useEffect(() => {
    if (!showHeat || !result) return
    // A density heatmap adds up nearby points, so calm weather would look red.
    // Blurred discs in the risk colour keep the colour true; worst risk on top.
    layersRef.current.heat?.remove()
    const pts = result.heat.map((p) => ({ ...p, rank: p.ranks[hour] ?? 0 })).sort((x, y) => x.rank - y.rank)
    layersRef.current.heat = L.layerGroup(pts.map((p) => L.circleMarker([p.lat, p.lng], {
      pane: 'heat', radius: 24, stroke: false, interactive: false,
      fillColor: Object.values(RISK_COLOR)[p.rank], fillOpacity: 1,
    }))).addTo(mapRef.current)
  }, [hour, showHeat, result])
  const heatWhen = result ? localPlus(result.departure, hour) : ''

  function toggleHeat() {
    const next = !showHeat; setShowHeat(next)
    if (!next && layersRef.current.heat) { layersRef.current.heat.remove(); layersRef.current.heat = null }
  }

  return (
    <div className="app">
      <div className="panel">
        <h1>Weather-Aware Truck Routing</h1>
        <div className="sub">Safest route by weather, load weight and ETA.</div>
        <form onSubmit={onPlan}>
          <label>Origin</label><input value={form.origin} onChange={set('origin')} />
          <label>Destination</label><input value={form.destination} onChange={set('destination')} />
          <label>Departure</label><input type="datetime-local" value={form.departure} onChange={set('departure')} />
          <div className="row">
            <div><label>Load (lb)</label><input type="number" value={form.load_lb} onChange={set('load_lb')} /></div>
            <div><label>Checkpoint spacing</label>
              <select value={form.spacing_miles} onChange={set('spacing_miles')}>
                <option value={10}>Every 10 mi</option><option value={25}>Every 25 mi</option><option value={50}>Every 50 mi</option>
              </select></div>
          </div>
          <button disabled={loading}>{loading ? 'Planning…' : 'Plan route'}</button>
        </form>
        {error && <div className="err">{error}</div>}

        {result && result.routes.map((r, i) => (
          <div key={i} className={'card' + (r.recommended ? ' rec' : '') + (active === i ? ' active' : '')}
               onClick={() => { setActive(i); drawRoutes(result, i) }}>
            <h3>Route {i + 1}{r.via && ` via ${r.via}`}
              {r.recommended && <span className="badge">Recommended</span>}
              {r.summary.no_travel && <span className="badge no">No-Travel segment</span>}
            </h3>
            <div className="meta"><b>{r.distance_miles} mi</b> · {r.duration_hours} h · {r.checkpoints.length} checkpoints</div>
            <Bar s={r.summary} />
            <div className="meta">Severe <b>{r.summary.severe_miles}</b> mi · High <b>{r.summary.high_miles}</b> mi · avg risk <b>{r.summary.avg_risk}</b></div>
          </div>
        ))}

        {result && (
          <div className="heat">
            <div className="t">Weather heatmap <button style={{ width: 'auto', padding: '4px 10px', margin: '0 0 0 8px', fontSize: 12 }} onClick={toggleHeat}>{showHeat ? 'Hide' : 'Show'}</button></div>
            {showHeat && <>
              <label>Forecast time: +{hour} h {heatWhen && `(${heatWhen.replace('T', ' ')})`}</label>
              <input className="slider" type="range" min="0" max="48" value={hour} onChange={(e) => setHour(Number(e.target.value))} />
              <div className="when">Slide 0–48 h to see the storm move along the corridor.</div>
            </>}
          </div>
        )}

        {result && <div className="legend">
          {Object.entries(RISK_COLOR).map(([k, c]) => <span key={k}><i style={{ background: c }} />{k}</span>)}
        </div>}
        <div className="foot">© 2026 Lakshay Jain. Evaluation only. Routing: OSRM · Weather: Open-Meteo.</div>
      </div>
      <div id="map" />
    </div>
  )
}
