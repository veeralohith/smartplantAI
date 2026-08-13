import { useMemo, useRef, useState } from 'react'

export interface LineSeries {
  key: string
  label: string
  color: string
  dashed?: boolean
  dotted?: boolean
  area?: boolean
}

interface Props {
  x: (string | number)[]
  series: Record<string, (number | null)[]>
  defs: LineSeries[]
  height?: number
  yLabel?: string
  yFmt?: (v: number) => string
  xFmt?: (v: string | number, i: number) => string
  band?: { low: (number | null)[]; high: (number | null)[] } // prediction interval
  bandColor?: string
  showGrid?: boolean
}

export default function LineChart({
  x, series, defs, height = 260, yLabel, yFmt, xFmt, band, bandColor = 'rgba(56,189,248,0.10)', showGrid = true,
}: Props) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<number | null>(null)
  const W = 900
  const H = height
  const padL = 52
  const padR = 14
  const padT = 14
  const padB = 26

  const { ys, yMax } = useMemo(() => {
    const all: number[] = []
    Object.values(series).forEach((arr) => arr.forEach((v) => { if (v !== null && v !== undefined) all.push(v) }))
    if (band) {
      band.low.forEach((v) => { if (v !== null && v !== undefined) all.push(v) })
      band.high.forEach((v) => { if (v !== null && v !== undefined) all.push(v) })
    }
    const max = all.length ? Math.max(...all) : 1
    const nice = max <= 10 ? Math.ceil(max) : Math.ceil(max / 10) * 10
    return { ys: all, yMax: Math.max(1, nice * 1.08) }
  }, [series, band])

  const iw = W - padL - padR
  const ih = H - padT - padB
  const xp = (i: number) => padL + (x.length <= 1 ? iw / 2 : (i / (x.length - 1)) * iw)
  const yp = (v: number) => padT + ih - (v / yMax) * ih

  const pathFor = (arr: (number | null)[]) =>
    arr
      .map((v, i) => (v === null || v === undefined ? null : `${i === 0 || arr[i - 1] === null ? 'M' : 'L'}${xp(i).toFixed(1)},${yp(v).toFixed(1)}`))
      .filter(Boolean)
      .join(' ')

  const ticks = useMemo(() => {
    const n = 4
    return Array.from({ length: n + 1 }, (_, i) => (yMax / n) * i)
  }, [yMax])

  const gridX = useMemo(() => {
    const n = Math.min(8, x.length)
    return Array.from({ length: n }, (_, i) => Math.round(((x.length - 1) * i) / Math.max(1, n - 1)))
  }, [x.length])

  const fmt = yFmt || ((v: number) => v.toLocaleString('en-IN', { maximumFractionDigits: 1 }))

  return (
    <div ref={wrapRef} style={{ width: '100%', overflowX: 'auto' }}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ minWidth: 460, display: 'block' }} onMouseLeave={() => setHover(null)}>
        {showGrid && ticks.map((t) => (
          <g key={t}>
            <line x1={padL} x2={W - padR} y1={yp(t)} y2={yp(t)} stroke="rgba(148,163,184,0.10)" strokeWidth={1} />
            <text x={padL - 8} y={yp(t) + 3.5} textAnchor="end" fontSize={10} fill="#5b6d88">{fmt(t)}</text>
          </g>
        ))}
        {gridX.map((i) => (
          <line key={i} x1={xp(i)} x2={xp(i)} y1={padT} y2={H - padB} stroke="rgba(148,163,184,0.06)" strokeWidth={1} />
        ))}
        {yLabel && (
          <text x={14} y={padT + 10} fontSize={10} fill="#5b6d88" transform={`rotate(-90 14 ${padT + 30})`} textAnchor="end">
            {yLabel}
          </text>
        )}

        {/* prediction band */}
        {band && band.low.map((v, i) => v !== null && band.high[i] !== null ? null : null)}
        {band && (
          <path
            d={
              band.low
                .map((v, i) => (v === null || band.high[i] === null ? null : `${i === 0 ? 'M' : 'L'}${xp(i).toFixed(1)},${yp(band.high[i] as number).toFixed(1)}`))
                .filter(Boolean)
                .join(' ') +
              band.high
                .map((v, i) => (v === null || band.low[i] === null ? null : `${i === 0 ? 'M' : 'L'}${xp(x.length - 1 - i).toFixed(1)},${yp(band.low[x.length - 1 - i] as number).toFixed(1)}`))
                .filter(Boolean)
                .join(' ')
            }
            fill={bandColor}
            stroke="none"
          />
        )}

        {/* area fill under first area series */}
        {defs.filter((d) => d.area).map((d) => {
          const arr = series[d.key]
          if (!arr) return null
          return (
            <path
              key={`area-${d.key}`}
              d={`${pathFor(arr)} L${xp(arr.length - 1).toFixed(1)},${yp(0)} L${xp(0).toFixed(1)},${yp(0)} Z`}
              fill={d.color}
              opacity={0.10}
            />
          )
        })}

        {defs.map((d) => {
          const arr = series[d.key]
          if (!arr) return null
          return (
            <path
              key={d.key}
              d={pathFor(arr)}
              fill="none"
              stroke={d.color}
              strokeWidth={2}
              strokeDasharray={d.dashed ? '6 5' : d.dotted ? '2 4' : undefined}
              strokeLinejoin="round"
            />
          )
        })}

        {/* hover crosshair */}
        {hover !== null && (
          <g>
            <line x1={xp(hover)} x2={xp(hover)} y1={padT} y2={H - padB} stroke="rgba(148,163,184,0.35)" strokeDasharray="3 3" />
            {defs.map((d) => {
              const v = series[d.key]?.[hover]
              if (v === null || v === undefined) return null
              return <circle key={d.key} cx={xp(hover)} cy={yp(v)} r={4} fill={d.color} stroke="#060a13" strokeWidth={2} />
            })}
          </g>
        )}

        {/* x labels */}
        {gridX.map((i) => (
          <text key={`xl-${i}`} x={xp(i)} y={H - 8} textAnchor="middle" fontSize={10} fill="#5b6d88">
            {xFmt ? xFmt(x[i], i) : String(x[i])}
          </text>
        ))}

        {/* invisible hit area */}
        <rect x={padL} y={padT} width={iw} height={ih} fill="transparent"
          onMouseMove={(e) => {
            const rect = (e.target as SVGRectElement).getBoundingClientRect()
            const relX = (e.clientX - rect.left) / rect.width * iw + padL
            const ratio = (relX - padL) / iw
            setHover(Math.max(0, Math.min(x.length - 1, Math.round(ratio * (x.length - 1)))))
          }}
        />
      </svg>
      {/* tooltip */}
      {hover !== null && (
        <div style={{
          position: 'absolute', pointerEvents: 'none', transform: 'translate(12px, -8px)',
          background: '#0c1322', border: '1px solid rgba(148,163,184,0.3)', borderRadius: 10,
          padding: '8px 12px', fontSize: 12, boxShadow: '0 8px 24px rgba(0,0,0,.5)', zIndex: 5,
        }}>
          <div style={{ color: '#8fa3bf', marginBottom: 4 }}>{xFmt ? xFmt(x[hover], hover) : String(x[hover])}</div>
          {defs.map((d) => {
            const v = series[d.key]?.[hover]
            if (v === null || v === undefined) return null
            return (
              <div key={d.key} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <span style={{ width: 8, height: 3, background: d.color, borderRadius: 2, display: 'inline-block' }} />
                <span style={{ color: '#8fa3bf' }}>{d.label}</span>
                <b style={{ marginLeft: 'auto', paddingLeft: 10, fontFamily: 'var(--mono)' }}>{fmt(v)}</b>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
