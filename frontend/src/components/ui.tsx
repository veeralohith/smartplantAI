import { ReactNode } from 'react'
import { fmt, fmtChange } from '../api/client'

export function Card({ title, sub, actions, children, className = '', style }: {
  title?: string
  sub?: string
  actions?: ReactNode
  children: ReactNode
  className?: string
  style?: React.CSSProperties
}) {
  return (
    <div className={`card ${className}`} style={style}>
      {(title || actions) && (
        <div className="card-head">
          {title && <div className="card-title">{title}</div>}
          {sub && <div className="card-sub">{sub}</div>}
          {actions && <div className="card-actions">{actions}</div>}
        </div>
      )}
      {children}
    </div>
  )
}

export function KpiCard({ label, value, unit, change, goodWhen = 'lower', icon, foot }: {
  label: string
  value: number | null | undefined
  unit?: string
  change?: number | null
  goodWhen?: 'lower' | 'higher' | 'neutral'
  icon?: string
  foot?: string
}) {
  const cls = change === null || change === undefined
    ? 'flat'
    : change > 0 ? (goodWhen === 'higher' ? 'good' : 'bad') : (goodWhen === 'lower' ? 'good' : 'bad')
  const glow = goodWhen === 'higher' ? 'var(--cyan)' : 'var(--blue)'
  return (
    <div className="card kpi">
      <div className="kpi-glow" style={{ background: glow }} />
      <div className="kpi-label">{icon && <span>{icon}</span>}{label}</div>
      <div className="kpi-value">
        {fmt(value, value !== null && value !== undefined && Math.abs(value) < 100 ? 1 : 0)}
        {unit && <span className="unit">{unit}</span>}
      </div>
      {change !== null && change !== undefined ? (
        <div className={`kpi-change ${cls}`}>
          {change > 0 ? '▲' : change < 0 ? '▼' : '•'} {fmtChange(change)} vs previous
        </div>
      ) : (
        <div className="kpi-foot">{foot || ' '}</div>
      )}
    </div>
  )
}

export function Badge({ level, children }: { level: string; children?: ReactNode }) {
  return <span className={`badge ${level}`}>{children}</span>
}

export function SevBadge({ severity }: { severity: string }) {
  const map: Record<string, [string, string]> = {
    critical: ['critical', '🔴 Critical'],
    high: ['high', '🟠 High'],
    medium: ['medium', '🟡 Medium'],
    low: ['low', '🔵 Low'],
    info: ['info', 'ℹ️ Info'],
    green: ['green', '🟢 Good'],
    cyan: ['cyan', '🔷 Info'],
  }
  const [cls, label] = map[severity] || ['info', severity]
  return <Badge level={cls}>{label}</Badge>
}

export function Segmented({ options, value, onChange }: {
  options: { value: string; label: string }[]
  value: string
  onChange: (v: string) => void
}) {
  return (
    <div className="seg">
      {options.map((o) => (
        <button key={o.value} className={value === o.value ? 'on' : ''} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Loader({ text = 'Loading…' }: { text?: string }) {
  return <div className="loader"><div className="spin" />{text}</div>
}

export function Empty({ icon = '📊', text }: { icon?: string; text: string }) {
  return <div className="empty"><div className="big">{icon}</div>{text}</div>
}

export function Notice({ kind = 'info', children, style }: { kind?: 'warn' | 'info'; children: ReactNode; style?: React.CSSProperties }) {
  return <div className={`notice ${kind}`} style={style}>{children}</div>
}

export function TrendPill({ change, invert = false }: { change: number | null | undefined; invert?: boolean }) {
  if (change === null || change === undefined) return null
  const good = invert ? change < 0 : change > 0
  return <Badge level={good ? 'green' : change > 0 ? 'high' : 'low'}>{change > 0 ? '▲' : '▼'} {fmtChange(change)}</Badge>
}
