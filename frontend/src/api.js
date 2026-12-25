// Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
// API base: configurable for the hosted backend, defaults to local dev.
const BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8755'

async function post(path, body) {
  const r = await fetch(BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await r.json()
  if (!r.ok) throw new Error(data.error || `request failed (${r.status})`)
  return data
}

export const plan = (body) => post('/api/plan', body)
export const heatmap = (body) => post('/api/heatmap', body)
