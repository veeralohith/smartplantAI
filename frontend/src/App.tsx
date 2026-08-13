import { createContext, useContext, useEffect, useState } from 'react'
import { Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { api, getToken } from './api/client'
import Layout from './components/Layout'
import type { AnomalyCounts, Facility, User } from './types'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import AnalyticsPage from './pages/AnalyticsPage'
import AnomaliesPage from './pages/AnomaliesPage'
import ForecastPage from './pages/ForecastPage'
import EquipmentPage from './pages/EquipmentPage'
import RecommendationsPage from './pages/RecommendationsPage'
import SavingsPage from './pages/SavingsPage'
import CopilotPage from './pages/CopilotPage'
import ReportsPage from './pages/ReportsPage'
import ImportPage from './pages/ImportPage'
import SettingsPage from './pages/SettingsPage'

interface AppCtx {
  facility: Facility | null
  user: User | null
  refreshAlerts: () => void
  anomalyCounts: AnomalyCounts | null
}

const Ctx = createContext<AppCtx>({ facility: null, user: null, refreshAlerts: () => {}, anomalyCounts: null })
export const useApp = () => useContext(Ctx)

function Shell() {
  const navigate = useNavigate()
  const [user, setUser] = useState<User | null>(null)
  const [facilities, setFacilities] = useState<Facility[]>([])
  const [facilityId, setFacilityId] = useState<number | null>(null)
  const [anomalyCounts, setAnomalyCounts] = useState<AnomalyCounts | null>(null)

  const loadFacilities = async () => {
    const list = await api.get<Facility[]>('/api/facilities')
    setFacilities(list)
    const saved = Number(localStorage.getItem('wattwise_facility'))
    const pick = list.find((f) => f.id === saved) || list[0]
    if (pick) setFacilityId(pick.id)
  }

  useEffect(() => {
    api.get<User>('/api/auth/me').then((u) => { setUser(u); return u })
      .then(loadFacilities)
      .catch(() => navigate('/login'))
  }, [])

  const facility = facilities.find((f) => f.id === facilityId) || null

  const refreshAlerts = () => {
    if (!facilityId) return
    api.get<AnomalyCounts>(`/api/anomalies/counts?facility_id=${facilityId}&days=14`)
      .then(setAnomalyCounts)
      .catch(() => setAnomalyCounts(null))
  }

  useEffect(() => {
    if (facilityId) {
      localStorage.setItem('wattwise_facility', String(facilityId))
      refreshAlerts()
    }
  }, [facilityId])

  if (!getToken()) return <Navigate to="/login" replace />
  if (!user || !facility) return <div className="loader"><div className="spin" />Loading workspace…</div>

  return (
    <Ctx.Provider value={{ facility, user, refreshAlerts, anomalyCounts }}>
      <Layout
        facility={facility}
        user={user}
        alertCount={(anomalyCounts?.critical || 0) + (anomalyCounts?.high || 0)}
        onFacilityChange={(id) => setFacilityId(id)}
      >
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/analytics" element={<AnalyticsPage />} />
          <Route path="/anomalies" element={<AnomaliesPage />} />
          <Route path="/forecast" element={<ForecastPage />} />
          <Route path="/equipment" element={<EquipmentPage />} />
          <Route path="/recommendations" element={<RecommendationsPage />} />
          <Route path="/savings" element={<SavingsPage />} />
          <Route path="/copilot" element={<CopilotPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </Ctx.Provider>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/*" element={<Shell />} />
    </Routes>
  )
}
