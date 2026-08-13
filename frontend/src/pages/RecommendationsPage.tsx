import { useState } from 'react'
import { api, fmt } from '../api/client'
import { useApp } from '../App'
import { useApi } from '../hooks/useApi'
import { Badge, Card, Empty, Loader, Notice } from '../components/ui'
import type { Recommendation } from '../types'

const BOARDS = [
  { key: 'critical', label: '🔴 Critical', desc: 'Waste happening right now' },
  { key: 'high_impact', label: '🟠 High impact', desc: 'Largest estimated savings' },
  { key: 'quick_wins', label: '🟡 Quick wins', desc: 'Low effort, immediate results' },
  { key: 'long_term', label: '🔵 Long-term', desc: 'Upgrades & maintenance' },
]

const DIFF_ICON: Record<string, string> = { low: '🟢 Easy', medium: '🟡 Medium', high: '🔴 Complex' }

export default function RecommendationsPage() {
  const { facility } = useApp()
  const fid = facility?.id || 0
  const [board, setBoard] = useState<string | null>(null)

  const recs = useApi<Recommendation[]>(
    () => api.get(`/api/recommendations?facility_id=${fid}${board ? `&board=${board}` : ''}`),
    [fid, board],
  )

  const updateStatus = async (id: number, status: string) => {
    await api.post(`/api/recommendations/${id}/status?status=${status}`)
    recs.reload()
  }

  const list = recs.data || []
  const grouped = BOARDS.map((b) => ({ ...b, items: list.filter((r) => r.board === b.key) }))

  return (
    <div>
      <div className="flex spread wrap" style={{ marginBottom: 14 }}>
        <div className="flex wrap" style={{ gap: 6 }}>
          <button className={`btn ${board === null ? 'primary' : 'ghost'}`} onClick={() => setBoard(null)}>All</button>
          {BOARDS.map((b) => (
            <button key={b.key} className={`btn ${board === b.key ? 'primary' : 'ghost'}`} onClick={() => setBoard(b.key)}>{b.label}</button>
          ))}
        </div>
        {list.length > 0 && (
          <span className="small dim">
            Total estimated savings: <b className="mono" style={{ color: 'var(--green)' }}>{facility?.currency}{fmt(list.reduce((s, r) => s + r.est_cost_savings_per_month, 0), 0)}/month</b>
            {' '}· {fmt(list.reduce((s, r) => s + r.est_energy_savings_kwh_day, 0), 0)} kWh/day
          </span>
        )}
      </div>

      {recs.loading && <Loader text="Running the recommendation engine…" />}
      {!recs.loading && list.length === 0 && (
        <Empty icon="✦" text="No recommendations yet — run the analysis pipeline (Data Import page or Settings) to generate evidence-based actions." />
      )}

      {grouped.map((g) =>
        g.items.length > 0 ? (
          <div key={g.key}>
            <div className="section-title">{g.label} <span className="muted small" style={{ fontWeight: 400 }}>— {g.desc}</span> <span className="rule" /></div>
            <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(380px, 1fr))' }}>
              {g.items.map((r) => (
                <div className="rec-card" key={r.id}>
                  <div className="head">
                    <div style={{ flex: 1 }}>
                      <h4>{r.title}</h4>
                      <div className="flex wrap" style={{ gap: 6 }}>
                        <Badge level={r.priority === 'critical' ? 'critical' : r.priority === 'high' ? 'high' : r.priority === 'medium' ? 'medium' : 'info'}>{r.priority}</Badge>
                        <Badge level="cyan">{r.category}</Badge>
                        <Badge level="info">{DIFF_ICON[r.difficulty] || r.difficulty}</Badge>
                      </div>
                    </div>
                    {r.equipment_name && <Badge level="green">⚙ {r.equipment_name}</Badge>}
                  </div>
                  <div className="prob">{r.problem}</div>
                  <ul className="ev" style={{ margin: '4px 0', paddingLeft: 16 }}>
                    {r.evidence.slice(0, 3).map((e, i) => <li key={i}>{e}</li>)}
                  </ul>
                  <div className="action">→ {r.action}</div>
                  <div className="sav">
                    <span>⚡ <b style={{ color: 'var(--cyan)' }}>{fmt(r.est_energy_savings_kwh_day, 1)}</b> kWh/day</span>
                    <span>{facility?.currency} <b style={{ color: 'var(--green)' }}>{fmt(r.est_cost_savings_per_month, 0)}</b>/mo</span>
                    <span>🎯 <b>{Math.round(r.confidence * 100)}%</b> conf</span>
                  </div>
                  <details style={{ marginTop: 8 }} className="small dim">
                    <summary style={{ cursor: 'pointer' }}>Assumptions ({r.assumptions.length})</summary>
                    <ul style={{ paddingLeft: 16, margin: '6px 0' }}>
                      {r.assumptions.map((a, i) => <li key={i}>{a}</li>)}
                    </ul>
                  </details>
                  <div className="flex" style={{ marginTop: 10 }}>
                    {r.status === 'open' && (
                      <>
                        <button className="btn ghost" onClick={() => updateStatus(r.id, 'planned')}>📌 Plan</button>
                        <button className="btn primary" onClick={() => updateStatus(r.id, 'done')}>✓ Mark done</button>
                      </>
                    )}
                    {r.status === 'planned' && (
                      <>
                        <button className="btn primary" onClick={() => updateStatus(r.id, 'done')}>✓ Complete</button>
                        <button className="btn ghost" onClick={() => updateStatus(r.id, 'open')}>Reopen</button>
                      </>
                    )}
                    {r.status === 'done' && <Badge level="green">✓ Done</Badge>}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : null,
      )}

      <Notice kind="info" style={{ marginTop: 16 }}>
        Every recommendation is generated by a hybrid engine: <b>ML/data detects the problem → rules select actions → the deterministic savings engine quantifies
        the impact → the AI writes the explanation.</b> Savings figures are always estimates with stated assumptions — never invented.
      </Notice>
    </div>
  )
}
