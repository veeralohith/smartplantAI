import { useMemo, useState } from 'react'
import { api, fmt, fmtDate, fmtTime } from '../api/client'
import { useApp } from '../App'
import { useApi } from '../hooks/useApi'
import { Card, Loader, Notice, Segmented } from '../components/ui'
import LineChart from '../charts/LineChart'
import BarChart from '../charts/BarChart'
import type { Forecast } from '../types'

export default function ForecastPage() {
  const { facility } = useApp()
  const fid = facility?.id || 0
  const [horizon, setHorizon] = useState('24h')

  const forecast = useApi<Forecast>(
    () => api.get(`/api/forecast?facility_id=${fid}&horizon=${horizon}`),
    [fid, horizon],
  )
  const hourly = useApi<any>(() => api.get(`/api/energy/hourly?facility_id=${fid}&days=2`), [fid])
  const daily = useApi<any>(() => api.get(`/api/energy/daily?facility_id=${fid}&days=14`), [fid])

  const combined = useMemo(() => {
    if (!forecast.data || !forecast.data.points.length) return null
    const actual = (hourly.data?.points || []).map((p: any) => p.t)
    return {
      x: [...actual.map((t: string) => t), ...forecast.data.points.map((p) => p.t)],
      actual: [...(hourly.data?.points || []).map((p: any) => p.value), ...forecast.data.points.map(() => null)],
      fc: [...actual.map(() => null), ...forecast.data.points.map((p) => p.predicted_kwh)],
      low: [...actual.map(() => null), ...forecast.data.points.map((p) => p.lower_kwh)],
      high: [...actual.map(() => null), ...forecast.data.points.map((p) => p.upper_kwh)],
    }
  }, [forecast.data, hourly.data])

  const dailyChart = useMemo(() => {
    if (!daily.data || horizon === '24h') return null
    const pts = daily.data.points || []
    return {
      x: [...pts.map((p: any) => p.t), ...(forecast.data?.points || []).map((p) => p.t)],
      actual: [...pts.map((p: any) => p.value), ...(forecast.data?.points || []).map(() => null)],
      fc: [...pts.map(() => null), ...(forecast.data?.points || []).map((p) => p.predicted_kwh)],
    }
  }, [daily.data, forecast.data, horizon])

  const f = forecast.data

  return (
    <div>
      <div className="flex spread wrap" style={{ marginBottom: 14 }}>
        <Segmented
          options={[
            { value: '24h', label: 'Next 24 hours' },
            { value: '7d', label: 'Next 7 days' },
            { value: '30d', label: 'Next 30 days' },
          ]}
          value={horizon}
          onChange={setHorizon}
        />
        {f && <span className="small dim">Model: {f.model} · confidence {f.points[0]?.confidence_pct ?? 90}%</span>}
      </div>

      {f?.note && <Notice kind={f.vs_recent_pct && f.vs_recent_pct > 5 ? 'warn' : 'info'}>{f.note}</Notice>}

      <div className="grid kpis" style={{ marginTop: 14 }}>
        <Card className="kpi">
          <div className="kpi-label">Forecast total</div>
          <div className="kpi-value">{fmt(f?.total_predicted_kwh ?? 0, 0)} <span className="unit">kWh</span></div>
          <div className="kpi-foot">{horizon === '24h' ? 'next 24 hours' : `next ${horizon}`}</div>
        </Card>
        <Card className="kpi">
          <div className="kpi-label">Predicted peak</div>
          <div className="kpi-value">{fmt(f?.peak_kw ?? 0, 1)} <span className="unit">kW</span></div>
          <div className="kpi-foot">around {fmtTime(f?.peak_time)}</div>
        </Card>
        <Card className="kpi">
          <div className="kpi-label">Expected cost</div>
          <div className="kpi-value">{facility?.currency}{fmt(f?.expected_cost ?? 0, 0)}</div>
          <div className="kpi-foot">estimate at current tariff</div>
        </Card>
        <Card className="kpi">
          <div className="kpi-label">vs recent average</div>
          <div className="kpi-value" style={{ color: (f?.vs_recent_pct ?? 0) > 5 ? 'var(--yellow)' : 'var(--green)' }}>
            {(f?.vs_recent_pct ?? 0) > 0 ? '+' : ''}{fmt(f?.vs_recent_pct ?? 0, 1)}%
          </div>
          <div className="kpi-foot">forecast vs recent daily average</div>
        </Card>
      </div>

      <Card title="Forecast with prediction interval" sub="Solid line = forecast · shaded band = 90% interval"
        actions={<div className="legend">
          <span className="item"><span className="sw" style={{ background: '#2dd4bf' }} />Actual</span>
          <span className="item"><span className="sw" style={{ background: '#38bdf8' }} />Forecast</span>
          <span className="item"><span className="sw" style={{ background: 'rgba(56,189,248,0.35)' }} />90% interval</span>
        </div>}
        style={{ marginTop: 14 }}>
        {combined ? (
          <LineChart
            x={combined.x}
            series={{ actual: combined.actual, fc: combined.fc }}
            defs={[
              { key: 'actual', label: 'Actual (kWh)', color: '#2dd4bf' },
              { key: 'fc', label: 'Forecast (kWh)', color: '#38bdf8', area: true },
            ]}
            band={{ low: combined.low, high: combined.high }}
            height={300}
            yLabel="kWh/h"
            xFmt={(t, i) => {
              const d = new Date(String(t))
              return i % Math.ceil(combined.x.length / 10) === 0
                ? d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit' })
                : ''
            }}
          />
        ) : <Loader />}
      </Card>

      {horizon !== '24h' && dailyChart && (
        <Card title="Daily forecast vs history" style={{ marginTop: 14 }}>
          <LineChart
            x={dailyChart.x}
            series={{ actual: dailyChart.actual, fc: dailyChart.fc }}
            defs={[
              { key: 'actual', label: 'Actual (kWh/day)', color: '#2dd4bf' },
              { key: 'fc', label: 'Forecast (kWh/day)', color: '#38bdf8', dotted: true },
            ]}
            height={260}
            yLabel="kWh/day"
            xFmt={(d) => new Date(String(d)).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}
          />
        </Card>
      )}

      {f && (
        <Card title="Forecast table" style={{ marginTop: 14 }}>
          <table className="tbl">
            <thead>
              <tr>
                <th>{horizon === '24h' ? 'Hour' : 'Date'}</th>
                <th className="num">Predicted</th>
                <th className="num">Range (90%)</th>
                <th className="num">Confidence</th>
              </tr>
            </thead>
            <tbody>
              {f.points.map((p, i) => (
                <tr key={p.t}>
                  <td>{horizon === '24h'
                    ? new Date(p.t).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit' })
                    : fmtDate(p.t)}</td>
                  <td className="num strong">{fmt(p.predicted_kwh, 1)} kWh</td>
                  <td className="num">{fmt(p.lower_kwh, 1)} – {fmt(p.upper_kwh, 1)} kWh</td>
                  <td className="num">{fmt(p.confidence_pct, 0)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
