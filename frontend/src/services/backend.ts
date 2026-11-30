export type BackendStatus = {
  connected: true
  ready: boolean
  database: string
  integrationStatus: string
}

// API connectivity is separate from operational data, which is still simulated.
export async function getBackendStatus(baseUrl = '', signal?: AbortSignal): Promise<BackendStatus> {
  const base = baseUrl.replace(/\/$/, '')
  const [systemResponse, readinessResponse] = await Promise.all([
    fetch(`${base}/api/system`, { signal, cache: 'no-store' }),
    fetch(`${base}/health/ready`, { signal, cache: 'no-store' }),
  ])
  if (!systemResponse.ok || ![200, 503].includes(readinessResponse.status)) {
    throw new Error('Backend request failed')
  }
  const system = await systemResponse.json()
  const readiness = await readinessResponse.json()
  if (system.service !== 'safetwin-backend' || typeof readiness.database !== 'string'
      || typeof readiness.integration?.status !== 'string'
      || !['ready', 'not_ready'].includes(readiness.status)) {
    throw new Error('Unexpected backend response')
  }
  return {
    connected: true,
    ready: readinessResponse.status === 200 && readiness.status === 'ready',
    database: readiness.database,
    integrationStatus: readiness.integration.status,
  }
}
