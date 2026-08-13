interface Props {
  data: { label: string; value: number; color: string }[]
  size?: number
  thickness?: number
  centerLabel?: string
  centerValue?: string
}

export default function Donut({ data, size = 150, thickness = 18, centerLabel, centerValue }: Props) {
  const total = data.reduce((s, d) => s + d.value, 0) || 1
  const r = (size - thickness) / 2
  const cx = size / 2
  const cy = size / 2
  const circ = 2 * Math.PI * r
  let offset = 0

  return (
    <div style={{ position: 'relative', width: size, height: size, flexShrink: 0 }}>
      <svg width={size} height={size}>
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="rgba(148,163,184,0.08)" strokeWidth={thickness} />
        {data.map((d) => {
          const frac = d.value / total
          const dash = Math.max(0, frac * circ - 2)
          const el = (
            <circle
              key={d.label}
              cx={cx} cy={cy} r={r} fill="none"
              stroke={d.color}
              strokeWidth={thickness}
              strokeDasharray={`${dash} ${circ - dash}`}
              strokeDashoffset={-offset}
              strokeLinecap="butt"
              transform={`rotate(-90 ${cx} ${cy})`}
            >
              <title>{`${d.label}: ${d.value.toLocaleString('en-IN')}`}</title>
            </circle>
          )
          offset += (d.value / total) * circ
          return el
        })}
      </svg>
      <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', textAlign: 'center' }}>
        <div>
          {centerValue && <div style={{ fontFamily: 'var(--mono)', fontSize: 17, fontWeight: 700 }}>{centerValue}</div>}
          {centerLabel && <div style={{ fontSize: 10, color: '#8fa3bf', textTransform: 'uppercase', letterSpacing: '0.06em' }}>{centerLabel}</div>}
        </div>
      </div>
    </div>
  )
}
