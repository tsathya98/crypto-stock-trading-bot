import { useState } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/layout/Layout'
import Dashboard from './pages/Dashboard'
import Agent from './pages/Agent'
import Trade from './pages/Trade'
import Portfolio from './pages/Portfolio'
import Backtests from './pages/Backtests'
import Config from './pages/Config'
import News from './pages/News'
import Login from './pages/Login'

export default function App() {
  const [authed, setAuthed] = useState(() => !!localStorage.getItem('nse-bot-auth'))

  if (!authed) return <Login onLogin={() => setAuthed(true)} />

  return (
    <BrowserRouter>
      <Layout onLogout={() => { localStorage.removeItem('nse-bot-auth'); setAuthed(false) }}>
        <Routes>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/agent" element={<Agent />} />
          <Route path="/trade" element={<Trade />} />
          <Route path="/portfolio" element={<Portfolio />} />
          <Route path="/broker" element={<Navigate to="/portfolio" replace />} />
          <Route path="/news" element={<News />} />
          {/* Not in the nav — reachable from Config */}
          <Route path="/backtests" element={<Backtests />} />
          <Route path="/config" element={<Config />} />
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  )
}
