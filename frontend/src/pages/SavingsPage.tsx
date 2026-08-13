import { useMemo, useState } from 'react'
import { api, fmt } from '../api/client'
import { useApp } from '../App'
import { useApi } from '../hooks/useApi'
import { Badge, Card, Loader, Notice, Segmented } from '../components/ui'
import type { SavingsResult, WhatIfResult } from '../types'

export default function SavingsPage() {
  const { facility } = useApp()
  const fid = facility?.id || 0
  const cur = facility?.currency || '₹'

  // --- Savings simulator (simple) ---
  const [reduction, setReduction] = useState(20)
  const [tariff, setTariff] = useState(8)

  const sim = useApi<SavingsResult>(
    () => api.post('/api/savings/calculate', {
      facility_id: fid,
      reduction_pct: reduction,
      assumptions: [`User-set: ${reduction}% reduction`, `Tariff ₹${tariff}/kWh`, 'Similar operating schedule'],
    }),
    [fid, reduction],
  )

  // --- What-if simulator (multi-lever) ---
  const [hvac, setHvac] = useState(20)
  const [lighting, setLighting] = useState(20)
  const [baseLoad, setBaseLoad] = useState(0)
  const [machEff, setMachEff] = useState(0)
  const [shift, setShift] = useState(0)
  const [pf, setPf] = useState(0)
  const [whatIf, setWhatIf] = useState<WhatIfResult | null>(null)
  const [running, setRunning] = useState(false)

  const runWhatIf = async () => {
    setRunning(true)
    try {
      const res = await api.post<WhatIfResult>('/api/savings/what-if', {
        facility_id: fid,
        hvac_runtime_reduction_pct: hvac,
        lighting_runtime_reduction_pct: lighting,
        base_load_reduction_pct: baseLoad,
        machinery_efficiency_pct: machEff,
        shift_peak_load_kw: shift,
        power_factor_improvement_pct: pf,
        label: 'Custom scenario',
      })
      setWhatIf(res)
    } finally {
      setRunning(false)
    }
  }

  const simResult = sim.data
  const annual = useMemo(() => (simResult ? simResult.cost_savings_per_month * 12 : 0), [simResult])

  return (
    <div>
      <div className="grid cols-2">
        <Card title="Savings simulator" sub="Set an overall reduction target — the engine computes the rest deterministically">
          <label className="field">Target reduction</label>
          <div className="slider-row">
            <input type="range" min={0} max={50} value={reduction} onChange={(e) => setReduction(Number(e.target.value))} />
            <span className="val">{reduction}%</span>
          </div>
          <label className="field">Tariff (₹/kWh)</label>
          <div className="flex wrap" style={{ gap: 6 }}>
            {[6, 8, 10, 12].map((t) => (
              <button key={t} className={`btn ${tariff === t ? 'primary' : 'ghost'}`} onClick={() => setTariff(t)}>₹{t}</button>
            ))}
          </div>
          {sim.loading && <Loader text="Calculating…" />}
          {simResult && (
            <div className="grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', gap: 10, marginTop: 16 }}>
              <Stat label="Energy savings" value={`${fmt(simResult.energy_savings_kwh_day, 0)} kWh/day`} color="var(--cyan)" />
              <Stat label="Monthly savings" value={`${cur}${fmt(simResult.cost_savings_per_month, 0)}`} color="var(--green)" />
              <Stat label="Annual savings" value={`${cur}${fmt(annual, 0)}`} color="var(--green)" />
              <Stat label="CO₂ reduction" value={`${fmt(simResult.co2_kg_per_month, 0)} kg/mo`} color="var(--blue)" />
              <Stat label="Confidence" value={`${Math.round(simResult.confidence * 100)}%`} color="var(--yellow)" />
              <Stat label="Optimized use" value={`${fmt(simResult.optimized_kwh_day, 0)} kWh/day`} color="var(--text-muted)" />
            </div>
          )}
          {simResult && (
            <div style={{ marginTop: 12 }}>
              <div className="small dim" style={{ fontWeight: 700, marginBottom: 4 }}>Assumptions</div>
              {simResult.assumptions.map((a, i) => <div key={i} className="small dim">• {a}</div>)}
              <div className="small dim" style={{ marginTop: 6 }}>Baseline: {fmt(simResult.baseline_kwh_day, 0)} kWh/day · Emissions factor {simResult.emissions_factor_kg_per_kwh} kg CO₂/kWh</div>
            </div>
          )}
        </Card>

        <Card title="What-if analyzer" sub="Optimization simulator — combine levers and see current vs optimized">
          <Slider label="HVAC runtime reduction" value={hvac} set={setHvac} suffix="%" />
          <Slider label="Lighting runtime reduction" value={lighting} set={setLighting} suffix="%" />
          <Slider label="Base load reduction" value={baseLoad} set={setBaseLoad} suffix="%" />
          <Slider label="Machinery efficiency gain" value={machEff} set={setMachEff} suffix="%" />
          <Slider label="Peak load shifted (kW)" value={shift} set={setShift} suffix="kW" />
          <Slider label="Power factor improvement" value={pf} set={setPf} suffix="%" />
          <button className="btn primary" onClick={runWhatIf} disabled={running} style={{ width: '100%', justifyContent: 'center', marginTop: 8 }}>
            {running ? 'Simulating…' : '⚡ Run simulation'}
          </button>

          {whatIf && (
            <div style={{ marginTop: 16 }}>
              <div className="flex spread" style={{ marginBottom: 8 }}>
                <Badge level="cyan">{whatIf.label}</Badge>
                <span className="small dim">deterministic calculation from measured data</span>
              </div>
              <table className="tbl">
                <thead>
                  <tr><th>Metric</th><th className="num">Current</th><th className="num">Optimized</th><th className="num">Δ</th></tr>
                </thead>
                <tbody>
                  <Row label="Energy" cur={`${fmt(whatIf.current.energy_kwh_day, 0)} kWh/day`} opt={`${fmt(whatIf.optimized.energy_kwh_day, 0)} kWh/day`}
                    delta={`${whatIf.savings.reduction_pct > 0 ? '−' : ''}${fmt(whatIf.savings.reduction_pct, 1)}%`} good />
                  <Row label="Cost" cur={`${cur}${fmt(whatIf.current.cost_per_month, 0)}/mo`} opt={`${cur}${fmt(whatIf.optimized.cost_per_month, 0)}/mo`}
                    delta={`−${cur}${fmt(whatIf.savings.cost_per_month, 0)}/mo`} good />
                  <Row label="Peak demand" cur={`${fmt(whatIf.current.peak_kw, 1)} kW`} opt={`${fmt(whatIf.optimized.peak_kw, 1)} kW`}
                    delta={`−${fmt(whatIf.savings.peak_kw, 1)} kW`} good />
                </tbody>
              </table>
              {Object.keys(whatIf.levers).length > 0 && (
                <div className="small dim" style={{ marginTop: 8 }}>
                  Levers applied: {Object.entries(whatIf.levers).map(([k, v]) => `${k} (−${fmt(v, 1)} kWh/day)`).join(' · ')}
                </div>
              )}
            </div>
          )}
        </Card>
      </div>

      <Notice kind="info" style={{ marginTop: 14 }}>
        <b>Why you can trust these numbers:</b> the savings engine is a pure calculation (baseline × reduction × tariff × emissions factor).
        No AI model invents these figures. Confidence and assumptions are shown with every estimate, and CO₂ uses the configured
        emissions factor of <b>0.7 kg CO₂/kWh</b>.
      </Notice>
    </div>
  )
}

function Slider({ label, value, set, suffix }: { label: string; value: number; set: (v: number) => void; suffix: string }) {
  return (
    <div className="slider-row">
      <span className="small muted" style={{ width: 180, flexShrink: 0 }}>{label}</span>
      <input type="range" min={0} max={50} value={value} onChange={(e) => set(Number(e.target.value))} />
      <span className="val">{value}{suffix}</span>
    </div>
  )
}

function Stat({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 10, padding: '10px 12px' }}>
      <div className="small dim">{label}</div>
      <div className="mono" style={{ fontWeight: 700, fontSize: 15, color, marginTop: 2 }}>{value}</div>
    </div>
  )
}

function Row({ label, cur, opt, delta, good }: { label: string; cur: string; opt: string; delta: string; good?: boolean }) {
  return (
    <tr>
      <td>{label}</td>
      <td className="num">{cur}</td>
      <td className="num strong" style={{ color: 'var(--green)' }}>{opt}</td>
      <td className="num" style={{ color: good ? 'var(--green)' : 'var(--text-muted)' }}>{delta}</td>
    </tr>
  )
}
