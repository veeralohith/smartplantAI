interface Props {
  values: (number | null)[]
  width?: number
  height?: number
  color?: string
}

export default function Sparkline({ values, width = 120, height = 34, color = '#2dd4bf' }: Props) {
  const nums = values.filter((v): v is number => v !== null && v !== undefined)
  if (nums.length < 2) {
    return <svg width={width} height={height} />
  }
  const min = Math.min(...nums)
  const max = Math.max(...nums)
  const range = max - min || 1
  const xp = (i: number) => (i / (values.length - 1)) * (width - 4) + 2
  const yp = (v: number) => 2 + (height - 6) * (1 - (v - min) / range)
  const d = values
    .map((v, i) => (v === null || v === undefined ? null : `${i === 0 || values[i - 1] === null ? 'M' : 'L'}${xp(i).toFixed(1)},${yp(v).toFixed(1)}`))
    .filter(Boolean)
    .join(' ')
  return (
    <svg width={width} height={height}>
      <path d={`${d} L${xp(values.length - 1)},${height - 2} L${xp(0)},${height - 2} Z`} fill={color} opacity={0.08} />
      <path d={d} fill="none" stroke={color} strokeWidth={1.6} strokeLinejoin="round" />
    </svg>
  )
}
