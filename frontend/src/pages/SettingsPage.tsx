import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { useApp } from '../App'
import { Badge, Card, Notice } from '../components/ui'
import type { Facility, Tariff } from '../types'

export default function SettingsPage() {
  const { facility, user } = useApp()
  const fid = facility?.id || 0
  const [fac, setFac] = useState<Facility | null>(facility)
  const [tariff, setTariff] = useState<Tariff | null>(null)
  const [saved, setSaved] = useState<string | null>(null)
  const [isAdmin] = useState(user?.role === 'admin')

  useEffect(() => {
    setFac(facility)
    api.get<Tariff>(`/api/facilities/${fid}/tariff`).then(setTariff).catch(() => setTariff(null))
  }, [facility, fid])

  const saveFacility = async () => {
    if (!fac) return
    await api.put(`/api/facilities/${fid}`, {
      name: fac.name,
      facility_type: fac.facility_type,
      area_sqm: fac.area_sqm,
      employees: fac.employees,
      operating_start: fac.operating_start,
      operating_end: fac.operating_end,
    })
    setSaved('Facility settings saved')
    setTimeout(() => setSaved(null), 2500)
  }

  const saveTariff = async () => {
    if (!tariff) return
    await api.put(`/api/facilities/${fid}/tariff`, tariff)
    setSaved('Tariff saved — savings estimates will use it immediately')
    setTimeout(() => setSaved(null), 2500)
  }

  const runAnalysis = async () => {
    await api.post(`/api/analysis/run?facility_id=${fid}`)
    setSaved('Analysis pipeline started in the background')
    setTimeout(() => setSaved(null), 2500)
  }

  if (!isAdmin) {
    return <Notice kind="info">Settings require the <b>admin</b> role. Your role: {user?.role}.</Notice>
  }

  return (
    <div className="grid cols-2">
      <Card title="Facility configuration" sub="Operating profile used by the analysis agents">
        {fac && (
          <div className="flex col" style={{ gap: 12 }}>
            <div>
              <label className="field">Facility name</label>
              <input type="text" value={fac.name} onChange={(e) => setFac({ ...fac, name: e.target.value })} />
            </div>
            <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <div>
                <label className="field">Type</label>
                <select value={fac.facility_type} onChange={(e) => setFac({ ...fac, facility_type: e.target.value })}>
                  <option value="industrial">Industrial</option>
                  <option value="building">Building</option>
                  <option value="office">Office</option>
                  <option value="commercial">Commercial</option>
                </select>
              </div>
              <div>
                <label className="field">Area (m²)</label>
                <input type="number" value={fac.area_sqm ?? ''} onChange={(e) => setFac({ ...fac, area_sqm: Number(e.target.value) || null })} />
              </div>
              <div>
                <label className="field">Employees</label>
                <input type="number" value={fac.employees ?? ''} onChange={(e) => setFac({ ...fac, employees: Number(e.target.value) || null })} />
              </div>
              <div>
                <label className="field">Timezone</label>
                <input type="text" value="Asia/Kolkata" disabled />
              </div>
            </div>
            <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <div>
                <label className="field">Operating start</label>
                <input type="time" value={fac.operating_start} onChange={(e) => setFac({ ...fac, operating_start: e.target.value })} />
              </div>
              <div>
                <label className="field">Operating end</label>
                <input type="time" value={fac.operating_end} onChange={(e) => setFac({ ...fac, operating_end: e.target.value })} />
              </div>
            </div>
            <button className="btn primary" onClick={saveFacility}>Save facility</button>
          </div>
        )}
      </Card>

      <div className="flex col" style={{ gap: 14 }}>
        <Card title="Tariff engine" sub="Flat or time-of-use — drives all cost and savings estimates">
          {tariff && (
            <div className="flex col" style={{ gap: 12 }}>
              <div>
                <label className="field">Tariff kind</label>
                <select
                  value={tariff.kind}
                  onChange={(e) => setTariff({ ...tariff, kind: e.target.value as 'flat' | 'tou' })}
                >
                  <option value="flat">Flat rate</option>
                  <option value="tou">Time-of-use</option>
                </select>
              </div>
              {tariff.kind === 'flat' ? (
                <div>
                  <label className="field">Rate (₹/kWh)</label>
                  <input type="number" step="0.5" value={tariff.flat_rate} onChange={(e) => setTariff({ ...tariff, flat_rate: Number(e.target.value) })} />
                </div>
              ) : (
                <div className="flex col" style={{ gap: 8 }}>
                  {tariff.periods.map((p, i) => (
                    <div key={i} className="flex" style={{ gap: 8 }}>
                      <input type="time" value={p.start} style={{ width: 100 }}
                        onChange={(e) => setTariff({ ...tariff, periods: tariff.periods.map((x, j) => j === i ? { ...x, start: e.target.value } : x) })} />
                      <span className="dim">→</span>
                      <input type="time" value={p.end} style={{ width: 100 }}
                        onChange={(e) => setTariff({ ...tariff, periods: tariff.periods.map((x, j) => j === i ? { ...x, end: e.target.value } : x) })} />
                      <input type="number" step="0.5" value={p.rate} style={{ width: 80 }}
                        onChange={(e) => setTariff({ ...tariff, periods: tariff.periods.map((x, j) => j === i ? { ...x, rate: Number(e.target.value) } : x) })} />
                      <Badge level="cyan">{p.label}</Badge>
                    </div>
                  ))}
                </div>
              )}
              <div>
                <label className="field">Demand charge (₹/kW/month)</label>
                <input type="number" value={tariff.demand_charge_per_kw} onChange={(e) => setTariff({ ...tariff, demand_charge_per_kw: Number(e.target.value) })} />
              </div>
              <button className="btn primary" onClick={saveTariff}>Save tariff</button>
            </div>
          )}
        </Card>

        <Card title="Analysis pipeline" sub="Re-run anomaly detection, forecasting and recommendations">
          <button className="btn primary" onClick={runAnalysis} style={{ width: '100%', justifyContent: 'center' }}>
            ▶ Run full analysis now
          </button>
          <div className="small dim" style={{ marginTop: 8 }}>
            The pipeline: analyze → detect anomalies (z-score/IQR/Isolation Forest) → forecast (seasonal-naive + trend) →
            root cause → recommendations → savings engine → alerts. Runs in the background.
          </div>
        </Card>

        <Card title="System">
          <div className="small dim">
            LLM provider: <Badge level="cyan">{import.meta.env.VITE_LLM_PROVIDER || 'mock (rule-based, data-grounded)'}</Badge><br />
            Configure real providers via environment variables: <span className="mono">LLM_PROVIDER=openai|gemini|ollama</span>.<br />
            Emissions factor: 0.7 kg CO₂/kWh (env: <span className="mono">EMISSIONS_FACTOR_KG_PER_KWH</span>).
          </div>
        </Card>
      </div>

      {saved && <Notice kind="info" >✓ {saved}</Notice>}
    </div>
  )
}
