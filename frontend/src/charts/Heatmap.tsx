import { useMemo } from 'react'

interface Props {
  days: string[]
  cells: { day: string; hour: number; value: number }[]
  metric: string
  fmt?: (v: number) => string
}

function colorFor(ratio: number, metric: string): string {
  if (metric === 'anomaly') {
    // deviation-based: green (normal) -> yellow -> red
    if (ratio < 0.15) return 'rgba(52,211,153,0.35)'
    if (ratio < 0.4) return 'rgba(251,191,36,0.55)'
    return 'rgba(248,113,113,0.75)'
  }
  // intensity scale: dark blue -> cyan -> yellow -> red
  if (ratio < 0.2) return 'rgba(56,189,248,0.18)'
  if (ratio < 0.45) return 'rgba(56,189,248,0.55)'
  if (ratio < 0.7) return 'rgba(45,212,191,0.7)'
  if (ratio < 0.9) return 'rgba(251,191,36,0.8)'
  return 'rgba(248,113,113,0.9)'
}

export default function Heatmap({ days, cells, metric, fmt }: Props) {
  const byDay = useMemo(() => {
    const map = new Map<string, Map<number, number>>()
    for (const c of cells) {
      if (!map.has(c.day)) map.set(c.day, new Map())
      map.get(c.day)!.set(c.hour, c.value)
    }
    return map
  }, [cells])

  const max = useMemo(() => Math.max(...cells.map((c) => c.value), 1), [cells])
  const fmtv = fmt || ((v: number) => v.toFixed(0))

  const showDays = days.slice(-Math.min(35, days.length))

  return (
    <div>
      <div className="heatmap">
        {showDays.map((day) => (
          <div className="heat-row" key={day}>
            <div className="day-label">{new Date(day + 'T00:00').toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}</div>
            {Array.from({ length: 24 }, (_, h) => {
              const v = byDay.get(day)?.get(h)
              const ratio = v === undefined ? 0 : v / max
              return (
                <div
                  key={h}
                  className="heat-cell"
                  title={v === undefined ? 'no data' : `${day} ${String(h).padStart(2, '0')}:00 — ${fmtv(v)} ${metric === 'cost' ? '₹' : metric === 'kw' ? 'kW' : 'kWh'}`}
                  style={{ background: v === undefined ? 'rgba(148,163,184,0.06)' : colorFor(ratio, metric) }}
                />
              )
            })}
          </div>
        ))}
      </div>
      <div className="heat-legend">
        <span>Low</span>
        {[0.1, 0.35, 0.6, 0.85, 1].map((r) => (
          <span key={r} style={{ width: 14, height: 10, borderRadius: 2, background: colorFor(r, metric), display: 'inline-block' }} />
        ))}
        <span>High</span>
        <span style={{ marginLeft: 'auto' }}>Rows = days · Columns = hours</span>
      </div>
    </div>
  )
}
