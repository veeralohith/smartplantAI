import { useState } from 'react'
import { api, fmt } from '../api/client'
import { useApp } from '../App'
import { useApi } from '../hooks/useApi'
import { Badge, Card, Empty, Loader, Notice, SevBadge } from '../components/ui'
import LineChart from '../charts/LineChart'
import Donut from '../charts/Donut'
import type { Equipment } from '../types'

const CAT_ICON: Record<string, string> = {
  hvac: '❄️', lighting: '💡', machinery: '⚙️', compressor: '🫁', pump: '💧', office: '🖥', other: '🔌',
}
const COLORS = ['#2dd4bf', '#38bdf8', '#fbbf24', '#a78bfa', '#f472b6', '#facc15', '#94a3b8', '#60a5fa']

export default function EquipmentPage() {
  const { facility } = useApp()
  const fid = facility?.id || 0
  const [selected, setSelected] = useState<number | null>(null)

  const equip = useApi<Equipment[]>(() => api.get(`/api/equipment?facility_id=${fid}`), [fid])
  const overview = useApi<any>(() => api.get(`/api/equipment/consumption?facility_id=${fid}&days=14`), [fid])
  const analysis = useApi<any>(
    () => (selected ? api.get(`/api/equipment/${selected}/analysis?days=60`) : Promise.resolve(null)),
    [fid, selected],
  )

  const list = equip.data || []
  const colorFor = (name: string) => {
    const idx = list.findIndex((e) => e.name === name)
    return COLORS[idx % COLORS.length]
  }

  const detail = analysis.data
  const detailEquip = detail?.equipment

  return (
    <div>
      <Notice kind="info">Equipment-level metering lets WattWise detect overconsumption, excessive runtime, idle operation and schedule violations per machine.</Notice>

      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', marginTop: 14 }}>
        {(overview.data?.equipment || []).map((o: any) => (
          <div
            key={o.id}
            className="equip-card"
            onClick={() => setSelected(o.id)}
            style={{ borderColor: selected === o.id ? 'rgba(45,212,191,0.5)' : undefined }}
          >
            <div className="name">
              <span>{CAT_ICON[o.category] || '🔌'}</span> {o.name}
              {o.current_power_kw !== null && o.current_power_kw !== undefined && o.current_power_kw > 1.5 ? (
                <Badge level="green">ON</Badge>
              ) : <Badge level="info">standby</Badge>}
            </div>
            <div className="stat"><span>14-day energy</span><b>{fmt(o.energy_kwh_last_14d, 0)} kWh</b></div>
            <div className="stat"><span>Share of facility</span><b>{o.share_pct ?? '—'}%</b></div>
            <div className="stat"><span>Peak</span><b>{fmt(o.peak_kw, 1)} kW</b></div>
            <div className="stat"><span>Current</span><b>{o.current_power_kw !== null && o.current_power_kw !== undefined ? `${fmt(o.current_power_kw, 1)} kW` : '—'}</b></div>
          </div>
        ))}
      </div>

      {detail && (
        <Card title={`${detailEquip?.name} — deep analysis`} sub="60 days · consumption, efficiency, anomalies, schedule"
          actions={<button className="btn ghost" onClick={() => setSelected(null)}>✕ Close</button>}
          style={{ marginTop: 16 }}>
          <div className="grid cols-3" style={{ marginBottom: 14 }}>
            <Mini label="Current power" value={`${fmt(detail.current_power_kw, 1)} kW`} />
            <Mini label="Historical average" value={`${fmt(detail.historical_avg_kw, 1)} kW`} />
            <Mini label="Load-factor efficiency" value={`${fmt(detail.efficiency_pct, 0)}%`} />
            <Mini label="Period consumption" value={`${fmt(detail.consumption_period_kwh, 0)} kWh`} />
            <Mini label="Share of facility" value={`${fmt(detail.share_of_facility_pct, 0)}%`} />
            <Mini label="Schedule" value={`${detail.schedule?.start ?? '—'}–${detail.schedule?.end ?? '—'}`} />
          </div>

          <div className="flex spread wrap" style={{ marginBottom: 10 }}>
            <b style={{ fontSize: 13 }}>Consumption history (7 days)</b>
            {detail.anomalies_detected > 0
              ? <Badge level={detail.anomalies_detected > 2 ? 'critical' : 'high'}>{detail.anomalies_detected} anomalies detected</Badge>
              : <Badge level="green">No anomalies</Badge>}
          </div>
          <LineChart
            x={detail.hourly.map((p: any) => p.t)}
            series={{ v: detail.hourly.map((p: any) => p.value) }}
            defs={[{ key: 'v', label: 'Power (kW)', color: '#38bdf8', area: true }]}
            height={190}
            yLabel="kW"
            xFmt={(t) => new Date(String(t)).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}
          />

          {detail.anomalies?.length > 0 && (
            <>
              <div className="section-title">Anomalies for this equipment <span className="rule" /></div>
              {detail.anomalies.map((a: any) => (
                <div key={a.start_time} className="flex spread" style={{ borderBottom: '1px solid var(--border)', padding: '8px 0' }}>
                  <div>
                    <SevBadge severity={a.severity} />{' '}
                    <span className="small" style={{ color: 'var(--text-muted)' }}>{a.description}</span>
                  </div>
                  <b className="mono small" style={{ color: 'var(--red)' }}>{a.deviation_pct > 0 ? '+' : ''}{fmt(a.deviation_pct, 0)}%</b>
                </div>
              ))}
            </>
          )}

          {detail.potential_savings_per_month > 0 && (
            <Notice kind="warn" >
              Estimated recoverable waste for this equipment: <b>{facility?.currency}{fmt(detail.potential_savings_per_month, 0)}/month</b> (estimate).
            </Notice>
          )}
        </Card>
      )}

      {equip.loading && <Loader />}
      {!equip.loading && list.length === 0 && <Empty icon="⚙" text="No equipment configured yet — add equipment in Settings or load the demo." />}
    </div>
  )
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 10, padding: '10px 12px' }}>
      <div className="small dim">{label}</div>
      <div className="mono" style={{ fontWeight: 700, fontSize: 16, marginTop: 2 }}>{value}</div>
    </div>
  )
}
