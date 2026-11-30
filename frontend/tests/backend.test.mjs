import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { getBackendStatus } from '../src/services/backend.ts'

const originalFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = originalFetch })

test('503 readiness means connected but not operational', async () => {
  const urls = []
  globalThis.fetch = async (url) => {
    urls.push(url)
    return url.endsWith('/api/system')
      ? Response.json({ service: 'safetwin-backend' })
      : Response.json({ status: 'not_ready', database: 'not_configured', integration: { status: 'pending_contract_integration' } }, { status: 503 })
  }
  const result = await getBackendStatus('https://backend.example/')
  assert.equal(result.connected, true)
  assert.equal(result.ready, false)
  assert.deepEqual(urls, ['https://backend.example/api/system', 'https://backend.example/health/ready'])
})

test('unreachable backend fails instead of claiming a connection', async () => {
  globalThis.fetch = async () => { throw new Error('offline') }
  await assert.rejects(getBackendStatus(), /offline/)
})

test('a different service response is rejected', async () => {
  globalThis.fetch = async () => Response.json({ service: 'other-service' })
  await assert.rejects(getBackendStatus(), /Unexpected backend response/)
})
