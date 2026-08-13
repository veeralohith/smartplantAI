import { ReactNode, useEffect, useRef, useState } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import { api, clearToken, getToken } from '../api/client'
import type { AlertItem, Facility, User } from '../types'

type NavItem = { to: string; label: string; icon: string; end?: boolean; countKey?: string }

const NAV: (NavItem | { section: string })[] = [
  { section: 'Intelligence' },
  { to: '/', label: 'Dashboard', icon: '◈', end: true },
  { to: '/analytics', label: 'Energy Analytics', icon: '∿' },
  { to: '/anomalies', label: 'Anomaly Center', icon: '⚠', countKey: 'anomalies' },
  { to: '/forecast', label: 'Forecast', icon: '◔' },
  { section: 'Optimization' },
  { to: '/equipment', label: 'Equipment', icon: '⚙' },
  { to: '/recommendations', label: 'Recommendations', icon: '✦' },
  { to: '/savings', label: 'Savings & What-If', icon: '₹' },
  { section: 'Assist' },
  { to: '/copilot', label: 'AI Copilot', icon: '◉' },
  { to: '/reports', label: 'Reports', icon: '▤' },
  { section: 'Data & System' },
  { to: '/import', label: 'Data Import', icon: '⇪' },
  { to: '/settings', label: 'Settings', icon: '⚙' },
]

export default function Layout({ children, facility, user, alertCount, onFacilityChange }: {
  children: ReactNode
  facility: Facility | null
  user: User | null
  alertCount: number
  onFacilityChange: (id: number) => void
}) {
  const navigate = useNavigate()
  const [facilities, setFacilities] = useState<Facility[]>([])
  const [alerts, setAlerts] = useState<AlertItem[]>([])
  const [showAlerts, setShowAlerts] = useState(false)
  const bellRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    api.get<Facility[]>('/api/facilities').then(setFacilities).catch(() => setFacilities([]))
  }, [])

  useEffect(() => {
    if (!facility) return
    api.get<AlertItem[]>(`/api/alerts?facility_id=${facility.id}&unread_only=true&limit=12`)
      .then(setAlerts)
      .catch(() => setAlerts([]))
  }, [facility])

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (bellRef.current && !bellRef.current.contains(e.target as Node)) setShowAlerts(false)
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [])

  const logout = () => {
    clearToken()
    navigate('/login')
  }

  const markAllRead = async () => {
    if (!facility) return
    await api.post(`/api/alerts/read-all?facility_id=${facility.id}`)
    setAlerts([])
  }

  const path = window.location.pathname
  const current = NAV.find((n): n is NavItem => 'to' in n && Boolean(n.to) && (n.end ? path === n.to : path.startsWith(n.to as string)))

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="logo">⚡</div>
          <div>
            <div className="name">WattWise <span>AI</span></div>
            <div className="tag">Energy Intelligence</div>
          </div>
        </div>
        <nav className="nav">
          {NAV.map((item, i) =>
            'section' in item ? (
              <div className="nav-section" key={i}>{item.section}</div>
            ) : (
              <NavLink
                key={item.to}
                to={item.to!}
                end={'end' in item && item.end}
                className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
              >
                <span className="ic">{item.icon}</span>
                {item.label}
                {item.countKey === 'anomalies' && alertCount > 0 && <span className="count">{alertCount}</span>}
              </NavLink>
            )
          )}
        </nav>
        <div className="sidebar-foot">
          <div className="demo-badge">◈ Demo data active</div>
          <div>Monitor → Understand → Detect → Predict → Diagnose → Recommend → Save</div>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="crumb">
            <small>WattWise AI</small>
            {'to' in (current || {}) ? (current as { label: string }).label : ''}
          </div>
          {facility && (
            <select
              value={facility.id}
              onChange={(e) => onFacilityChange(Number(e.target.value))}
              style={{ width: 240 }}
            >
              {facilities.map((f) => (
                <option key={f.id} value={f.id}>{f.name}</option>
              ))}
            </select>
          )}
          <div className="spacer" />
          <div className="live-tag"><span className="dot" /> Latest readings shown (historical/simulated — not live IoT)</div>
          <div className="bell" ref={bellRef} onClick={() => setShowAlerts((s) => !s)}>
            <span style={{ fontSize: 17 }}>🔔</span>
            {alerts.length > 0 && <span className="dot" />}
            {showAlerts && (
              <div className="alert-pop card" style={{ padding: 0 }}>
                <div className="flex spread" style={{ padding: '10px 14px', borderBottom: '1px solid var(--border)' }}>
                  <b style={{ fontSize: 13 }}>Alerts ({alerts.length})</b>
                  <button className="btn ghost" style={{ padding: '3px 8px' }} onClick={markAllRead}>Mark all read</button>
                </div>
                {alerts.length === 0 && <div className="muted" style={{ padding: 18, fontSize: 12 }}>No unread alerts.</div>}
                {alerts.map((a) => (
                  <div className="alert-item" key={a.id}>
                    <div className="t"><SevDot severity={a.severity} />{a.title}</div>
                    <div className="m">{a.message}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="user-chip">
            <div className="avatar">{(user?.name || 'U').slice(0, 1).toUpperCase()}</div>
            <div>
              <div style={{ fontWeight: 600 }}>{user?.name || 'User'}</div>
              <div style={{ fontSize: 10, color: 'var(--text-dim)', textTransform: 'capitalize' }}>{user?.role}</div>
            </div>
            <button className="btn ghost" style={{ padding: '3px 7px', fontSize: 11 }} onClick={logout}>Sign out</button>
          </div>
        </header>
        <div className="content fade-in">{children}</div>
      </div>
    </div>
  )
}

function SevDot({ severity }: { severity: string }) {
  const color = severity === 'critical' ? 'var(--red)' : severity === 'high' ? 'var(--yellow)' : severity === 'medium' ? 'var(--purple)' : 'var(--blue)'
  return <span style={{ width: 8, height: 8, borderRadius: '50%', background: color, display: 'inline-block', flexShrink: 0 }} />
}

export function useAuth() {
  const [user, setUser] = useState<User | null>(null)
  useEffect(() => {
    if (!getToken()) return
    api.get<User>('/api/auth/me').then(setUser).catch(() => clearToken())
  }, [])
  return user
}
