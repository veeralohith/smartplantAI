import { FormEvent, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, setToken } from '../api/client'
import type { AuthResponse } from '../types'

export default function LoginPage() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('admin@wattwise.ai')
  const [password, setPassword] = useState('admin123')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const res = await api.post<AuthResponse>('/api/auth/login', { email, password })
      setToken(res.token)
      navigate('/')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-wrap">
      <div className="card login-card">
        <div className="hero">
          <div className="logo">⚡</div>
          <h1>WattWise <span style={{ color: 'var(--cyan)' }}>AI</span></h1>
          <div className="sub">AI-Powered Energy Consumption Optimizer</div>
        </div>
        <form onSubmit={submit} className="flex col" style={{ gap: 12 }}>
          <div>
            <label className="field">Email</label>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </div>
          <div>
            <label className="field">Password</label>
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </div>
          {error && <div className="notice warn">⚠ {error}</div>}
          <button className="btn primary" disabled={busy} style={{ justifyContent: 'center', padding: 10 }}>
            {busy ? 'Signing in…' : 'Enter Command Center'}
          </button>
        </form>
        <div className="login-hint">
          <b>Demo credentials:</b> admin@wattwise.ai / admin123<br />
          The demo runs on a fully simulated facility — all data is labeled as demo data.
        </div>
      </div>
    </div>
  )
}
