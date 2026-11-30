import { useEffect, useState } from 'react'
import { getBackendStatus, type BackendStatus } from './services/backend'

export function BackendConnection() {
  const [status, setStatus] = useState<BackendStatus | null>(null)
  const [checking, setChecking] = useState(true)

  useEffect(() => {
    let disposed = false
    let timer: ReturnType<typeof setTimeout>
    let controller: AbortController
    async function poll() {
      controller = new AbortController()
      const timeout = setTimeout(() => controller.abort(), 5000)
      try {
        const result = await getBackendStatus(import.meta.env.VITE_API_BASE_URL || '', controller.signal)
        if (!disposed) setStatus(result)
      } catch {
        if (!disposed) setStatus(null)
      } finally {
        clearTimeout(timeout)
        if (!disposed) {
          setChecking(false)
          timer = setTimeout(poll, 10000)
        }
      }
    }
    void poll()
    return () => {
      disposed = true
      clearTimeout(timer)
      controller?.abort()
    }
  }, [])

  const label = checking ? 'Checking backend…' : status
    ? status.ready ? 'Backend connected' : 'Backend connected · setup pending'
    : 'Backend unavailable'
  return <div role="status" aria-live="polite" className="border-b border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600 sm:px-6 lg:px-8">
    <span className={`font-semibold ${status ? 'text-green-800' : 'text-slate-700'}`}>{label}</span>
    <span className="ml-2">Dashboard data and approval actions are demo-only.</span>
    {status && !status.ready && <p className="mt-1 text-[11px]">Machine data integration pending. Database: {status.database.replace(/_/g, ' ')}.</p>}
  </div>
}
