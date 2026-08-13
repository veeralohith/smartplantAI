// Shared types for WattWise AI API responses.

export interface User {
  id: number
  email: string
  name: string
  role: string
  facility_id: number | null
}

export interface AuthResponse {
  token: string
  user: User
}

export interface Facility {
  id: number
  name: string
  facility_type: string
  country: string
  currency: string
  area_sqm: number | null
  employees: number | null
  operating_start: string
  operating_end: string
  working_days: number[]
}

export interface Kpi {
  label: string
  value: number | null
  unit: string
  change_pct: number | null
  good_when: string
}

export interface Summary {
  facility_id: number
  facility_name: string
  currency: string
  period_start: string | null
  period_end: string | null
  data_points: number
  kpis: Kpi[]
  is_demo_data: boolean
  data_quality: Record<string, unknown>
}

export interface SeriesPoint {
  t: string
  value?: number | null
  baseline?: number | null
  forecast?: number | null
  peak_kw?: number
  load_factor_pct?: number
  cost?: number
}

export interface Anomaly {
  id: number
  facility_id: number
  equipment_id: number | null
  equipment_name: string | null
  anomaly_type: string
  severity: string
  start_time: string | null
  end_time: string | null
  observed_energy_kwh: number
  expected_energy_kwh: number
  deviation_pct: number
  description: string
  probable_causes: string[]
  status: string
}

export interface AnomalyCounts {
  critical: number
  high: number
  medium: number
  low: number
  total: number
}

export interface ForecastPoint {
  t: string
  predicted_kwh: number
  lower_kwh: number
  upper_kwh: number
  confidence_pct: number
}

export interface Forecast {
  facility_id: number
  horizon: string
  points: ForecastPoint[]
  total_predicted_kwh: number
  peak_kw: number | null
  peak_time: string | null
  expected_cost: number | null
  vs_recent_pct: number | null
  model: string
  note: string
}

export interface Equipment {
  id: number
  facility_id: number
  name: string
  category: string
  equipment_type: string
  rated_power_kw: number | null
  schedule_start: string | null
  schedule_end: string | null
  is_variable_load: boolean
}

export interface Recommendation {
  id: number
  facility_id: number
  equipment_id: number | null
  equipment_name: string | null
  title: string
  category: string
  problem: string
  evidence: string[]
  action: string
  priority: string
  board: string
  difficulty: string
  est_energy_savings_kwh_day: number
  est_cost_savings_per_month: number
  confidence: number
  assumptions: string[]
  status: string
}

export interface SavingsResult {
  facility_id: number
  currency: string
  baseline_kwh_day: number
  optimized_kwh_day: number
  energy_savings_kwh_day: number
  cost_savings_per_day: number
  cost_savings_per_month: number
  cost_savings_per_year: number
  co2_kg_per_month: number
  emissions_factor_kg_per_kwh: number
  confidence: number
  assumptions: string[]
  is_estimate: boolean
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  tool_calls?: { tool: string; duration_ms?: number }[]
  created_at?: string
}

export interface ChatResponse {
  session_id: number
  reply: string
  tool_calls: { tool: string; duration_ms: number }[]
  provider: string
  is_simulated: boolean
  sources: string[]
}

export interface AlertItem {
  id: number
  facility_id: number
  severity: string
  channel: string
  title: string
  message: string
  read: boolean
  created_at: string
}

export interface Tariff {
  id: number
  facility_id: number
  name: string
  kind: 'flat' | 'tou'
  flat_rate: number
  periods: { start: string; end: string; rate: number; label: string }[]
  demand_charge_per_kw: number
}

export interface WhatIfResult {
  facility_id: number
  label: string
  currency: string
  current: { energy_kwh_day: number; cost_per_day: number; cost_per_month: number; peak_kw: number }
  optimized: { energy_kwh_day: number; cost_per_day: number; cost_per_month: number; peak_kw: number }
  savings: { energy_kwh_day: number; cost_per_month: number; peak_kw: number; reduction_pct: number }
  levers: Record<string, number>
}

export interface PatternFinding {
  finding: string
  kind: string
  severity: string
  evidence: string[]
  delta_pct: number | null
}

export interface ReportMeta {
  id: number
  title: string
  format: string
  created_at: string
}
