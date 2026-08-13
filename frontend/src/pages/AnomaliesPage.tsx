import { useState } from 'react'
import { api, fmt, fmtDateTime } from '../api/client'
import { useApp } from '../App'
import { useApi } from '../hooks/useApi'
import { Card, Empty, Loader, Notice, Segmented, SevBadge, Badge } from '../components/ui'
import type { Anomaly } from '../types'

const TYPE_LABEL: Record<string, string> = {
  sudden_spike: 'Sudden spike',
  sustained_overconsumption: 'Sustained overconsumption',
  nighttime_waste: 'Nighttime waste',
  weekend_waste: 'Weekend waste',
  equipment_anomaly: 'Equipment anomaly',
  weather_adjusted_anomaly: 'Weather-adjusted anomaly',
}

export default function AnomaliesPage() {
  const { facility, refreshAlerts } = useApp()
  const fid = facility?.id || 0
  const [filter, setFilter] = useState('all')
  const [days, setDays] = useState(30)

  const anomalies = useApi<Anomaly[]>(
    () => api.get(`/api/anomalies?facility_id=${fid}&days=${days}${filter !== 'all' ? `&severity=${filter}` : ''}`),
    [fid, filter, days],
  )

  const counts = useApi<any>(() => api.get(`/api/anomalies/counts?facility_id=${fid}&days=${days}`), [fid, days])

  const setStatus = async (id: number, status: string) => {
    await api.post(`/api/anomalies/${id}/status?status=${status}`)
    anomalies.reload()
    refreshAlerts()
  }

  const list = anomalies.data || []
  const critical = list.filter((a) => a.severity === 'critical')
  const high = list.filter((a) => a.severity === 'high')
  const medium = list.filter((a) => a.severity === 'medium')
  const low = list.filter((a) => a.severity === 'low')

  return (
    <div>
      <div className="flex spread wrap" style={{ marginBottom: 14 }}>
        <div className="flex wrap">
          <Segmented
            options={[
              { value: 'all', label: 'All' },
              { value: 'critical', label: 'Critical' },
              { value: 'high', label: 'High' },
              { value: 'medium', label: 'Medium' },
              { value: 'low', label: 'Low' },
            ]}
            value={filter}
            onChange={setFilter}
          />
          <Segmented
            options={[{ value: '7', label: '7d' }, { value: '30', label: '30d' }, { value: '90', label: '90d' }]}
            value={String(days)}
            onChange={(v) => setDays(Number(v))}
          />
        </div>
        <div className="flex wrap" style={{ gap: 8 }}>
          <Badge level="critical">🔴 {counts.data?.critical ?? '–'} critical</Badge>
          <Badge level="high">🟠 {counts.data?.high ?? '–'} high</Badge>
          <Badge level="medium">🟡 {counts.data?.medium ?? '–'} medium</Badge>
          <Badge level="low">🔵 {counts.data?.low ?? '–'} low</Badge>
        </div>
      </div>

      {critical.length > 0 && (
        <div className="section-title">🔴 Critical anomalies <span className="rule" /></div>
      )}
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))' }}>
        {critical.map((a) => <AnomalyCard key={a.id} a={a} onStatus={setStatus} />)}
      </div>

      {high.length > 0 && <div className="section-title">🟠 High <span className="rule" /></div>}
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))' }}>
        {high.map((a) => <AnomalyCard key={a.id} a={a} onStatus={setStatus} />)}
      </div>

      {medium.length > 0 && <div className="section-title">🟡 Medium <span className="rule" /></div>}
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))' }}>
        {medium.map((a) => <AnomalyCard key={a.id} a={a} onStatus={setStatus} />)}
      </div>

      {low.length > 0 && <div className="section-title">🔵 Low <span className="rule" /></div>}
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))' }}>
        {low.map((a) => <AnomalyCard key={a.id} a={a} onStatus={setStatus} />)}
      </div>

      {!anomalies.loading && list.length === 0 && (
        <Empty icon="✓" text="No anomalies detected in this window. The ML engine (z-score + IQR + Isolation Forest) is watching." />
      )}
      {anomalies.loading && <Loader text="Scanning for anomalies…" />}

      <Notice kind="info" >
        <div>
          <b>How anomalies are detected:</b> the statistical engine compares every hour against a time-of-week baseline (median of the same weekday+hour),
          flags outliers with rolling z-scores, IQR and Isolation Forest, then groups consecutive hours into events. The AI explains them — it never invents them.
        </div>
      </Notice>
    </div>
  )
}

function AnomalyCard({ a, onStatus }: { a: Anomaly; onStatus: (id: number, status: string) => void }) {
  return (
    <Card>
      <div className="flex spread wrap" style={{ marginBottom: 8 }}>
        <SevBadge severity={a.severity} />
        <span className="badge info">{TYPE_LABEL[a.anomaly_type] || a.anomaly_type}</span>
        {a.equipment_name && <span className="badge cyan">⚙ {a.equipment_name}</span>}
      </div>
      <div style={{ fontSize: 12.5, color: 'var(--text-muted)', lineHeight: 1.55 }}>{a.description}</div>

      <div className="grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', gap: 6, margin: '10px 0' }}>
        <MiniStat label="Observed" value={`${fmt(a.observed_energy_kwh, 1)} kWh`} color="var(--red)" />
        <MiniStat label="Expected" value={`${fmt(a.expected_energy_kwh, 1)} kWh`} color="var(--text-muted)" />
        <MiniStat label="Deviation" value={`${a.deviation_pct > 0 ? '+' : ''}${fmt(a.deviation_pct, 1)}%`} color="var(--yellow)" />
      </div>

      <div className="small dim">{fmtDateTime(a.start_time)}{a.end_time && a.end_time !== a.start_time ? ` → ${fmtDateTime(a.end_time)}` : ''}</div>

      {a.probable_causes.length > 0 && (
        <div className="ev" style={{ marginTop: 8 }}>
          <div className="small" style={{ color: 'var(--text-dim)', fontWeight: 700, marginBottom: 3 }}>Probable causes (hypotheses)</div>
          <ul style={{ margin: 0, paddingLeft: 16 }}>
            {a.probable_causes.slice(0, 3).map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </div>
      )}

      <div className="flex" style={{ marginTop: 10 }}>
        {a.status === 'open' && (
          <>
            <button className="btn ghost" onClick={() => onStatus(a.id, 'acknowledged')}>Acknowledge</button>
            <button className="btn primary" onClick={() => onStatus(a.id, 'resolved')}>✓ Resolve</button>
          </>
        )}
        {a.status === 'acknowledged' && (
          <button className="btn primary" onClick={() => onStatus(a.id, 'resolved')}>✓ Mark resolved</button>
        )}
        {a.status === 'resolved' && <Badge level="green">Resolved</Badge>}
      </div>
    </Card>
  )
}

function MiniStat({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 8, padding: '6px 8px' }}>
      <div className="small dim">{label}</div>
      <div className="mono" style={{ fontSize: 12.5, fontWeight: 600, color }}>{value}</div>
    </div>
  )
}
