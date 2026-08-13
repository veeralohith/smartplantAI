import { useRef, useState } from 'react'
import { api, fmt } from '../api/client'
import { useApp } from '../App'
import { Badge, Card, Notice } from '../components/ui'

export default function ImportPage() {
  const { facility, refreshAlerts } = useApp()
  const fid = facility?.id || 0
  const fileRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<any>(null)
  const [result, setResult] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loadDemo, setLoadDemo] = useState(false)

  const pickFile = async (f: File) => {
    setFile(f)
    setError(null)
    setResult(null)
    const form = new FormData()
    form.append('file', f)
    try {
      const p = await api.postForm<any>('/api/data/preview', form)
      setPreview(p)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Preview failed')
      setPreview(null)
    }
  }

  const upload = async () => {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('facility_id', String(fid))
      form.append('run_analysis', 'true')
      const res = await api.postForm<any>('/api/data/upload', form)
      setResult(res)
      refreshAlerts()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Upload failed')
    } finally {
      setBusy(false)
    }
  }

  const demo = async () => {
    setLoadDemo(true)
    setError(null)
    try {
      const res = await api.post<any>(`/api/data/demo?facility_id=${fid}&force=${false}`)
      setResult(res)
      refreshAlerts()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Demo load failed')
    } finally {
      setLoadDemo(false)
    }
  }

  return (
    <div>
      <div className="grid cols-2">
        <Card title="Upload energy data" sub="CSV · Excel · JSON — auto-validated, normalized and stored">
          <input
            ref={fileRef}
            type="file"
            accept=".csv,.tsv,.xlsx,.xls,.json"
            style={{ display: 'none' }}
            onChange={(e) => e.target.files?.[0] && pickFile(e.target.files[0])}
          />
          <button className="btn primary" onClick={() => fileRef.current?.click()} style={{ width: '100%', justifyContent: 'center', padding: 12 }}>
            {file ? `Selected: ${file.name}` : '⇪ Choose file…'}
          </button>

          <div style={{ marginTop: 14 }}>
            <label className="field">Expected schema</label>
            <div className="small dim" style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 12px', fontFamily: 'var(--mono)', fontSize: 11.5 }}>
              timestamp,facility,equipment,energy_kwh,power_kw,temperature,occupancy,production
            </div>
            <div className="small dim" style={{ marginTop: 6 }}>
              Column aliases are recognized automatically (time, consumption_kwh, kw, temp_c…). Missing timestamps and duplicates are dropped; invalid readings are rejected.
            </div>
          </div>

          {preview && (
            <div style={{ marginTop: 14 }}>
              <div className="flex spread" style={{ marginBottom: 8 }}>
                <b>Preview — {preview.filename}</b>
                <Badge level={preview.issues.length ? 'high' : 'green'}>{preview.rows} rows</Badge>
              </div>
              <table className="tbl">
                <thead><tr><th>Column</th><th>Type</th><th>Missing</th><th>Mapped to</th></tr></thead>
                <tbody>
                  {preview.columns.slice(0, 12).map((c: any) => (
                    <tr key={c.name}>
                      <td className="mono">{c.name}</td>
                      <td>{c.dtype}</td>
                      <td>{c.missing}</td>
                      <td>{c.mapped_to ? <Badge level="green">{c.mapped_to}</Badge> : <span className="dim">—</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {preview.issues.map((i: string, idx: number) => (
                <div key={idx} className="notice warn" style={{ marginTop: 6 }}>⚠ {i}</div>
              ))}
              <button className="btn primary" onClick={upload} disabled={busy} style={{ marginTop: 12, width: '100%', justifyContent: 'center' }}>
                {busy ? 'Validating & importing…' : '⬆ Validate & import'}
              </button>
            </div>
          )}

          {result && (
            <div style={{ marginTop: 14 }}>
              <b style={{ color: 'var(--green)' }}>✓ Import complete</b>
              <div className="grid" style={{ gridTemplateColumns: 'repeat(4, 1fr)', gap: 8, marginTop: 10 }}>
                <Stat label="Records" value={fmt(result.records_read, 0)} />
                <Stat label="Valid" value={fmt(result.valid, 0)} color="var(--green)" />
                <Stat label="Missing" value={fmt(result.missing, 0)} color="var(--yellow)" />
                <Stat label="Duplicates" value={fmt(result.duplicates, 0)} color="var(--blue)" />
              </div>
              <div className="small dim" style={{ marginTop: 8 }}>
                Inserted {fmt(result.inserted, 0)} readings into “{result.meter_name}” · analysis pipeline {result.analysis_triggered ? 'triggered in background' : 'not triggered'}
              </div>
              {result.issues?.map((i: string, idx: number) => (
                <div key={idx} className="small dim">• {i}</div>
              ))}
            </div>
          )}
          {error && <div className="notice warn" style={{ marginTop: 10 }}>⚠ {error}</div>}
        </Card>

        <div className="flex col" style={{ gap: 14 }}>
          <Card title="Load demo dataset" sub="120 days of realistic hourly data with embedded scenarios">
            <div className="small muted" style={{ marginBottom: 10 }}>
              The demo facility contains deliberately embedded anomalies for you to discover:
              <ul style={{ paddingLeft: 16, margin: '6px 0' }}>
                <li>Heatwave HVAC overconsumption</li>
                <li>Machine-A running overnight (2 nights)</li>
                <li>Weekend HVAC waste (3 Sundays)</li>
                <li>Unexpected peak demand event</li>
                <li>Holiday with HVAC left on</li>
                <li>Machine-B efficiency degradation (30 days)</li>
              </ul>
            </div>
            <button className="btn primary" onClick={demo} disabled={loadDemo} style={{ width: '100%', justifyContent: 'center' }}>
              {loadDemo ? 'Generating demo data…' : '◈ Generate demo facility'}
            </button>
            {result && result.facility_id && (
              <div className="small dim" style={{ marginTop: 8 }}>Last operation completed for facility #{result.facility_id}.</div>
            )}
          </Card>

          <Card title="Import quality" sub="What the ingestion agent validates">
            <table className="tbl">
              <tbody>
                <tr><td>Missing values</td><td className="num">detected &amp; counted</td></tr>
                <tr><td>Duplicate records</td><td className="num">deduplicated by meter + timestamp</td></tr>
                <tr><td>Invalid readings</td><td className="num">rejected (negative / non-numeric / absurd)</td></tr>
                <tr><td>Timestamps</td><td className="num">normalized to UTC-naive ISO</td></tr>
                <tr><td>Units</td><td className="num">Wh/MWh/GJ → kWh</td></tr>
                <tr><td>Frequency</td><td className="num">auto-detected (15m/30m/1h/…)</td></tr>
              </tbody>
            </table>
          </Card>
        </div>
      </div>

      <Notice kind="warn" style={{ marginTop: 14 }}>
        Security: uploads are size-limited (200 MB), type-validated (CSV/TSV/XLSX/XLS/JSON) and never executed — they are parsed as data only.
      </Notice>
    </div>
  )
}

function Stat({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 8, padding: '8px 10px' }}>
      <div className="small dim">{label}</div>
      <div className="mono" style={{ fontWeight: 700, color: color || 'var(--text)' }}>{value}</div>
    </div>
  )
}
