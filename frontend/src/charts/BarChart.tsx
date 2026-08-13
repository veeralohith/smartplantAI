import { useMemo, useState } from 'react'

interface Props {
  labels: string[]
  values: (number | null)[]
  color?: string
  height?: number
  yFmt?: (v: number) => string
  xFmt?: (v: string, i: number) => string
  highlight?: (i: number) => boolean
}

export default function BarChart({ labels, values, color = '#2dd4bf', height = 220, yFmt, xFmt, highlight }: Props) {
  const [hover, setHover] = useState<number | null>(null)
  const W = 900
  const H = height
  const padL = 46
  const padR = 10
  const padT = 12
  const padB = 24
  const iw = W - padL - padR
  const ih = H - padT - padB
  const yMax = useMemo(() => {
    const m = Math.max(...values.filter((v): v is number => v !== null && v !== undefined), 1)
    return Math.ceil(m / 10) * 10 * 1.05
  }, [values])
  const yp = (v: number) => padT + ih - (v / yMax) * ih
  const n = values.length
  const bw = Math.max(6, Math.min(26, (iw / Math.max(1, n)) * 0.62))
  const fmt = yFmt || ((v: number) => v.toLocaleString('en-IN', { maximumFractionDigits: 0 }))

  const ticks = Array.from({ length: 4 }, (_, i) => (yMax / 4) * (i + 1))

  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ minWidth: 420, display: 'block' }} onMouseLeave={() => setHover(null)}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={padL} x2={W - padR} y1={yp(t)} y2={yp(t)} stroke="rgba(148,163,184,0.10)" />
          <text x={padL - 6} y={yp(t) + 3} textAnchor="end" fontSize={10} fill="#5b6d88">{fmt(t)}</text>
        </g>
      ))}
      {values.map((v, i) => {
        const val = v ?? 0
        const x = padL + (i / n) * iw + (iw / n - bw) / 2
        const y = yp(val)
        const h = ih - (y - padT)
        const isHi = highlight ? highlight(i) : false
        return (
          <g key={i} onMouseEnter={() => setHover(i)}>
            <rect
              x={x} y={y} width={bw} height={Math.max(0, h)}
              rx={3}
              fill={isHi ? '#f87171' : color}
              opacity={hover === null || hover === i ? 0.9 : 0.45}
            />
            {hover === i && (
              <g>
                <rect x={x - 2} y={Math.max(0, y - 24)} width={Math.max(bw + 16, 64)} height={18} rx={5}
                  fill="#0c1322" stroke="rgba(148,163,184,0.35)" />
                <text x={x + bw / 2 + 6} y={Math.max(12, y - 11)} fontSize={10.5} fill="#e6edf7" fontFamily="var(--mono)">
                  {fmt(val)}
                </text>
              </g>
            )}
          </g>
        )
      })}
      {labels.map((l, i) => (
        <text key={`x${i}`} x={padL + (i / n) * iw + iw / n / 2} y={H - 7} textAnchor="middle" fontSize={10} fill="#5b6d88">
          {xFmt ? xFmt(l, i) : l}
        </text>
      ))}
    </svg>
  )
}
