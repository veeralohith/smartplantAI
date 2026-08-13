import { useState } from 'react'
import { api, fmt, fmtDate } from '../api/client'
import { useApp } from '../App'
import { useApi } from '../hooks/useApi'
import { Badge, Card, Empty, Loader, Notice } from '../components/ui'
import type { ReportMeta } from '../types'

export default function ReportsPage() {
  const { facility } = useApp()
  const fid = facility?.id || 0
  const [period, setPeriod] = useState(30)
  const [title, setTitle] = useState('Energy Efficiency Report')
  const [preview, setPreview] = useState<any>(null)
  const [busy, setBusy] = useState(false)

  const reports = useApi<ReportMeta[]>(() => api.get(`/api/reports?facility_id=${fid}`), [fid])

  const generate = async () => {
    setBusy(true)
    try {
      const res = await api.post<any>('/api/reports/generate', { facility_id: fid, period_days: period, title })
      setPreview(res)
      reports.reload()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <div className="grid cols-2">
        <Card title="Generate Energy Efficiency Report" sub="Executive summary · consumption · peak · anomalies · recommendations · forecast · CO₂">
          <label className="field">Period</label>
          <div className="flex wrap" style={{ gap: 6 }}>
            {[7, 30, 60, 90].map((d) => (
              <button key={d} className={`btn ${period === d ? 'primary' : 'ghost'}`} onClick={() => setPeriod(d)}>Last {d} days</button>
            ))}
          </div>
          <div style={{ marginTop: 12 }}>
            <label className="field">Title</label>
            <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <button className="btn primary" onClick={generate} disabled={busy} style={{ marginTop: 14, justifyContent: 'center', width: '100%' }}>
            {busy ? 'Compiling report…' : '▤ Generate report'}
          </button>

          {preview && (
            <div className="flex wrap" style={{ marginTop: 14 }}>
              <a className="btn" href={`/api/reports/${preview.id}/export.html`} target="_blank" rel="noreferrer">Open HTML</a>
              <a className="btn" href={`/api/reports/${preview.id}/export.csv`}>⬇ CSV</a>
              <a className="btn" href={`/api/reports/${preview.id}/export.xlsx`}>⬇ Excel</a>
            </div>
          )}
        </Card>

        <Card title="Recent reports">
          {reports.loading && <Loader />}
          {reports.data && reports.data.length === 0 && <Empty icon="▤" text="No reports generated yet." />}
          {reports.data?.map((r) => (
            <div key={r.id} className="flex spread" style={{ borderBottom: '1px solid var(--border)', padding: '10px 0' }}>
              <div>
                <div style={{ fontWeight: 600, fontSize: 13 }}>{r.title}</div>
                <div className="small dim">{fmtDate(r.created_at)} · {r.format.toUpperCase()}</div>
              </div>
              <div className="flex">
                <a className="btn ghost" href={`/api/reports/${r.id}/export.html`} target="_blank" rel="noreferrer">HTML</a>
                <a className="btn ghost" href={`/api/reports/${r.id}/export.csv`}>CSV</a>
                <a className="btn ghost" href={`/api/reports/${r.id}/export.xlsx`}>XLSX</a>
              </div>
            </div>
          ))}
        </Card>
      </div>

      {preview && (
        <Card title="Report preview" sub={`${preview.content?.period || ''} · generated ${fmtDate(preview.generated_at)}`} style={{ marginTop: 14 }}>
          <div className="report-preview">
            <h1 style={{ marginTop: 0 }}>Energy Efficiency Report — {preview.content?.facility}</h1>
            {preview.content?.executive_summary && (
              <div>
                <b>Executive summary:</b> total consumption {fmt(preview.content.executive_summary.total_energy_kwh, 0)} kWh ·
                cost {preview.content.currency}{fmt(preview.content.executive_summary.total_cost, 0)} ·
                peak {fmt(preview.content.executive_summary.peak_kw, 0)} kW ·
                load factor {fmt(preview.content.executive_summary.load_factor_pct, 0)}% ·
                est. savings {preview.content.currency}{fmt(preview.content.executive_summary.top_savings_per_month, 0)}/mo ·
                CO₂ {fmt(preview.content.executive_summary.co2_reduction_kg_month, 0)} kg/mo
              </div>
            )}
            {preview.content?.recommendations && preview.content.recommendations.length > 0 && (
              <>
                <h3>Top recommendations</h3>
                <table>
                  <thead><tr><th>Title</th><th>Priority</th><th>kWh/day</th><th>₹/mo</th></tr></thead>
                  <tbody>
                    {preview.content.recommendations.map((r: any, i: number) => (
                      <tr key={i}><td>{r.title}</td><td>{r.priority}</td><td>{r.energy_savings_kwh_day}</td><td>{r.cost_savings_per_month}</td></tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            {preview.content?.anomalies && preview.content.anomalies.length > 0 && (
              <>
                <h3>Anomalies ({preview.content.anomalies.length})</h3>
                <table>
                  <thead><tr><th>Severity</th><th>Type</th><th>Deviation</th></tr></thead>
                  <tbody>
                    {preview.content.anomalies.slice(0, 8).map((a: any, i: number) => (
                      <tr key={i}><td>{a.severity}</td><td>{a.type}</td><td>{a.deviation_pct}%</td></tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            <div className="small" style={{ color: '#6b7280', marginTop: 12 }}>
              All savings and CO₂ figures are estimates with stated assumptions. Emissions factor 0.7 kg CO₂/kWh.
            </div>
          </div>
        </Card>
      )}

      <Notice kind="info" style={{ marginTop: 14 }}>
        Reports include: Executive Summary · Consumption Overview · Peak Demand · Anomalies · Equipment Performance · Forecast ·
        Major Inefficiencies · Recommendations · Estimated Savings · CO₂ impact · Action Plan. Export to HTML, CSV or Excel (print HTML → PDF).
      </Notice>
    </div>
  )
}
