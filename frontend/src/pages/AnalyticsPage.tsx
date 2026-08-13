import { useMemo, useState } from 'react'
import { api, fmt, fmtChange } from '../api/client'
import { useApp } from '../App'
import { useApi } from '../hooks/useApi'
import { Card, Empty, Loader, Notice, Segmented } from '../components/ui'
import LineChart from '../charts/LineChart'
import BarChart from '../charts/BarChart'
import Heatmap from '../charts/Heatmap'

export default function AnalyticsPage() {
  const { facility } = useApp()
  const fid = facility?.id || 0
  const [view, setView] = useState('hourly')
  const [hmMetric, setHmMetric] = useState('kwh')
  const [hmDays, setHmDays] = useState(35)

  const hourly = useApi<any>(() => api.get(`/api/energy/hourly?facility_id=${fid}&days=7`), [fid])
  const daily = useApi<any>(() => api.get(`/api/energy/daily?facility_id=${fid}&days=60`), [fid])
  const heat = useApi<any>(() => api.get(`/api/energy/heatmap?facility_id=${fid}&days=${hmDays}&metric=${hmMetric}`), [fid, hmMetric, hmDays])
  const profile = useApi<any>(() => api.get(`/api/energy/load-profile?facility_id=${fid}&days=30`), [fid])
  const corr = useApi<any>(() => api.get(`/api/energy/correlation?facility_id=${fid}&days=45`), [fid])
  const intensity = useApi<any>(() => api.get(`/api/energy/intensity?facility_id=${fid}&days=60`), [fid])
  const peak = useApi<any>(() => api.get(`/api/energy/peak?facility_id=${fid}&days=90`), [fid])
  const baseLoad = useApi<any>(() => api.get(`/api/energy/base-load?facility_id=${fid}&days=30`), [fid])

  const hourlyChart = useMemo(() => {
    if (!hourly.data) return null
    const pts = hourly.data.points || []
    return {
      x: pts.map((p: any) => p.t),
      actual: pts.map((p: any) => p.value),
      baseline: pts.map((p: any) => p.baseline),
    }
  }, [hourly.data])

  const dailyChart = useMemo(() => {
    if (!daily.data) return null
    const pts = daily.data.points || []
    return {
      x: pts.map((p: any) => p.t),
      energy: pts.map((p: any) => p.value),
      peak: pts.map((p: any) => p.peak_kw),
      cost: pts.map((p: any) => p.cost),
    }
  }, [daily.data])

  return (
    <div>
      <div className="flex spread wrap" style={{ marginBottom: 14 }}>
        <Segmented
          options={[
            { value: 'hourly', label: 'Hourly' },
            { value: 'daily', label: 'Daily' },
            { value: 'weekly', label: 'Weekly' },
            { value: 'monthly', label: 'Monthly' },
          ]}
          value={view}
          onChange={setView}
        />
        <div className="legend">
          <span className="item"><span className="sw" style={{ background: '#2dd4bf' }} />Actual</span>
          <span className="item"><span className="sw" style={{ background: '#5b6d88' }} />Baseline (expected)</span>
          <span className="item"><span className="sw" style={{ background: '#38bdf8' }} />Peak demand</span>
        </div>
      </div>

      <Card title="Consumption vs baseline" sub="Actual consumption with the statistically expected baseline (time-of-week medians)">
        {view === 'hourly' && hourlyChart && (
          <LineChart
            x={hourlyChart.x}
            series={{ actual: hourlyChart.actual, baseline: hourlyChart.baseline }}
            defs={[
              { key: 'actual', label: 'Actual (kWh)', color: '#2dd4bf', area: true },
              { key: 'baseline', label: 'Baseline (kWh)', color: '#5b6d88', dashed: true },
            ]}
            height={300}
            yLabel="kWh/h"
            xFmt={(t) => new Date(String(t)).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit' })}
          />
        )}
        {view === 'daily' && dailyChart && (
          <LineChart
            x={dailyChart.x}
            series={{ energy: dailyChart.energy, peak: dailyChart.peak }}
            defs={[
              { key: 'energy', label: 'Energy (kWh/day)', color: '#2dd4bf', area: true },
              { key: 'peak', label: 'Peak (kW)', color: '#38bdf8' },
            ]}
            height={300}
            yLabel="kWh / kW"
            xFmt={(d) => new Date(String(d)).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}
          />
        )}
        {view === 'weekly' && dailyChart && (
          <BarChart
            labels={dailyChart.x}
            values={weeklySum(dailyChart.energy)}
            color="#2dd4bf"
            yFmt={(v) => `${fmt(v, 0)}`}
            xFmt={(d) => new Date(String(d)).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}
          />
        )}
        {view === 'monthly' && dailyChart && (
          <BarChart
            labels={monthlyLabels(dailyChart.x)}
            values={monthlySum(dailyChart.energy)}
            color="#38bdf8"
            yFmt={(v) => `${fmt(v, 0)}`}
            xFmt={(d) => String(d)}
          />
        )}
      </Card>

      <div className="grid cols-2" style={{ marginTop: 14 }}>
        <Card title="Heatmap — consumption by day × hour"
          sub="Spot waste patterns visually"
          actions={
            <Segmented
              options={[
                { value: 'kwh', label: 'kWh' },
                { value: 'kw', label: 'kW' },
                { value: 'cost', label: 'Cost' },
              ]}
              value={hmMetric}
              onChange={(v) => setHmMetric(v)}
            />
          }>
          {heat.data?.cells ? (
            <>
              <Heatmap days={heat.data.days} cells={heat.data.cells} metric={hmMetric} />
              <div className="flex spread" style={{ marginTop: 10 }}>
                <Segmented
                  options={[{ value: '35', label: '5w' }, { value: '60', label: '2m' }, { value: '90', label: '3m' }]}
                  value={String(hmDays)}
                  onChange={(v) => setHmDays(Number(v))}
                />
                <span className="small dim">{heat.data.cells.length} cells</span>
              </div>
            </>
          ) : <Loader />}
        </Card>

        <Card title="30-day load profile" sub="Average demand by hour with operating window">
          {profile.data?.points ? (
            <>
              <BarChart
                labels={profile.data.points.map((p: any) => String(p.hour).padStart(2, '0'))}
                values={profile.data.points.map((p: any) => p.avg_kw)}
                color="#2dd4bf"
                yFmt={(v) => `${v.toFixed(0)} kW`}
                xFmt={(v, i) => (i % 2 === 0 ? v : '')}
              />
              <div className="small dim" style={{ marginTop: 8 }}>
                Operating window {profile.data.operating_window} · bars outside the window = potential waste
              </div>
            </>
          ) : <Loader />}
        </Card>
      </div>

      <div className="grid cols-3" style={{ marginTop: 14 }}>
        <Card title="Correlation with context" sub="How strongly each factor tracks energy">
          {corr.data?.correlations ? (
            corr.data.correlations.length ? (
              corr.data.correlations.map((c: any) => (
                <div key={c.feature} style={{ margin: '8px 0' }}>
                  <div className="flex spread small">
                    <span className="muted">{featureLabel(c.feature)}</span>
                    <b className="mono" style={{ color: c.correlation > 0.35 ? 'var(--yellow)' : c.correlation < -0.35 ? 'var(--blue)' : 'var(--text-muted)' }}>
                      {c.correlation > 0 ? '+' : ''}{c.correlation}
                    </b>
                  </div>
                  <div className="progress" style={{ marginTop: 4 }}>
                    <div style={{ width: `${Math.min(100, Math.abs(c.correlation) * 100)}%`, background: c.correlation > 0 ? 'var(--yellow)' : 'var(--blue)' }} />
                  </div>
                  <div className="dim" style={{ fontSize: 10.5, marginTop: 2 }}>{c.strength} {c.correlation > 0 ? 'positive' : 'negative'}</div>
                </div>
              ))
            ) : <Empty icon="∿" text={corr.data.note || 'No contextual features available — add weather/occupancy data'} />
          ) : <Loader />}
          <div className="notice" style={{ marginTop: 10 }}>Correlation ≠ causation. The Root Cause agent uses these only as supporting evidence.</div>
        </Card>

        <Card title="Energy intensity" sub="Efficiency per unit of activity (PRD §13)">
          {intensity.data?.metrics ? (
            intensity.data.metrics.map((m: any) => (
              <div key={m.key} style={{ margin: '10px 0' }}>
                <div className="flex spread">
                  <span className="muted small">{m.label}</span>
                  <b className="mono">{fmt(m.value, m.value < 10 ? 2 : 1)} <span className="unit small">{m.unit}</span></b>
                </div>
                {m.change_pct !== null && m.change_pct !== undefined && (
                  <div className="small" style={{ color: m.change_pct > 0 ? 'var(--red)' : 'var(--green)' }}>
                    {m.change_pct > 0 ? '▲ deteriorated' : '▼ improved'} {fmtChange(m.change_pct)} vs previous period
                  </div>
                )}
              </div>
            ))
          ) : <Loader />}
          {intensity.data?.explanation && <div className="small dim" style={{ marginTop: 8 }}>{intensity.data.explanation}</div>}
        </Card>

        <Card title="Occupancy efficiency (PRD §36)" sub="Low occupancy + high energy = waste">
          {intensity.data?.occupancy ? (
            intensity.data.occupancy.days?.length ? (
              <>
                {intensity.data.occupancy.days.map((d: any) => (
                  <div key={d.date} className="notice warn" style={{ marginBottom: 8 }}>
                    <div>
                      <b>{new Date(d.date + 'T00:00').toLocaleDateString('en-IN', { weekday: 'short', day: '2-digit', month: 'short' })}</b>
                      {' — at '}<b>{d.occupancy_pct}% occupancy</b>, the facility consumed{' '}
                      <b>{Math.round(d.energy_ratio_vs_normal * 100)}%</b> of its normal consumption
                      ({d.energy_kwh} kWh vs {d.normal_energy_kwh} kWh typical).
                      <div className="small dim">Equipment may have been left running during the low-occupancy period.</div>
                    </div>
                  </div>
                ))}
                <div className="small dim">{intensity.data.occupancy.note}</div>
              </>
            ) : (
              <div className="small muted">No low-occupancy/high-energy weekdays detected in the period.</div>
            )
          ) : <Loader />}
        </Card>

        <Card title="Peak & base load">
          {peak.data?.peak_kw ? (
            <div style={{ marginBottom: 14 }}>
              <div className="small muted">Peak demand (90d)</div>
              <div className="mono" style={{ fontSize: 24, fontWeight: 700 }}>{fmt(peak.data.peak_kw, 1)} kW</div>
              <div className="small dim">{peak.data.peak_window} · normal peak {fmt(peak.data.normal_peak_kw, 1)} kW · {fmtChange(peak.data.excess_pct)} excess</div>
            </div>
          ) : null}
          {baseLoad.data && (
            <>
              <div className="small muted">Non-operating consumption (30d)</div>
              <div className="mono" style={{ fontSize: 24, fontWeight: 700 }}>{fmt(baseLoad.data.non_operating_energy_kwh, 0)} kWh</div>
              <div className="small" style={{ color: 'var(--yellow)' }}>
                ≈ {facility?.currency}{fmt(baseLoad.data.avoidable_monthly_cost, 0)}/month avoidable — <b>estimate</b> at {facility?.currency}{baseLoad.data.tariff_used}/kWh
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  )
}

function featureLabel(f: string): string {
  const map: Record<string, string> = {
    temperature_c: '🌡 Outdoor temperature',
    occupancy_pct: '👥 Occupancy',
    production_units: '🏭 Production output',
  }
  return map[f] || f
}

function weeklySum(daily: (number | null)[]): (number | null)[] {
  const out: (number | null)[] = []
  for (let i = 0; i < daily.length; i += 7) {
    const chunk = daily.slice(i, i + 7)
    if (chunk.every((v) => v === null)) { out.push(null); continue }
    out.push(chunk.reduce<number>((s, v) => s + (v || 0), 0))
  }
  return out
}

function monthlyLabels(x: string[]): string[] {
  const seen = new Set<string>()
  return x.map((d) => {
    const m = String(d).slice(0, 7)
    if (seen.has(m)) return ''
    seen.add(m)
    return new Date(String(d)).toLocaleDateString('en-IN', { month: 'short', year: '2-digit' })
  })
}

function monthlySum(daily: (number | null)[]): (number | null)[] {
  const out: (number | null)[] = []
  let acc = 0
  let count = 0
  for (const v of daily) {
    if (v === null) { out.push(null); continue }
    acc += v
    count++
  }
  // group by month boundaries is complex without dates; approximate by 30-day buckets
  const buckets: number[] = []
  let sum = 0
  daily.forEach((v, i) => {
    if (v === null) return
    sum += v
    if ((i + 1) % 30 === 0 || i === daily.length - 1) { buckets.push(sum); sum = 0 }
  })
  return buckets
}
