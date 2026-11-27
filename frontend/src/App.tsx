import { useEffect, useState } from 'react'
import { Route, Routes } from 'react-router-dom'
import { api } from './api'
import { Layout } from './components/Layout'
import Approvals from './pages/Approvals'
import Audit from './pages/Audit'
import Dashboard from './pages/Dashboard'
import Evaluation from './pages/Evaluation'
import Exceptions from './pages/Exceptions'
import Exports from './pages/Exports'
import InvoiceDetail from './pages/InvoiceDetail'
import Invoices from './pages/Invoices'
import MasterData from './pages/MasterData'
import Settings from './pages/Settings'
import type { Meta } from './types'

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [metaError, setMetaError] = useState('')
  useEffect(() => { api.meta().then(setMeta).catch((e) => setMetaError(e.message)) }, [])
  return (
    <Layout meta={meta} metaError={metaError}>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/invoices" element={<Invoices meta={meta} />} />
        <Route path="/invoices/:id" element={<InvoiceDetail />} />
        <Route path="/exceptions" element={<Exceptions />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/exports" element={<Exports />} />
        <Route path="/master-data" element={<MasterData />} />
        <Route path="/evaluation" element={<Evaluation />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="/settings" element={<Settings meta={meta} />} />
        <Route path="*" element={<p className="text-slate-600">Page not found.</p>} />
      </Routes>
    </Layout>
  )
}
