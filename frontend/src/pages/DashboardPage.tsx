import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { api, fmt, fmtChange, fmtDate, fmtTime } from '../api/client'
import { useApp } from '../App'
import { useApi } from '../hooks/useApi'
import { Card, Empty, KpiCard, Loader, Notice, SevBadge, Badge } from '../components/ui'
import LineChart from '../charts/LineChart'
import BarChart from '../charts/BarChart'
import Donut from '../charts/Donut'
import type { Anomaly, Forecast, Summary } from '../types'

const EQUIP_COLORS: Record<string, string> = {
  'HVAC-01': '#38bdf8',
  'HVAC-02': '#60a5fa',
  'Compressor-01': '#fbbf24',
  'Pump-01': '#a78bfa',
  'Machine-A': '#2dd4bf',
  'Machine-B': '#f472b6',
  Lighting: '#facc15',
  'Office Equipment': '#94a3b8',
}

export default function DashboardPage() {
  const { facility, anomalyCounts } = useApp()
  const fid = facility?.id || 0

  const summary = useApi<Summary>(() => api.get(`/api/energy/summary?facility_id=${fid}&days=14`), [fid])
  const live = useApi<any>(() => api.get(`/api/energy/live?facility_id=${fid}`), [fid])
  const profile = useApi<any>(() => api.get(`/api/energy/load-profile?facility_id=${fid}&days=14`), [fid])
  const hourly = useApi<any>(() => api.get(`/api/energy/hourly?facility_id=${fid}&days=3`), [fid])
  const forecast = useApi<Forecast>(() => api.get(`/api/forecast?facility_id=${fid}&horizon=24h`), [fid])
  const anomalies = useApi<Anomaly[]>(() => api.get(`/api/anomalies?facility_id=${fid}&days=14`), [fid])
  const equip = useApi<any>(() => api.get(`/api/equipment/consumption?facility_id=${fid}&days=14`), [fid])
  const baseLoad = useApi<any>(() => api.get(`/api/energy/base-load?facility_id=${fid}&days=7`), [fid])
  const peak = useApi<any>(() => api.get(`/api/energy/peak?facility_id=${fid}&days=30`), [fid])

  const headline = useMemo(() => {
    if (!summary.data || !summary.data.kpis.length) return null
    const today = summary.data.kpis[0]
    if (today.change_pct === null || today.change_pct === undefined) return null
    const above = today.change_pct > 0
    return {
      above,
      pct: Math.abs(today.change_pct),
      text: above
        ? `Today's consumption is ${Math.abs(today.change_pct).toFixed(0)}% above the expected level for this time of day.`
        : `Today's consumption is running ${Math.abs(today.change_pct).toFixed(0)}% below the expected level for this time of day.`,
    }
  }, [summary.data])

  // hourly chart: last 48h actual + baseline + forecast overlay
  const chartData = useMemo(() => {
    if (!hourly.data || !forecast.data) return null
    const pts = (hourly.data.points || []).slice(-48)
    const x = pts.map((p: any) => p.t)
    const actual = pts.map((p: any) => p.value)
    const baseline = pts.map((p: any) => p.baseline)
    const fc = forecast.data.points.map((p) => p.predicted_kwh)
    const fcLow = forecast.data.points.map((p) => p.lower_kwh)
    const fcHigh = forecast.data.points.map((p) => p.upper_kwh)
    return { x, actual, baseline, fc, fcLow, fcHigh }
  }, [hourly.data, forecast.data])

  const donutData = useMemo(() => {
    if (!equip.data?.equipment) return []
    return equip.data.equipment
      .filter((e: any) => e.energy_kwh_last_14d > 0)
      .map((e: any) => ({
        label: e.name,
        value: e.energy_kwh_last_14d,
        color: EQUIP_COLORS[e.name] || '#64748b',
      }))
  }, [equip.data])

  if (summary.loading) return <Loader text="Loading energy intelligence…" />

  return (
    <div>
      {/* Headline insight */}
      {headline && (
        <Notice kind={headline.above ? 'warn' : 'info'}>
          <b style={{ fontSize: 13 }}>{headline.text}</b>
          <span style={{ marginLeft: 8 }}>— computed against the time-of-day baseline from the last 8 weeks.</span>
          {headline.above && <Link to="/anomalies" style={{ marginLeft: 8 }}>Open Anomaly Center →</Link>}
        </Notice>
      )}

      <div className="grid kpis" style={{ marginTop: 14 }}>
        {summary.data?.kpis.map((k) => (
          <KpiCard key={k.label} label={k.label} value={k.value} unit={k.unit}
            change={k.change_pct} goodWhen={k.good_when as 'lower' | 'higher' | 'neutral'} />
        ))}
      </div>

      <div className="grid cols-3-2" style={{ marginTop: 14 }}>
        <Card title="Consumption · Baseline · Forecast" sub="Last 48 hours actual vs expected, next 24h forecast (90% interval)"
          actions={<div className="legend">
            <span className="item"><span className="sw" style={{ background: '#2dd4bf' }} />Actual</span>
            <span className="item"><span className="sw" style={{ background: '#5b6d88' }} />Baseline</span>
            <span className="item"><span className="sw" style={{ background: '#38bdf8', borderTop: '2px dashed #38bdf8' }} />Forecast</span>
          </div>}>
          {chartData ? (
            <LineChart
              x={chartData.x}
              series={{ actual: chartData.actual, baseline: chartData.baseline, fc: chartData.fc }}
              defs={[
                { key: 'actual', label: 'Actual', color: '#2dd4bf', area: true },
                { key: 'baseline', label: 'Baseline', color: '#5b6d88', dashed: true },
                { key: 'fc', label: 'Forecast', color: '#38bdf8', dotted: true },
              ]}
              band={{ low: chartData.fcLow, high: chartData.fcHigh }}
              yLabel="kWh/h"
              xFmt={(t: string | number) => new Date(String(t)).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit' })}
            />
          ) : <Loader />}
        </Card>

        <Card title="Consumption by equipment" sub="Last 14 days · share of facility total">
          {donutData.length ? (
            <div className="flex" style={{ gap: 18 }}>
              <Donut data={donutData} centerValue={fmt(equip.data?.total_facility_kwh, 0)} centerLabel="kWh" />
              <div style={{ flex: 1, minWidth: 0 }}>
                {(donutData as { label: string; value: number; color: string }[]).slice(0, 7).map((d) => (
                  <div key={d.label} className="flex" style={{ margin: '5px 0', fontSize: 12 }}>
                    <span style={{ width: 8, height: 8, borderRadius: 2, background: d.color, flexShrink: 0 }} />
                    <span className="muted" style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{d.label}</span>
                    <b className="mono">{((d.value / (equip.data?.total_facility_kwh || 1)) * 100).toFixed(0)}%</b>
                  </div>
                ))}
              </div>
            </div>
          ) : <Empty text="No equipment data" />}
        </Card>
      </div>

      <div className="grid cols-2" style={{ marginTop: 14 }}>
        <Card title="24-hour load profile" sub="Average & peak demand by hour of day (14-day window)">
          {profile.data?.points ? (
            <BarChart
              labels={profile.data.points.map((p: any) => String(p.hour).padStart(2, '0'))}
              values={profile.data.points.map((p: any) => p.avg_kw)}
              color="#2dd4bf"
              highlight={(i) => !!profile.data.points[i]?.is_peak_period}
              yFmt={(v) => `${v.toFixed(0)} kW`}
              xFmt={(v, i) => (i % 2 === 0 ? v : '')}
            />
          ) : <Loader />}
          <div className="flex wrap small dim" style={{ gap: 14 }}>
            <span><span style={{ color: 'var(--cyan)' }}>■</span> Average demand</span>
            <span><span style={{ color: 'var(--red)' }}>■</span> Peak period</span>
            <span>Operating window: {facility?.operating_start}–{facility?.operating_end}</span>
          </div>
        </Card>

        <div className="flex col" style={{ gap: 14 }}>
          <Card title="Live electrical panel" sub="Last-known readings — historical/simulated, not live IoT">
            {live.data?.available ? (
              <div className="grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
                {[
                  ['Power', `${fmt(live.data.power_kw, 1)} kW`, '#2dd4bf'],
                  ['Energy (h)', `${fmt(live.data.energy_kwh, 1)} kWh`, '#38bdf8'],
                  ['Voltage', `${fmt(live.data.voltage, 0)} V`, '#a78bfa'],
                  ['Current', `${fmt(live.data.current_a, 1)} A`, '#fbbf24'],
                  ['Power factor', fmt(live.data.power_factor, 2), '#f472b6'],
                  ['Frequency', `${fmt(live.data.frequency_hz, 2)} Hz`, '#94a3b8'],
                ].map(([label, value, color]) => (
                  <div key={label as string} style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 10, padding: '9px 10px' }}>
                    <div className="small dim">{label}</div>
                    <div className="mono" style={{ color: color as string, fontWeight: 600, fontSize: 15 }}>{value}</div>
                  </div>
                ))}
              </div>
            ) : <Empty text="No readings available" />}
            {live.data?.timestamp && (
              <div className="small dim" style={{ marginTop: 8 }}>
                Sampled {fmtDate(live.data.timestamp)} {fmtTime(live.data.timestamp)} · {live.data.label}
              </div>
            )}
          </Card>

          <div className="grid cols-2">
            <Card title="Peak demand" sub="Last 30 days">
              {peak.data?.peak_kw ? (
                <div>
                  <div className="mono" style={{ fontSize: 26, fontWeight: 700 }}>{fmt(peak.data.peak_kw, 1)} <span className="unit small">kW</span></div>
                  <div className="small muted">{peak.data.peak_window} · normal peak {fmt(peak.data.normal_peak_kw, 1)} kW</div>
                  <div className="small" style={{ color: peak.data.excess_pct > 10 ? 'var(--yellow)' : 'var(--text-dim)' }}>
                    {peak.data.excess_pct > 0 ? `+${peak.data.excess_pct}% excess` : 'at normal levels'}
                  </div>
                </div>
              ) : <Loader />}
            </Card>
            <Card title="Non-operating hours" sub="Last 7 days">
              {baseLoad.data ? (
                <div>
                  <div className="mono" style={{ fontSize: 26, fontWeight: 700 }}>{fmt(baseLoad.data.non_operating_energy_kwh, 0)} <span className="unit small">kWh</span></div>
                  <div className="small muted">outside {facility?.operating_start}–{facility?.operating_end}</div>
                  <div className="small" style={{ color: 'var(--yellow)' }}>
                    ≈ {facility?.currency}{fmt(baseLoad.data.avoidable_monthly_cost, 0)}/mo avoidable (est.)
                  </div>
                </div>
              ) : <Loader />}
            </Card>
          </div>
        </div>
      </div>

      {/* Anomaly snapshot */}
      <div className="section-title">Active anomalies <span className="rule" /></div>
      <div className="grid cols-3" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))' }}>
        {anomalies.data && anomalies.data.length > 0 ? (
          anomalies.data.slice(0, 6).map((a) => (
            <Card key={a.id}>
              <div className="flex spread" style={{ marginBottom: 8 }}>
                <SevBadge severity={a.severity} />
                <span className="badge info">{a.anomaly_type.replace(/_/g, ' ')}</span>
              </div>
              <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>{a.description}</div>
              <div className="flex spread small dim" style={{ marginTop: 10 }}>
                <span>{fmtDate(a.start_time)} {fmtTime(a.start_time)}</span>
                <span><b className="mono" style={{ color: 'var(--red)' }}>{a.deviation_pct > 0 ? '+' : ''}{fmt(a.deviation_pct, 0)}%</b></span>
              </div>
            </Card>
          ))
        ) : (
          <Card><Empty icon="✓" text="No anomalies in the last 14 days — efficiency is looking good." /></Card>
        )}
        {anomalyCounts && anomalyCounts.total > 6 && (
          <Card className="flex col" style={{ justifyContent: 'center', textAlign: 'center' }}>
            <div style={{ fontSize: 30, fontWeight: 700, fontFamily: 'var(--mono)' }}>{anomalyCounts.total - 6}+</div>
            <div className="muted small">more anomalies</div>
            <Link to="/anomalies" className="btn primary" style={{ marginTop: 10, justifyContent: 'center' }}>Open Anomaly Center</Link>
          </Card>
        )}
      </div>

      <div className="section-title">Energy intelligence <span className="rule" /></div>
      <div className="grid cols-3" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))' }}>
        <Card title="⚡ Insight" sub="Auto-discovered from data">
          <div className="small" style={{ color: 'var(--text-muted)' }}>
            {typeof summary.data?.data_quality?.week_over_week_pct === 'number' && (
              <p>Consumption is <b style={{ color: (summary.data.data_quality.week_over_week_pct as number) > 0 ? 'var(--red)' : 'var(--green)' }}>
                {fmtChange(summary.data.data_quality.week_over_week_pct as number)}</b> week-over-week.
              </p>
            )}
            <p>Load factor <b>{summary.data?.kpis.find((k) => k.label === 'Load Factor')?.value ?? '—'}%</b> — higher is better (smoother demand profile).</p>
            <p>Data: {fmt(summary.data?.data_points, 0)} hourly readings · {summary.data?.is_demo_data ? <Badge level="high">demo dataset</Badge> : 'uploaded dataset'}</p>
          </div>
        </Card>
        <Card title="◔ Next 24h" sub="Seasonal-naive + trend model">
          {forecast.data && forecast.data.points.length ? (
            <div>
              <div className="mono" style={{ fontSize: 24, fontWeight: 700 }}>{fmt(forecast.data.total_predicted_kwh, 0)} <span className="unit small">kWh</span></div>
              <div className="small muted">Peak ≈ {fmt(forecast.data.peak_kw, 1)} kW · cost ≈ {facility?.currency}{fmt(forecast.data.expected_cost, 0)}</div>
              {forecast.data.vs_recent_pct !== null && forecast.data.vs_recent_pct !== undefined && (
                <div className="small" style={{ color: forecast.data.vs_recent_pct > 5 ? 'var(--yellow)' : 'var(--text-dim)' }}>
                  {forecast.data.vs_recent_pct > 0 ? '▲' : '▼'} {fmtChange(forecast.data.vs_recent_pct)} vs recent daily average
                </div>
              )}
              <Link to="/forecast" className="btn ghost" style={{ marginTop: 8 }}>Full forecast →</Link>
            </div>
          ) : <Loader />}
        </Card>
        <Card title="✦ Top recommendation">
          <Link to="/recommendations" style={{ textDecoration: 'none', color: 'inherit' }}>
            <div className="small" style={{ color: 'var(--text-muted)' }}>
              Open the Recommendations board to see prioritized, evidence-based actions with quantified savings.
            </div>
            <div className="btn primary" style={{ marginTop: 10 }}>Review recommendations →</div>
          </Link>
        </Card>
      </div>
    </div>
  )
}
