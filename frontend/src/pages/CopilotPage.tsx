import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import { useApp } from '../App'
import { Badge, Card, Notice } from '../components/ui'
import type { ChatResponse } from '../types'

const SUGGESTIONS = [
  'Why was energy consumption high this week?',
  'What was our peak demand recently?',
  'How much energy are we wasting at night?',
  'What can I do to reduce this month\'s electricity bill?',
  'Which equipment consumes the most power?',
  'What will tomorrow\'s consumption look like?',
  'How much can we save by reducing HVAC runtime by 10%?',
]

interface Msg {
  role: 'user' | 'assistant'
  content: string
  tool_calls?: { tool: string; duration_ms?: number }[]
  provider?: string
}

export default function CopilotPage() {
  const { facility } = useApp()
  const fid = facility?.id || 0
  const [messages, setMessages] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [sessionId, setSessionId] = useState<number | null>(null)
  const logRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  const ask = async (text?: string) => {
    const q = (text ?? input).trim()
    if (!q || busy) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', content: q }])
    setBusy(true)
    try {
      const res = await api.post<ChatResponse>('/api/copilot/chat', {
        message: q,
        facility_id: fid,
        session_id: sessionId ?? undefined,
      })
      setSessionId(res.session_id)
      setMessages((m) => [...m, { role: 'assistant', content: res.reply, tool_calls: res.tool_calls, provider: res.provider }])
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', content: `⚠ ${e instanceof Error ? e.message : 'Request failed'}` }])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <Card
        title="◉ WattWise Copilot"
        sub="Answers are grounded in your facility's actual data — the copilot queries structured data with tools before replying."
        actions={<Badge level="cyan">{busy ? 'thinking…' : 'online'}</Badge>}
      >
        <div className="chat-wrap">
          <div className="chat-log" ref={logRef}>
            {messages.length === 0 && (
              <div className="empty" style={{ margin: 'auto' }}>
                <div className="big">◉</div>
                Ask anything about your energy — consumption, peaks, waste, forecasts, savings.
                <div style={{ marginTop: 14 }}>
                  {SUGGESTIONS.map((s) => (
                    <span key={s} className="chip" onClick={() => ask(s)}>{s}</span>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, i) => (
              <div key={i} className={`chat-msg ${m.role}`}>
                <div className="bubble">
                  <div className="who">{m.role === 'user' ? 'You' : 'WattWise Copilot'}</div>
                  {m.content}
                  {m.tool_calls && m.tool_calls.length > 0 && (
                    <div className="tool-trace">
                      {m.tool_calls.map((t, j) => (
                        <span key={j}>⚙ {t.tool} {t.duration_ms !== undefined ? `(${t.duration_ms}ms)` : ''}</span>
                      ))}
                    </div>
                  )}
                  {m.provider && <div className="tool-trace"><span>{m.provider}</span></div>}
                </div>
              </div>
            ))}
            {busy && (
              <div className="chat-msg assistant">
                <div className="bubble">
                  <div className="who">WattWise Copilot</div>
                  <span className="loader" style={{ padding: 0 }}><span className="spin" /> querying data…</span>
                </div>
              </div>
            )}
          </div>
          <div className="chat-input">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && ask()}
              placeholder="Ask about consumption, anomalies, forecasts, savings…"
            />
            <button className="btn primary" onClick={() => ask()} disabled={busy || !input.trim()}>Send</button>
          </div>
        </div>
      </Card>

      <Notice kind="info" style={{ marginTop: 12 }}>
        <b>Tool architecture:</b> get_energy_summary · get_peak_demand · get_anomalies · get_equipment_consumption · get_forecast ·
        get_weather_data · get_occupancy_data · calculate_savings · get_tariff · get_operating_schedule · get_historical_comparison.
        The copilot decides which tools to call, executes them against the database, and answers only from their results.
      </Notice>
    </div>
  )
}
